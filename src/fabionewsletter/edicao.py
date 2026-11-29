"""Orquestrador da Edição (spec 7): janela → coletar → dedup → formatar → enviar → registrar.

Falha de uma Fonte não derruba a Edição (fica na saúde das Fontes). Falha geral vira uma linha
de aviso no Telegram e uma Edição com status "falhou", que não move a janela.

Fontes acumuláveis (RSS) passam pelo acervo (ver `acervo.py`): `coletar()` roda a cada poucas
horas e também no começo da Edição; a Edição lê do acervo o que cai na janela de cada Assunto.
Fontes diretas (ESPN) são consultadas na hora com a janela da Edição.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx

from . import acervo, afinidade, hype
from .agrupamento import MEMORIA, Entregue, Raridade, agrupar
from .botoes import teclado_numerado
from .config import Config, Participacao, Seguido
from .dedup import deduplicar
from .embeddings import Embeddings, ErroDeEmbedding
from .estado import Estado, entregues_de
from .filtro import filtrar
from .fontes import (
    deezer,
    espn,
    espn_rodada,
    gematsu,
    github,
    musicbrainz,
    partyflock,
    ra,
    rss,
)
from .formato import Mensagem, formatar_edicao
from .janela import (
    FUSO,
    TETO_DIAS,
    Janela,
    dias_antes,
    fim_da_agenda,
    janela_da_edicao,
    tipo_da_edicao,
)
from .novidade import Novidade
from .orcamento import aviso_de_omitidas, cortar
from .preferencias import Preferencias
from .status import avisos_de_fontes
from .telegram import Teclado
from .traducao import ErroDeTraducao, Tradutor, traduzir_holandes

log = logging.getLogger(__name__)

# (Fonte, Seguido ou None se a Fonte é do Assunto, janela, http) -> Novidades candidatas
Coletor = Callable[[Any, Seguido | None, Janela, httpx.Client], list[Novidade]]

# Tipos de Fonte já implementados; os outros do YAML são pulados até ganharem coletor.
COLETORES: dict[str, Coletor] = {
    "espn": espn.coletar,
    "espn_rodada": espn_rodada.coletar,
    "rss": rss.coletar,
    "gematsu": gematsu.coletar,
    "github_trending": github.coletar,
    "deezer": deezer.coletar,
    "deezer_selo": deezer.coletar_selo,
    "musicbrainz": musicbrainz.coletar,
    "ra_artista": ra.coletar,
    "ra_promotor": ra.coletar,
    "ra_club": ra.coletar,
    "partyflock": partyflock.coletar,
}
MEMORIA_DO_FEEDBACK = timedelta(days=60)  # 👍/👎 mais antigos deixam de pesar
# Os que publicam conteúdo com data e passam pelo acervo; o resto é consultado na hora.
ACUMULAVEIS: frozenset[str] = frozenset(
    {"rss", "gematsu", "ra_artista", "ra_promotor", "ra_club", "partyflock"}
)


class Mensageiro(Protocol):
    def enviar(
        self, texto: str, *, silenciosa: bool = False, teclado: Teclado | None = None
    ) -> list[int]: ...


@dataclass
class Resultado:
    tipo: str
    janela: Janela
    mensagens: list[Mensagem] = field(default_factory=list)
    falhas: dict[str, str] = field(default_factory=dict)  # Fonte.chave → erro
    enviada: bool = False
    pulada: str | None = None  # motivo, se nada foi feito
    omitidas: list[Novidade] = field(default_factory=list)  # cortadas pelo Orçamento ou teto
    segundos: float = 0.0  # tempo de leitura estimado


class ErroDaEdicao(Exception):
    """A Edição não pôde ser gerada ou enviada por inteiro."""


@dataclass
class ResultadoColeta:
    novidades: list[Novidade] = field(default_factory=list)  # o que as Fontes devolveram agora
    novas: int = 0  # quantas não estavam no acervo
    apagadas: int = 0  # candidatas velhas removidas pela retenção
    falhas: dict[str, str] = field(default_factory=dict)


def coletar(
    cfg: Config,
    estado: Estado,
    http: httpx.Client,
    agora: datetime,
    *,
    gravar: bool = True,
    coletores: dict[str, Coletor] | None = None,
    acumulaveis: frozenset[str] = ACUMULAVEIS,
) -> ResultadoColeta:
    """Coleta todas as Fontes acumuláveis (de qualquer Assunto e Edição) para o acervo.
    Com `gravar=False` (dry-run) só devolve o que veio, sem tocar no banco."""
    coletores = COLETORES if coletores is None else coletores
    r = ResultadoColeta()
    ampla = Janela(inicio=agora - acervo.RETENCAO, fim=agora, inicio_semana=agora - acervo.RETENCAO)
    fontes = list(_fontes_acumulaveis(cfg, coletores, acumulaveis))
    for seguido, fonte in fontes:
        try:
            r.novidades += coletores[fonte.tipo](fonte, seguido, ampla, http)
        except Exception as e:
            r.falhas[fonte.chave] = f"{type(e).__name__}: {e}"
            log.warning("Fonte %s falhou: %s", fonte.chave, e)
    if gravar:
        r.novas = estado.guardar_candidatas(r.novidades, agora, acervo.momento)
        r.apagadas = estado.apagar_candidatas(agora - acervo.RETENCAO, agora)
        for chave in dict.fromkeys(f.chave for _, f in fontes):
            estado.registrar_coleta(chave, agora, erro=r.falhas.get(chave))
    return r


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
    acumulaveis: frozenset[str] = ACUMULAVEIS,
    embeddings: Embeddings | None = None,  # sem ele, não há agrupamento de notícias
    tradutor: Tradutor | None = None,  # sem ele, títulos em holandês ficam em holandês
) -> Resultado:
    coletores = COLETORES if coletores is None else coletores
    diretos = {t: c for t, c in coletores.items() if t not in acumulaveis}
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
        candidatas = _coletar(cfg, tipo, janela, http, diretos, resultado.falhas)
        if not dry_run:
            _registrar_saude(estado, cfg, tipo, diretos, resultado.falhas, agora)
        coleta = coletar(
            cfg,
            estado,
            http,
            agora,
            gravar=not dry_run,
            coletores=coletores,
            acumulaveis=acumulaveis,
        )
        resultado.falhas.update(coleta.falhas)
        candidatas += _do_acervo(cfg, estado, tipo, janela, agora, coleta, coletores, acumulaveis)
        preferencias = Preferencias.do_estado(estado)
        cfg = preferencias.aplicar(cfg)  # Assuntos reordenados pelos votos do leitor
        novidades = deduplicar(filtrar(candidatas, cfg), _ja_entregues(estado, tipo))
        novidades = [n for n in novidades if not preferencias.silencia(n)]
        novidades = hype.aplicar(novidades, candidatas)
        novidades = _agrupar(cfg, estado, novidades, agora, embeddings, resultado.falhas)
        preferencias = _com_afinidade(
            preferencias, cfg, estado, novidades, agora, embeddings, resultado.falhas
        )
        corte = cortar(novidades, cfg, tipo, preferencias)
        resultado.omitidas, resultado.segundos = corte.omitidas, corte.segundos
        escolhidas = _traduzir(corte.escolhidas, tradutor, estado, agora, dry_run, resultado.falhas)
        rodape = [aviso_de_omitidas(len(corte.omitidas))] if corte.omitidas else []
        rodape += avisos_de_fontes(estado, cfg, agora)
        resultado.mensagens = formatar_edicao(escolhidas, cfg, agora, rodape=rodape)
        if dry_run:
            return resultado

        ultima = len(resultado.mensagens) - 1
        com_itens: list[int] = []
        for i, mensagem in enumerate(resultado.mensagens):
            # Só a 1ª notifica. O teclado vai na última parte da mensagem (a que o leitor toca);
            # o "ver o resto" fica na última mensagem, junto do aviso de omitidas.
            resto = len(corte.omitidas) if i == ultima else 0
            ids = mensageiro.enviar(
                mensagem.texto,
                silenciosa=i > 0,
                teclado=teclado_numerado(len(mensagem.novidades), resto=resto) or None,
            )
            enviadas.extend(mensagem.novidades)
            estado.guardar_itens(ids[-1], mensagem.novidades, agora)
            com_itens += ids[-1:] if mensagem.novidades else []
        estado.registrar_entrega(
            tipo,
            janela.inicio,
            janela.fim,
            entregues_de(enviadas),
            agora,
            corte.omitidas,
            mensagens=com_itens,
        )
        resultado.enviada = True
        return resultado
    except Exception as e:
        erro = f"{type(e).__name__}: {e}"
        log.exception("Edição falhou")
        if not dry_run:
            estado.registrar_falha(
                tipo, janela.inicio, janela.fim, erro, agora, entregues_de(enviadas)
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


def _fontes_acumulaveis(
    cfg: Config, coletores: dict[str, Coletor], acumulaveis: frozenset[str]
) -> Iterable[tuple[Seguido | None, Any]]:
    """Todas as Fontes acumuláveis do YAML, de qualquer Assunto e Edição."""
    for seguido in cfg.seguidos:
        for fonte in seguido.fontes:
            if fonte.tipo in acumulaveis and fonte.tipo in coletores:
                yield seguido, fonte
    for assunto_id, assunto in cfg.assuntos.items():
        for fonte in assunto.fontes:
            if fonte.tipo in acumulaveis and fonte.tipo in coletores:
                yield None, fonte.model_copy(update={"assunto": assunto_id})


def _do_acervo(
    cfg: Config,
    estado: Estado,
    tipo: str,
    janela: Janela,
    agora: datetime,
    coleta: ResultadoColeta,
    coletores: dict[str, Coletor],
    acumulaveis: frozenset[str],
) -> list[Novidade]:
    """Candidatas do acervo que caem na janela do seu Assunto nesta Edição.
    A coleta de agora entra por cima, em memória: no dry-run ela não foi gravada; fora dele,
    o que já está no acervo tem prioridade e nada muda."""
    desde = min(janela.inicio, janela.inicio_semana)
    lidas = {(n.chave, n.fonte): (n, m) for n, m in estado.candidatas(desde, janela.fim)}
    gravados = estado.momentos((n.chave, n.fonte) for n in coleta.novidades)
    conhecidas = estado.fontes_no_acervo(n.fonte for n in coleta.novidades)
    for n in coleta.novidades:
        m = gravados.get((n.chave, n.fonte)) or acervo.momento(
            n.quando, agora, fonte_nova=n.fonte not in conhecidas, tipo=n.tipo
        )
        lidas.setdefault((n.chave, n.fonte), (n, m))

    if tipo == "sabado":
        # Shows do sábado são agenda: valem pela data do evento, não pelo dia em que chegaram.
        for n, m in estado.shows_do_acervo(agora):
            lidas.setdefault((n.chave, n.fonte), (n, m))
    hoje = agora.astimezone(FUSO).date()
    # Na Diária o show é anúncio (a data que for), mas olha `TETO_DIAS` para trás, não só desde
    # a última Edição: o sábado não entrega anúncios, e os de sexta 08:00 a sábado 08:00 saem
    # na segunda. O que já saiu não repete (dedup).
    anuncios_desde = dias_antes(agora, TETO_DIAS)

    ativas = {f.chave for _, f in _fontes_acumulaveis(cfg, coletores, acumulaveis)}
    saida = []
    for n, momento in lidas.values():
        assunto = cfg.assuntos.get(n.assunto)
        participacao = assunto.edicoes.get(tipo) if assunto else None
        if n.fonte not in ativas or participacao is None:
            continue
        if participacao.so_seguidos and n.seguido is None:
            continue
        if n.show is not None:
            # Começa hoje ou depois, ou ainda está rolando (festival de vários dias). Festa que
            # começou ontem e acabou às 6h de hoje (`fim` = hoje) já passou.
            em_curso = n.show.data >= hoje or n.show.fim > hoje
            if tipo == "sabado":
                # Agenda da semana + o que um DJ Seguido confirmou nesta semana, em qualquer
                # data (inclusive ano que vem). Na Diária ele já saiu como anúncio; aqui é o
                # resumo da semana, e o que saiu num sábado não volta no outro (`ja_na_agenda`).
                entra = n.show.data <= fim_da_agenda(agora) or (
                    n.fonte.startswith("ra_artista:") and janela.contem(momento, semana=True)
                )
            else:
                entra = anuncios_desde < momento <= janela.fim
            if em_curso and entra:
                saida.append(n)
        elif _janela_da(participacao, janela).contem(momento):
            saida.append(n)
    return saida


def _ja_entregues(estado: Estado, tipo: str) -> Callable[[Iterable[str]], set[str]]:
    """Na Edição de Sábado os shows são agenda: um show que só saiu como anúncio na Diária
    entra de novo; só a agenda de um sábado anterior (ou nada) o impede."""
    if tipo != "sabado":
        return estado.ja_entregues

    def reconhece(chaves: Iterable[str]) -> set[str]:
        chaves = list(chaves)
        shows = [c for c in chaves if c.startswith("show:")]
        outras = [c for c in chaves if not c.startswith("show:")]
        return estado.ja_entregues(outras) | estado.ja_na_agenda(shows)

    return reconhece


def _com_afinidade(
    preferencias: Preferencias,
    cfg: Config,
    estado: Estado,
    novidades: list[Novidade],
    agora: datetime,
    embeddings: Embeddings | None,
    falhas: dict[str, str],
) -> Preferencias:
    """Acrescenta a afinidade das notícias com os 👍/👎 recentes. Sem reação, sem embeddings ou
    com o Ollama fora do ar, a Edição sai sem ela (o Ollama fora vai para `falhas`)."""
    if embeddings is None:
        return preferencias
    sem = frozenset(a for a, assunto in cfg.assuntos.items() if not assunto.agrupar)
    reacoes = [
        r for r in estado.reacoes_a_noticias(agora - MEMORIA_DO_FEEDBACK) if r.assunto not in sem
    ]
    noticias = [n for n in novidades if n.tipo == "noticia" and n.assunto not in sem]
    if not reacoes or not noticias:
        return preferencias
    titulos = list(dict.fromkeys([n.titulo for n in noticias] + [r.titulo for r in reacoes]))
    try:
        vetores = dict(zip(titulos, embeddings.vetores(titulos, agora), strict=True))
    except ErroDeEmbedding as e:
        falhas["embeddings"] = str(e)
        log.warning("sem afinidade com o Feedback: %s", e)
        return preferencias
    return replace(preferencias, afinidades=afinidade.calcular(noticias, reacoes, vetores, sem))


def _agrupar(
    cfg: Config,
    estado: Estado,
    novidades: list[Novidade],
    agora: datetime,
    embeddings: Embeddings | None,
    falhas: dict[str, str],
) -> list[Novidade]:
    """Agrupa a mesma história de Fontes diferentes. Se o Ollama falhar, a Edição sai sem
    agrupamento (a falha vai para `falhas`, como a de uma Fonte)."""
    sem = frozenset(a for a, assunto in cfg.assuntos.items() if not assunto.agrupar)
    titulos = [n.titulo for n in novidades if n.tipo == "noticia" and n.assunto not in sem]
    if embeddings is None or not titulos:
        return novidades
    entregues = [
        Entregue(e.assunto, e.titulo)
        for e in estado.noticias_entregues_desde(agora - MEMORIA)
        if e.assunto not in sem
    ]
    todos = list(dict.fromkeys(titulos + [e.titulo for e in entregues]))
    try:
        vetores = dict(zip(todos, embeddings.vetores(todos, agora), strict=True))
    except ErroDeEmbedding as e:
        falhas["embeddings"] = str(e)
        log.warning("sem agrupamento de notícias: %s", e)
        return novidades
    corpus = [n.titulo for n, _ in estado.candidatas(agora - acervo.RETENCAO, agora)] + todos
    return agrupar(
        novidades,
        vetores,
        Raridade(corpus),
        ordem_das_fontes=_ordem_das_fontes(cfg),
        sem_agrupamento=sem,
        entregues=entregues,
    )


def _traduzir(
    novidades: list[Novidade],
    tradutor: Tradutor | None,
    estado: Estado,
    agora: datetime,
    dry_run: bool,
    falhas: dict[str, str],
) -> list[Novidade]:
    """Títulos em holandês em inglês. Se o Ollama falhar, a Edição sai com o original."""
    if tradutor is None:
        return novidades
    try:
        return traduzir_holandes(novidades, tradutor, estado, agora, somente_leitura=dry_run)
    except ErroDeTraducao as e:
        falhas["traducao"] = str(e)
        log.warning("sem tradução: %s", e)
        return novidades


def _ordem_das_fontes(cfg: Config) -> dict[str, int]:
    """Posição de cada Fonte no YAML: no grupo, fica o link da que vem primeiro."""
    chaves = [f.chave for s in cfg.seguidos for f in s.fontes]
    chaves += [f.chave for a in cfg.assuntos.values() for f in a.fontes]
    return {c: i for i, c in reversed(list(enumerate(chaves)))}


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


def _avisar(mensageiro: Mensageiro | None, erro: str) -> None:
    if mensageiro is None:
        return
    try:
        mensageiro.enviar(f"⚠️ A Edição de hoje falhou: {erro[:300]}")
    except Exception:
        log.exception("nem o aviso de erro pôde ser enviado")


def _mesmo_dia(a: datetime, b: datetime) -> bool:
    return a.astimezone(FUSO).date() == b.astimezone(FUSO).date()
