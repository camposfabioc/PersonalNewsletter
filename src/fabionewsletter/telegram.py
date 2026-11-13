"""Cliente mínimo da Bot API do Telegram para enviar as Edições.

Texto em HTML (`parse_mode=HTML`): use `escapar()` em tudo que vem de Fontes externas.
Mensagens acima de 4096 caracteres são divididas; só a primeira parte pode notificar, e o
teclado vai na última.
"""

from __future__ import annotations

import html
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

LIMITE = 4096
API = "https://api.telegram.org"


class ErroTelegram(Exception):
    """A Bot API recusou a chamada ou não respondeu. Nunca inclui o token na mensagem."""


@dataclass(frozen=True)
class Botao:
    texto: str
    dados: str  # callback_data: até 64 bytes

    def __post_init__(self) -> None:
        if not 1 <= len(self.dados.encode()) <= 64:
            raise ValueError(f"callback_data deve ter de 1 a 64 bytes: {self.dados!r}")


Teclado = Sequence[Sequence[Botao]]


def escapar(texto: str) -> str:
    return html.escape(texto, quote=False)


def dividir(texto: str, limite: int = LIMITE) -> list[str]:
    """Divide em partes de até `limite` caracteres, cortando de preferência entre parágrafos,
    depois entre linhas e, em último caso, no último espaço."""
    partes: list[str] = []
    atual = ""

    def anexar(bloco: str, sep: str) -> None:
        nonlocal atual
        if not atual:
            atual = bloco
        elif len(atual) + len(sep) + len(bloco) <= limite:
            atual += sep + bloco
        else:
            partes.append(atual)
            atual = bloco

    for paragrafo in texto.split("\n\n"):
        if len(paragrafo) <= limite:
            anexar(paragrafo, "\n\n")
            continue
        for i, linha in enumerate(paragrafo.split("\n")):
            sep = "\n\n" if i == 0 else "\n"
            while len(linha) > limite:
                corte = linha.rfind(" ", 0, limite + 1)
                corte = corte if corte > 0 else limite
                anexar(linha[:corte], sep)
                linha, sep = linha[corte:].lstrip(" "), "\n"
            anexar(linha, sep)
    if atual or not partes:
        partes.append(atual)
    return partes


def _marcado(teclado: Teclado) -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [{"text": b.texto, "callback_data": b.dados} for b in linha] for linha in teclado
        ]
    }


class Telegram:
    def __init__(
        self,
        token: str,
        chat_id: str | int,
        *,
        cliente: httpx.Client | None = None,
        tentativas: int = 3,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = f"{API}/bot{token}"
        self._chat_id = chat_id
        self._cliente = cliente or httpx.Client(timeout=20)
        self._tentativas = tentativas
        self._dormir = dormir

    @classmethod
    def do_ambiente(cls, **kwargs: Any) -> Telegram:
        faltando = [v for v in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if not os.environ.get(v)]
        if faltando:
            raise ErroTelegram(f"variáveis ausentes no ambiente/.env: {', '.join(faltando)}")
        return cls(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"], **kwargs)

    def enviar(
        self,
        texto: str,
        *,
        silenciosa: bool = False,
        teclado: Teclado | None = None,
        previa_links: bool = False,
    ) -> list[int]:
        """Envia `texto` (HTML) e devolve os message_id de cada parte."""
        partes = dividir(texto)
        ids = []
        for i, parte in enumerate(partes):
            payload: dict[str, Any] = {
                "chat_id": self._chat_id,
                "text": parte,
                "parse_mode": "HTML",
                "disable_notification": silenciosa or i > 0,
                "link_preview_options": {"is_disabled": not previa_links},
            }
            if teclado and i == len(partes) - 1:
                payload["reply_markup"] = _marcado(teclado)
            ids.append(self.chamar("sendMessage", payload)["message_id"])
        return ids

    def trocar_teclado(self, mensagem_id: int, teclado: Teclado) -> None:
        """Troca só os botões de uma mensagem já enviada (`editMessageReplyMarkup`)."""
        self.chamar(
            "editMessageReplyMarkup",
            {
                "chat_id": self._chat_id,
                "message_id": mensagem_id,
                "reply_markup": _marcado(teclado),
            },
        )

    def editar_texto(self, mensagem_id: int, texto: str, teclado: Teclado | None = None) -> None:
        """Troca o texto (HTML) de uma mensagem já enviada; sem `teclado`, os botões saem."""
        payload: dict[str, Any] = {
            "chat_id": self._chat_id,
            "message_id": mensagem_id,
            "text": texto,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if teclado:
            payload["reply_markup"] = _marcado(teclado)
        self.chamar("editMessageText", payload)

    @property
    def chat_id(self) -> str:
        return str(self._chat_id)

    def atualizacoes(self, offset: int, espera: int = 0) -> list[dict[str, Any]]:
        """`getUpdates` a partir de `offset` (confirma os anteriores). `espera` > 0 é long
        polling: a chamada fica aberta até chegar algo ou passarem `espera` segundos."""
        return self.chamar(
            "getUpdates",
            {
                "offset": offset,
                "timeout": espera,
                "allowed_updates": ["message", "callback_query"],
            },
            tempo_limite=espera + 15,
        )

    def responder_toque(self, toque_id: str, texto: str | None = None) -> None:
        """`answerCallbackQuery`: tira o reloginho do botão; `texto` aparece num aviso."""
        payload: dict[str, Any] = {"callback_query_id": toque_id}
        if texto:
            payload["text"] = texto
        self.chamar("answerCallbackQuery", payload)

    def chamar(
        self,
        metodo: str,
        payload: dict[str, Any] | None = None,
        *,
        tempo_limite: float | None = None,
    ) -> Any:
        """Chama um método da Bot API, repetindo em 429 (respeitando retry_after),
        5xx e falhas de rede. Devolve `result`."""
        extra: dict[str, Any] = {} if tempo_limite is None else {"timeout": tempo_limite}
        ultimo_erro = ""
        for tentativa in range(1, self._tentativas + 1):
            espera = float(tentativa)
            try:
                resposta = self._cliente.post(f"{self._url}/{metodo}", json=payload or {}, **extra)
                dados = resposta.json()
            except (httpx.HTTPError, ValueError) as e:
                # A mensagem do httpx pode conter a URL, e a URL contém o token.
                ultimo_erro = f"falha de rede ({type(e).__name__})"
            else:
                if dados.get("ok"):
                    return dados["result"]
                codigo = dados.get("error_code", resposta.status_code)
                ultimo_erro = f"{codigo}: {dados.get('description', 'sem descrição')}"
                if codigo == 429:
                    espera = float(dados.get("parameters", {}).get("retry_after", espera))
                elif codigo < 500:
                    raise ErroTelegram(f"{metodo}: {ultimo_erro}")
            if tentativa < self._tentativas:
                self._dormir(espera)
        raise ErroTelegram(f"{metodo}: {ultimo_erro} após {self._tentativas} tentativas")
