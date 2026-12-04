"""Botões de Feedback das mensagens da Edição (spec 8.2, passo 3.2).

Cada mensagem de Assunto leva uma linha de números `[1] [2] [3]…`, um por Novidade. Tocar num
número troca o teclado pelo submenu `👍 👎 🔇 ↩` daquele item; 👍/👎/🔇 registram o Feedback e
voltam aos números (o item reagido ganha o emoji); ↩ volta sem registrar.

🔇 (passo 3.3) age direto só se o item tem Seguido: silencia o Seguido naquele Assunto. Sem
Seguido, pergunta primeiro: o veículo (se o item é notícia), o Assunto inteiro ou cancelar.
Todo silêncio vira um aviso com [Desfazer], e `/silencios` lista os ativos.

`callback_data` é curto porque a mensagem vem no próprio toque (o `message_id` do teclado é a
chave de `itens_enviados`):
    n:<número>         abre o submenu do item
    f:<número>:<u|d|m> 👍 / 👎 / 🔇
    s:<número>:<v|a>   confirma o 🔇 de item sem Seguido: veículo / Assunto
    d:<id>             Desfazer, no aviso do silêncio
    u:<id>             Desfazer, na lista do `/silencios` (a lista se redesenha)
    v                  ↩ (ou Cancelar) volta aos números
    r                  "Ver o resto (+N)": as omitidas da Edição, compactas (passo 3.5)
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from .bot import Evento, Texto, Toque, Tratador
from .config import Config
from .estado import Estado, ItemEnviado, Reacao, TipoDeSilencio
from .formato import formatar_resto
from .status import montar_status
from .telegram import Botao, ErroTelegram, Teclado, Telegram, escapar

log = logging.getLogger(__name__)

POR_LINHA = 5
EMOJI: dict[Reacao, str] = {"bom": "👍", "ruim": "👎", "silenciar": "🔇"}
LETRA: dict[str, Reacao] = {"u": "bom", "d": "ruim", "m": "silenciar"}
SEM_BOTOES = "Esta mensagem é de antes dos botões."
SO_BOTOES = "Por enquanto só entendo os botões, /status e /silencios."
SEM_SILENCIOS = "Nada silenciado."


def teclado_numerado(
    total: int, reacoes: Mapping[int, Reacao] | None = None, resto: int = 0
) -> Teclado:
    """`[1] [2] [3]…` em linhas de 5; o item com Feedback mostra o emoji ("3👍"). Com `resto`
    (omitidas ainda não vistas), uma linha final `[Ver o resto (+N)]`."""
    reacoes = reacoes or {}
    botoes = [
        Botao(f"{i}{EMOJI[reacoes[i]]}" if i in reacoes else str(i), f"n:{i}")
        for i in range(1, total + 1)
    ]
    linhas = [botoes[i : i + POR_LINHA] for i in range(0, len(botoes), POR_LINHA)]
    if resto:
        linhas.append([Botao(f"Ver o resto (+{resto})", "r")])
    return linhas


def teclado_submenu(numero: int) -> Teclado:
    return [
        [
            Botao("👍", f"f:{numero}:u"),
            Botao("👎", f"f:{numero}:d"),
            Botao("🔇", f"f:{numero}:m"),
            Botao("↩", "v"),
        ]
    ]


def teclado_do_silencio(numero: int, item: ItemEnviado, cfg: Config) -> Teclado:
    """Item sem Seguido: o que silenciar? O veículo (se tem), o Assunto inteiro ou nada."""
    linhas = []
    if item.veiculo:
        linhas.append([Botao(f"🔇 {item.veiculo}"[:48], f"s:{numero}:v")])
    linhas.append(
        [Botao(f"🔇 Assunto {_nome_do_assunto(cfg, item.assunto)} (tudo)", f"s:{numero}:a")]
    )
    linhas.append([Botao("Cancelar", "v")])
    return linhas


def _nome_do_assunto(cfg: Config, assunto: str) -> str:
    return cfg.assuntos[assunto].nome if assunto in cfg.assuntos else assunto


class Botoes:
    """Tratador dos toques e dos comandos `/silencios` e `/status`; o texto livre é da fatia 5."""

    def __init__(
        self,
        telegram: Telegram,
        estado: Estado,
        cfg: Config,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._telegram = telegram
        self._estado = estado
        self._cfg = cfg
        self._agora = agora

    def __call__(self, e: Evento) -> None:
        if not isinstance(e, Texto):
            self._toque(e)
        elif (comando := e.texto.split("@")[0].strip().lower()) == "/silencios":
            self._listar()
        elif comando == "/status":
            self._telegram.enviar(
                montar_status(self._estado, self._cfg, self._agora()), silenciosa=True
            )
        else:
            self._telegram.enviar(SO_BOTOES, silenciosa=True)

    def _toque(self, e: Toque) -> None:
        partes = e.dados.split(":")
        try:
            if e.mensagem_id is not None and partes[0] == "n" and len(partes) == 2:
                self._abrir(e, int(partes[1]))
            elif e.mensagem_id is not None and partes[0] == "f" and len(partes) == 3:
                self._reagir(e, int(partes[1]), LETRA[partes[2]])
            elif e.mensagem_id is not None and partes[0] == "s" and len(partes) == 3:
                self._silenciar_sem_seguido(
                    e, int(partes[1]), {"v": "veiculo", "a": "assunto"}[partes[2]]
                )
            elif e.mensagem_id is not None and partes[0] == "d" and len(partes) == 2:
                self._desfazer(e, int(partes[1]), lista=False)
            elif e.mensagem_id is not None and partes[0] == "u" and len(partes) == 2:
                self._desfazer(e, int(partes[1]), lista=True)
            elif e.mensagem_id is not None and partes == ["r"]:
                self._ver_o_resto(e)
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
        item = self._estado.item(e.mensagem_id, numero)
        if item is None:
            self._telegram.responder_toque(e.id, SEM_BOTOES)
        elif reacao != "silenciar":
            self._estado.registrar_feedback(e.mensagem_id, numero, reacao, self._agora())
            self._telegram.responder_toque(e.id, f"{EMOJI[reacao]} anotado")
            self._mostrar_numeros(e.mensagem_id)
        elif item.seguido:
            self._silenciar(e, item, "seguido", item.seguido, self._nome_do_seguido(item))
        else:
            self._telegram.responder_toque(e.id, "Silenciar o quê?")
            self._trocar(e.mensagem_id, teclado_do_silencio(numero, item, self._cfg))

    def _silenciar_sem_seguido(self, e: Toque, numero: int, tipo: TipoDeSilencio) -> None:
        item = self._estado.item(e.mensagem_id, numero)
        if item is None or (tipo == "veiculo" and not item.veiculo):
            self._telegram.responder_toque(e.id, SEM_BOTOES)
        elif tipo == "veiculo":
            self._silenciar(e, item, "veiculo", item.veiculo, item.veiculo)
        else:
            self._silenciar(
                e, item, "assunto", item.assunto, _nome_do_assunto(self._cfg, item.assunto)
            )

    def _silenciar(
        self, e: Toque, item: ItemEnviado, tipo: TipoDeSilencio, alvo: str, nome: str
    ) -> None:
        """Grava o silêncio e o Feedback 🔇, volta aos números e manda o aviso com Desfazer."""
        agora = self._agora()
        assunto = _nome_do_assunto(self._cfg, item.assunto)
        descricao = f"Assunto {nome}" if tipo == "assunto" else f"{nome} ({assunto})"
        silencio_id, novo = self._estado.silenciar(item.assunto, tipo, alvo, descricao, agora)
        self._estado.registrar_feedback(e.mensagem_id, item.numero, "silenciar", agora)
        self._telegram.responder_toque(e.id, "🔇 silenciado" if novo else "🔇 já estava silenciado")
        self._mostrar_numeros(e.mensagem_id)
        self._telegram.enviar(
            f"🔇 Silenciado: <b>{escapar(descricao)}</b>. Não aparece mais nas Edições.",
            silenciosa=True,
            teclado=[[Botao("↩ Desfazer", f"d:{silencio_id}")]],
        )

    def _nome_do_seguido(self, item: ItemEnviado) -> str:
        seguido = next((s for s in self._cfg.seguidos if s.id == item.seguido), None)
        return seguido.nome if seguido else item.seguido

    def _desfazer(self, e: Toque, silencio_id: int, *, lista: bool) -> None:
        silencio = self._estado.desfazer_silencio(silencio_id, self._agora())
        self._telegram.responder_toque(e.id, "↩ desfeito" if silencio else "Já estava desfeito")
        if lista:
            self._redesenhar_lista(e.mensagem_id)
        elif silencio:
            self._telegram.editar_texto(
                e.mensagem_id, f"↩ Silêncio desfeito: <b>{escapar(silencio.descricao)}</b>."
            )
        else:
            self._telegram.editar_texto(e.mensagem_id, "↩ Silêncio já desfeito.")

    def _listar(self) -> None:
        texto, teclado = self._lista()
        self._telegram.enviar(texto, silenciosa=True, teclado=teclado)

    def _redesenhar_lista(self, mensagem_id: int) -> None:
        texto, teclado = self._lista()
        self._telegram.editar_texto(mensagem_id, texto, teclado)

    def _lista(self) -> tuple[str, Teclado | None]:
        ativos = self._estado.silencios_ativos()
        if not ativos:
            return SEM_SILENCIOS, None
        linhas = [f"{i}. {escapar(s.descricao)}" for i, s in enumerate(ativos, start=1)]
        botoes = [Botao(f"↩ {i}", f"u:{s.id}") for i, s in enumerate(ativos, start=1)]
        teclado = [botoes[i : i + POR_LINHA] for i in range(0, len(botoes), POR_LINHA)]
        return "<b>Silenciado</b> (toque no número para desfazer)\n" + "\n".join(linhas), teclado

    def _ver_o_resto(self, e: Toque) -> None:
        resto = self._estado.resto_da_mensagem(e.mensagem_id)
        if resto is None:
            self._telegram.responder_toque(e.id, SEM_BOTOES)
        elif resto.enviado:
            self._telegram.responder_toque(e.id, "Já enviei o resto")
            self._mostrar_numeros(e.mensagem_id)
        else:
            self._telegram.responder_toque(e.id, f"Enviando {resto.total}…")
            edicao = self._estado.edicao(resto.edicao_id)
            omitidas = self._estado.omitidas_da(resto.edicao_id)
            texto = formatar_resto(omitidas, self._cfg, edicao.registrada_em)
            self._telegram.enviar(texto, silenciosa=True)
            self._estado.marcar_resto_enviado(resto.edicao_id, self._agora())
            self._mostrar_numeros(e.mensagem_id)

    def _mostrar_numeros(self, mensagem_id: int) -> None:
        total = self._estado.total_de_itens(mensagem_id)
        if total:
            reacoes = self._estado.reacoes_da_mensagem(mensagem_id)
            resto = self._estado.resto_da_mensagem(mensagem_id)
            pendente = resto.total if resto and not resto.enviado else 0
            self._trocar(mensagem_id, teclado_numerado(total, reacoes, pendente))

    def _trocar(self, mensagem_id: int, teclado: Teclado) -> None:
        try:
            self._telegram.trocar_teclado(mensagem_id, teclado)
        except ErroTelegram as erro:
            # Tocar duas vezes no mesmo botão pede o mesmo teclado de novo.
            if "not modified" not in str(erro):
                raise


def tratador(telegram: Telegram, estado: Estado, cfg: Config) -> Tratador:
    return Botoes(telegram, estado, cfg)
