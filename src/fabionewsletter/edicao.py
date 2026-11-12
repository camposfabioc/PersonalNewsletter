"""Orquestrador da Edição (spec 7): janela → coletar → dedup → formatar → enviar → registrar.

Falha de uma Fonte não derruba a Edição (fica na saúde das Fontes). Falha geral vira uma linha
de aviso no Telegram e uma Edição com status "falhou", que não move a janela.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Protocol

import httpx

from .config import Config, Participacao, Seguido
from .dedup import deduplicar
from .estado import Estado, NovidadeEntregue
from .filtro import filtrar
from .fontes import espn, rss
from .formato import Mensagem, formatar_edicao
from .janela import FUSO, Janela, janela_da_edicao, tipo_da_edicao
from .novidade import Novidade

log = logging.getLogger(__name__)

# (Fonte, Seguido ou None se a Fonte é do Assunto, janela, http) -> Novidades candidatas
Coletor = Callable[[Any, Seguido | None, Janela, httpx.Client], list[Novidade]]

# Tipos de Fonte já implementados; os outros do YAML são pulados até ganharem coletor.
COLETORES: dict[str, Coletor] = {"espn": espn.coletar, "rss": rss.coletar}


class Mensageiro(Protocol):
    def enviar(self, texto: str, *, silenciosa: bool = False) -> list[int]: ...


@dataclass
class Resultado:
    tipo: str
    janela: Janela
    mensagens: list[Mensagem] = field(default_factory=list)
    falhas: dict[str, str] = field(default_factory=dict)  # Fonte.chave → erro
    enviada: bool = False
    pulada: str | None = None  # motivo, se nada foi feito


class ErroDaEdicao(Exception):
    """A Edição não pôde ser gerada ou enviada por inteiro."""


def executar(
    cfg: Config,
    estado: Estado,
    http: httpx.Client,
    agora: datetime,
    *,
    mensageiro: Mensageiro | None = None,
    dry_run: bool = False,
    forcar: bool = False,
    coletores: dict[str, Coletor] | None = None,
) -> Resultado:
    coletores = COLETORES if coletores is None else coletores
    tipo = tipo_da_edicao(agora)
    ultima = estado.ultima_entregue()
    janela = janela_da_edicao(agora, ultima.janela_fim if ultima else None)
    resultado = Resultado(tipo=tipo, janela=janela)

    if ultima and not forcar and _mesmo_dia(ultima.registrada_em, agora):
        resultado.pulada = "já houve uma Edição entregue hoje (use --forcar para enviar outra)"
        return resultado
    if not dry_run and mensageiro is None:
        raise ValueError("sem mensageiro só é possível rodar em dry-run")

    enviadas: list[Novidade] = []
    try:
        candidatas = _coletar(cfg, tipo, janela, http, coletores, resultado.falhas)
        if not dry_run:
            _registrar_saude(estado, cfg, tipo, coletores, resultado.falhas, agora)
        novidades = deduplicar(filtrar(candidatas, cfg), estado.ja_entregues)
        resultado.mensagens = formatar_edicao(novidades, cfg, agora)
        if dry_run:
            return resultado

        for i, mensagem in enumerate(resultado.mensagens):
            mensageiro.enviar(mensagem.texto, silenciosa=i > 0)  # só a 1ª notifica
            enviadas.extend(mensagem.novidades)
        estado.registrar_entrega(tipo, janela.inicio, janela.fim, _entregues(enviadas), agora)
        resultado.enviada = True
        return resultado
    except Exception as e:
        erro = f"{type(e).__name__}: {e}"
        log.exception("Edição falhou")
        if not dry_run:
            estado.registrar_falha(
                tipo, janela.inicio, janela.fim, erro, agora, _entregues(enviadas)
            )
            _avisar(mensageiro, erro)
        raise ErroDaEdicao(erro) from e


def _coletar(
    cfg: Config,
    tipo: str,
    janela: Janela,
    http: httpx.Client,
    coletores: dict[str, Coletor],
    falhas: dict[str, str],
) -> list[Novidade]:
    """Na ordem do YAML (é a ordem de desempate da dedup)."""
    novidades: list[Novidade] = []
    for seguido, fonte, participacao in _fontes_ativas(cfg, tipo, coletores):
        try:
            janela_dela = _janela_da(participacao, janela)
            novidades += coletores[fonte.tipo](fonte, seguido, janela_dela, http)
        except Exception as e:
            falhas[fonte.chave] = f"{type(e).__name__}: {e}"
            log.warning("Fonte %s falhou: %s", fonte.chave, e)
    return novidades


def _fontes_ativas(
    cfg: Config, tipo: str, coletores: dict[str, Coletor]
) -> Iterable[tuple[Seguido | None, Any, Participacao]]:
    """Fontes com coletor cujo Assunto entra na Edição `tipo`: primeiro as dos Seguidos, depois
    as dos próprios Assuntos (essas saem com o `assunto` preenchido, para o coletor saber).
    Com `so_seguidos`, as Fontes do próprio Assunto ficam de fora nessa Edição."""
    for seguido in cfg.seguidos:
        for fonte in seguido.fontes:
            participacao = cfg.assuntos[seguido.assunto_da(fonte)].edicoes.get(tipo)
            if fonte.tipo in coletores and participacao is not None:
                yield seguido, fonte, participacao
    for assunto_id, assunto in cfg.assuntos.items():
        participacao = assunto.edicoes.get(tipo)
        if participacao is None or participacao.so_seguidos:
            continue
        for fonte in assunto.fontes:
            if fonte.tipo in coletores:
                yield None, fonte.model_copy(update={"assunto": assunto_id}), participacao


def _janela_da(participacao: Participacao, janela: Janela) -> Janela:
    """`janela: semana` (ex.: resumo de AI no sábado) olha os últimos 7 dias."""
    if participacao.janela == "semana":
        return replace(janela, inicio=janela.inicio_semana)
    return janela


def _registrar_saude(estado, cfg, tipo, coletores, falhas, agora) -> None:
    vistas = set()
    for _, fonte, _ in _fontes_ativas(cfg, tipo, coletores):
        if fonte.chave not in vistas:
            vistas.add(fonte.chave)
            estado.registrar_coleta(fonte.chave, agora, erro=falhas.get(fonte.chave))


def _entregues(novidades: Iterable[Novidade]) -> list[NovidadeEntregue]:
    return [
        NovidadeEntregue(
            chave=n.chave,
            assunto=n.assunto,
            tipo=n.tipo,
            titulo=n.titulo,
            url=n.url,
            seguido=n.seguido,
        )
        for n in novidades
    ]


def _avisar(mensageiro: Mensageiro | None, erro: str) -> None:
    if mensageiro is None:
        return
    try:
        mensageiro.enviar(f"⚠️ A Edição de hoje falhou: {erro[:300]}")
    except Exception:
        log.exception("nem o aviso de erro pôde ser enviado")


def _mesmo_dia(a: datetime, b: datetime) -> bool:
    return a.astimezone(FUSO).date() == b.astimezone(FUSO).date()
