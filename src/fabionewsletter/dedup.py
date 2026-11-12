"""Deduplicação determinística (spec 7.4): uma Novidade por chave, e nada que já foi entregue.

A chave vem da Fonte (jogo = tipo + data + times), então o mesmo jogo coletado pelas Fontes de
dois Seguidos (PSV × Chelsea na Champions) tem a mesma chave. A deduplicação de notícias por
similaridade é outra etapa (passo 2.5).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from .novidade import Novidade


def deduplicar(
    novidades: Iterable[Novidade],
    ja_entregues: Callable[[Iterable[str]], set[str]],
) -> list[Novidade]:
    """Mantém a ordem de chegada da primeira ocorrência de cada chave; entre duplicatas fica a
    mais completa (empate: a primeira). Remove as chaves que `ja_entregues` reconhece."""
    escolhidas: dict[str, Novidade] = {}
    for n in novidades:
        atual = escolhidas.get(n.chave)
        if atual is None or _riqueza(n) > _riqueza(atual):
            escolhidas[n.chave] = n
    entregues = ja_entregues(escolhidas.keys()) if escolhidas else set()
    return [n for chave, n in escolhidas.items() if chave not in entregues]


def _riqueza(n: Novidade) -> int:
    """Quanto conteúdo a Novidade traz além do essencial."""
    if n.jogo is None:
        return 0
    return sum(x is not None for x in (n.jogo.frase, n.jogo.destaques))
