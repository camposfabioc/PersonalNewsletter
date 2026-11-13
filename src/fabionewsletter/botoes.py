"""Botões de Feedback das mensagens da Edição (spec 8.2, passo 3.2).

Cada mensagem de Assunto leva uma linha de números `[1] [2] [3]…`, um por Novidade. Tocar num
número troca o teclado pelo submenu `👍 👎 🔇 ↩` daquele item; 👍/👎/🔇 registram o Feedback e
voltam aos números (o item reagido ganha o emoji); ↩ volta sem registrar.

`callback_data` é curto porque a mensagem vem no próprio toque (o `message_id` do teclado é a
chave de `itens_enviados`):
    n:<número>        abre o submenu do item
    f:<número>:<u|d|m> 👍 / 👎 / 🔇
    v                 ↩ volta aos números
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from .bot import Evento, Texto, Toque, Tratador
from .estado import Estado, Reacao
from .telegram import Botao, ErroTelegram, Teclado, Telegram

log = logging.getLogger(__name__)

POR_LINHA = 5
EMOJI: dict[Reacao, str] = {"bom": "👍", "ruim": "👎", "silenciar": "🔇"}
LETRA: dict[str, Reacao] = {"u": "bom", "d": "ruim", "m": "silenciar"}
SEM_BOTOES = "Esta mensagem é de antes dos botões."
SO_BOTOES = "Por enquanto só entendo os botões."


def teclado_numerado(total: int, reacoes: Mapping[int, Reacao] | None = None) -> Teclado:
    """`[1] [2] [3]…` em linhas de 5; o item com Feedback mostra o emoji ("3👍")."""
    reacoes = reacoes or {}
    botoes = [
        Botao(f"{i}{EMOJI[reacoes[i]]}" if i in reacoes else str(i), f"n:{i}")
        for i in range(1, total + 1)
    ]
    return [botoes[i : i + POR_LINHA] for i in range(0, len(botoes), POR_LINHA)]


def teclado_submenu(numero: int) -> Teclado:
    return [
        [
            Botao("👍", f"f:{numero}:u"),
            Botao("👎", f"f:{numero}:d"),
            Botao("🔇", f"f:{numero}:m"),
            Botao("↩", "v"),
        ]
    ]


class Botoes:
    """Tratador dos toques; o texto livre ainda não é tratado (fatia 5)."""

    def __init__(
        self,
        telegram: Telegram,
        estado: Estado,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._telegram = telegram
        self._estado = estado
        self._agora = agora

    def __call__(self, e: Evento) -> None:
        if isinstance(e, Texto):
            self._telegram.enviar(SO_BOTOES, silenciosa=True)
        else:
            self._toque(e)

    def _toque(self, e: Toque) -> None:
        partes = e.dados.split(":")
        try:
            if e.mensagem_id is not None and partes[0] == "n" and len(partes) == 2:
                self._abrir(e, int(partes[1]))
            elif e.mensagem_id is not None and partes[0] == "f" and len(partes) == 3:
                self._reagir(e, int(partes[1]), LETRA[partes[2]])
            elif e.mensagem_id is not None and partes == ["v"]:
                self._telegram.responder_toque(e.id)
                self._mostrar_numeros(e.mensagem_id)
            else:
                log.warning("toque desconhecido: %r", e.dados)
                self._telegram.responder_toque(e.id)
        except (ValueError, KeyError):
            log.warning("toque malformado: %r", e.dados)
            self._telegram.responder_toque(e.id)

    def _abrir(self, e: Toque, numero: int) -> None:
        item = self._estado.item(e.mensagem_id, numero)
        if item is None:
            self._telegram.responder_toque(e.id, SEM_BOTOES)
            return
        self._telegram.responder_toque(e.id, f"{numero}. {item.titulo}"[:200])
        self._trocar(e.mensagem_id, teclado_submenu(numero))

    def _reagir(self, e: Toque, numero: int, reacao: Reacao) -> None:
        if self._estado.item(e.mensagem_id, numero) is None:
            self._telegram.responder_toque(e.id, SEM_BOTOES)
            return
        self._estado.registrar_feedback(e.mensagem_id, numero, reacao, self._agora())
        self._telegram.responder_toque(e.id, f"{EMOJI[reacao]} anotado")
        self._mostrar_numeros(e.mensagem_id)

    def _mostrar_numeros(self, mensagem_id: int) -> None:
        total = self._estado.total_de_itens(mensagem_id)
        if total:
            reacoes = self._estado.reacoes_da_mensagem(mensagem_id)
            self._trocar(mensagem_id, teclado_numerado(total, reacoes))

    def _trocar(self, mensagem_id: int, teclado: Teclado) -> None:
        try:
            self._telegram.trocar_teclado(mensagem_id, teclado)
        except ErroTelegram as erro:
            # Tocar duas vezes no mesmo botão pede o mesmo teclado de novo.
            if "not modified" not in str(erro):
                raise


def tratador(telegram: Telegram, estado: Estado) -> Tratador:
    return Botoes(telegram, estado)
