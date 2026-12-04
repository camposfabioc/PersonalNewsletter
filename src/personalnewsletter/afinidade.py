"""Aprendizado por similaridade (spec 8.2, passo 3.4): 👍/👎 deslocam a pontuação de notícias
parecidas com as que o leitor reagiu.

`afinidade` de uma notícia = soma, sobre as reações do leitor no mesmo Assunto, de
sinal (👍 +1, 👎 −1) × quão acima de `LIMIAR` está a similaridade dos títulos (0 em `LIMIAR`,
1 em similaridade 1), limitada a ±`LIMITE`. Entra na pontuação somada à importância (nº de
veículos): um 👎 forte vale um veículo a menos, e reações parecidas se acumulam.

`LIMIAR` = 0,70, medido em 13/11 com os títulos do acervo real (embeddings `embeddinggemma`,
prompt de similaridade de frases): pares aleatórios de um mesmo Assunto ficam em 0,43–0,56
(p95 0,56–0,65); o que é do mesmo assunto fica acima de ~0,70 (Black Friday da Nintendo
0,75–0,85, base lunar 0,74–0,77, queda do Bitcoin 0,79–0,83) e 0,60–0,68 é meio a meio. Só os
títulos de molde do Gematsu ("X coming to PS5 on…") chegam a 0,73 sem relação, então a escala
proporcional os deixa quase sem efeito.

Fora: Assuntos com `agrupar: false` (Milhas: títulos de molde dão 0,97 entre promoções
diferentes) e tudo que não é notícia (jogos, shows e lançamentos têm Seguido ou tipo próprio).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from .embeddings import Vetor, similaridade
from .estado import ReacaoAoItem
from .novidade import Novidade

LIMIAR = 0.70
LIMITE = 1.0


def calcular(
    novidades: Iterable[Novidade],
    reacoes: Sequence[ReacaoAoItem],
    vetores: Mapping[str, Vetor],
    sem: frozenset[str] = frozenset(),
) -> dict[str, float]:
    """chave da Novidade → afinidade, só das que têm alguma (≠ 0). `vetores`: título → vetor
    (de todas as notícias e de todas as reações)."""
    afinidades: dict[str, float] = {}
    for n in novidades:
        if n.tipo != "noticia" or n.assunto in sem:
            continue
        total = 0.0
        for r in reacoes:
            if r.assunto != n.assunto:
                continue
            s = similaridade(vetores[n.titulo], vetores[r.titulo])
            if s > LIMIAR:
                total += r.sinal * (s - LIMIAR) / (1 - LIMIAR)
        total = max(-LIMITE, min(LIMITE, total))
        if total:
            afinidades[n.chave] = total
    return afinidades
