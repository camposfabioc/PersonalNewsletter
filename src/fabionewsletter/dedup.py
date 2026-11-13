"""Deduplicação determinística (spec 7.4): uma Novidade por chave, e nada que já foi entregue.

A chave vem da Fonte (jogo = tipo + data + times), então o mesmo jogo coletado pelas Fontes de
dois Seguidos (PSV × Chelsea na Champions) tem a mesma chave. A deduplicação de notícias por
similaridade é outra etapa (passo 2.5).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from .novidade import Cobertura, Novidade


def deduplicar(
    novidades: Iterable[Novidade],
    ja_entregues: Callable[[Iterable[str]], set[str]],
) -> list[Novidade]:
    """Mantém a ordem de chegada da primeira ocorrência de cada chave; entre duplicatas fica a
    mais completa (empate: a primeira). Remove as chaves que `ja_entregues` reconhece."""
    escolhidas: dict[str, Novidade] = {}
    for n in novidades:
        atual = escolhidas.get(n.chave)
        if atual is None:
            escolhidas[n.chave] = n
        elif _riqueza(n) > _riqueza(atual):
            escolhidas[n.chave] = _com_cobertura(n, atual)
        else:
            escolhidas[n.chave] = _com_cobertura(atual, n)
    entregues = ja_entregues(escolhidas.keys()) if escolhidas else set()
    return [n for chave, n in escolhidas.items() if chave not in entregues]


def _com_cobertura(fica: Novidade, sai: Novidade) -> Novidade:
    """O mesmo link vindo de outra Fonte (ex.: o HN apontando para o post da Anthropic) conta
    como cobertura: a importância da notícia sobe."""
    if not (fica.noticia and sai.noticia) or fica.fonte == sai.fonte:
        return fica
    if any(c.fonte == sai.fonte for c in fica.noticia.cobertura):
        return fica
    extra = Cobertura(sai.chave, sai.fonte, sai.noticia.veiculo, sai.titulo, sai.url)
    return replace(fica, noticia=replace(fica.noticia, cobertura=(*fica.noticia.cobertura, extra)))


def _riqueza(n: Novidade) -> int:
    """Quanto conteúdo a Novidade traz além do essencial. Show: o do artista ou do festival
    Seguido vale mais que o do club (vai para Shows, com ⭐)."""
    if n.show is not None:
        return 0 if n.fonte.startswith("ra_club:") else 1
    if n.lancamento_jogo is not None:  # o mesmo artigo do Gematsu como lançamento
        return 2 if n.seguido else 1
    if n.jogo is None:
        return 0
    return sum(x is not None for x in (n.jogo.frase, n.jogo.destaques))
