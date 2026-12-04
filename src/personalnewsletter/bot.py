"""Leitura das respostas do leitor no bot (passo 3.1): toques em botões e mensagens de texto.

`getUpdates` com o offset gravado no SQLite. O offset avança *antes* de tratar cada update,
então cada um é tratado no máximo uma vez: um toque perdido numa queda o leitor repete, mas
um 👎 aplicado duas vezes ninguém percebe para desfazer. Só o chat do leitor é atendido; o
resto é descartado.

`Bot.passada()` lê o que estiver pendente e volta; `Bot.escutar()` fica em laço com long
polling (o serviço do systemd no Pi).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from .estado import Estado
from .telegram import ErroTelegram, Telegram

log = logging.getLogger(__name__)

ESPERA_LONG_POLLING = 50  # segundos com a conexão aberta esperando um update
PAUSA_APOS_ERRO = 30


@dataclass(frozen=True)
class Toque:
    """Toque num botão do teclado de uma mensagem (callback_query)."""

    id: str  # para o answerCallbackQuery
    dados: str  # callback_data do botão
    mensagem_id: int | None  # mensagem que tem o teclado


@dataclass(frozen=True)
class Texto:
    """Mensagem de texto escrita pelo leitor."""

    texto: str
    mensagem_id: int


Evento = Toque | Texto
Tratador = Callable[[Evento], None]


def evento(update: dict[str, Any], chat_id: str) -> Evento | None:
    """O que o leitor fez neste update, ou None se não for do chat dele ou não for nada que
    o bot entenda (figurinha, foto, update de outro tipo)."""
    if toque := update.get("callback_query"):
        mensagem = toque.get("message") or {}
        origem = mensagem.get("chat", {}).get("id", toque.get("from", {}).get("id"))
        if str(origem) != chat_id or "data" not in toque:
            return None
        return Toque(id=toque["id"], dados=toque["data"], mensagem_id=mensagem.get("message_id"))
    if mensagem := update.get("message"):
        if str(mensagem.get("chat", {}).get("id")) != chat_id or "text" not in mensagem:
            return None
        return Texto(texto=mensagem["text"], mensagem_id=mensagem["message_id"])
    return None


def tratador_padrao(telegram: Telegram) -> Tratador:
    """Por enquanto: tira o reloginho dos botões e avisa que texto livre ainda não chegou."""

    def tratar(e: Evento) -> None:
        if isinstance(e, Toque):
            telegram.responder_toque(e.id)
        else:
            telegram.enviar("Por enquanto só entendo os botões.", silenciosa=True)

    return tratar


class Bot:
    def __init__(
        self,
        telegram: Telegram,
        estado: Estado,
        tratar: Tratador | None = None,
        *,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._telegram = telegram
        self._estado = estado
        self._tratar = tratar or tratador_padrao(telegram)
        self._dormir = dormir

    def passada(self, espera: int = 0) -> int:
        """Trata os updates pendentes; devolve quantos eram do leitor."""
        tratados = 0
        for update in self._telegram.atualizacoes(self._estado.offset_do_bot(), espera):
            self._estado.guardar_offset_do_bot(update["update_id"] + 1)
            e = evento(update, self._telegram.chat_id)
            if e is None:
                log.info("update %s ignorado", update["update_id"])
                continue
            tratados += 1
            log.info("update %s: %s", update["update_id"], _resumo(e))
            try:
                self._tratar(e)
            except Exception:
                log.exception("update %s: falha ao tratar", update["update_id"])
        return tratados

    def escutar(self, espera: int = ESPERA_LONG_POLLING, *, voltas: int | None = None) -> None:
        """Laço de long polling. Erro do Telegram ou de rede: espera e tenta de novo.
        `voltas` limita o laço (testes)."""
        log.info("ouvindo o bot")
        volta = 0
        while voltas is None or volta < voltas:
            volta += 1
            try:
                self.passada(espera)
            except (ErroTelegram, httpx.HTTPError) as erro:
                log.warning("leitura falhou (%s); nova tentativa em %ss", erro, PAUSA_APOS_ERRO)
                self._dormir(PAUSA_APOS_ERRO)


def _resumo(e: Evento) -> str:
    if isinstance(e, Toque):
        return f"toque {e.dados!r}"
    return f"texto ({len(e.texto)} caracteres)"
