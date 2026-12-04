"""Agrupamento de notícias (passo 2.5): a mesma história em Fontes diferentes vira uma linha.

**Mesma história** é decidido por dois sinais, calibrados em 40 pares reais rotulados
(tests/fixtures/agrupamento/pares.json; notas em docs/research/2026-11-12-agrupamento.md):

- similaridade dos embeddings dos títulos (prompt de similaridade de frases) ≥ `LIMIAR`; ou
- similaridade ≥ `LIMIAR_COM_NOMES` **e** palavras raras em comum ≥ `LIMIAR_NOMES`, onde "rara"
  é medida no próprio acervo (IDF): "Romancing SaGa Destinies" pesa, "Nintendo Switch" não.

A regra privilegia precisão: juntar duas histórias diferentes esconde uma delas; deixar a mesma
história em duas linhas só repete. Por isso dois itens do mesmo veículo nunca se juntam
diretamente (títulos de molde do Gematsu juntavam 7 jogos diferentes). Assuntos em que os
títulos são todos de molde (Milhas: "Azul oferece 120% de bônus…") desligam o agrupamento no
YAML (`agrupar: false`).

O grupo vira uma Novidade só: a da Fonte que vem primeiro no YAML (Fonte primária antes de
agregador), com as outras em `noticia.cobertura`; importância = nº de veículos. Também cai o
grupo parecido com uma notícia entregue nos últimos `MEMORIA` (a mesma história por outro link).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from .embeddings import Vetor, similaridade
from .novidade import Cobertura, Novidade

LIMIAR = 0.80
LIMIAR_COM_NOMES = 0.60
LIMIAR_NOMES = 0.20
MEMORIA = timedelta(days=7)


class Raridade:
    """IDF das palavras num corpus de títulos (o acervo recente)."""

    def __init__(self, titulos: Iterable[str]) -> None:
        conjuntos = [palavras(t) for t in titulos]
        self.n = len(conjuntos)
        self.df = Counter(p for c in conjuntos for p in c)

    def peso(self, palavra: str) -> float:
        return math.log((self.n + 1) / (self.df.get(palavra, 0) + 1))

    def em_comum(self, a: str, b: str) -> float:
        """Jaccard ponderado pela raridade: 1 = mesmas palavras; 0 = nada raro em comum."""
        pa, pb = palavras(a), palavras(b)
        uniao = sum(self.peso(p) for p in pa | pb)
        return sum(self.peso(p) for p in pa & pb) / uniao if uniao else 0.0


def palavras(titulo: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", titulo.lower().replace("’", "'")))


def mesma_historia(a: str, b: str, va: Vetor, vb: Vetor, raridade: Raridade) -> bool:
    s = similaridade(va, vb)
    return s >= LIMIAR or (s >= LIMIAR_COM_NOMES and raridade.em_comum(a, b) >= LIMIAR_NOMES)


@dataclass(frozen=True)
class Entregue:
    """Notícia entregue recentemente, para não voltar por outro link."""

    assunto: str
    titulo: str


def agrupar(
    novidades: Sequence[Novidade],
    vetores: dict[str, Vetor],
    raridade: Raridade,
    *,
    ordem_das_fontes: dict[str, int],
    sem_agrupamento: frozenset[str] = frozenset(),
    entregues: Sequence[Entregue] = (),
) -> list[Novidade]:
    """Agrupa as notícias de cada Assunto; o resto passa intacto, na mesma ordem.
    `vetores`: título → vetor (todos os títulos de notícias e de `entregues`)."""
    noticias = [
        i
        for i, n in enumerate(novidades)
        if n.tipo == "noticia" and n.noticia and n.assunto not in sem_agrupamento
    ]
    pai = {i: i for i in noticias}

    def raiz(i: int) -> int:
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    for x, i in enumerate(noticias):
        for j in noticias[x + 1 :]:
            a, b = novidades[i], novidades[j]
            # O mesmo veículo não publica a mesma história duas vezes; já títulos de molde
            # ("X coming to PS5 on November 26", no Gematsu) parecem iguais e não são.
            mesmo_veiculo = a.noticia.veiculo == b.noticia.veiculo
            if (
                a.assunto == b.assunto
                and not mesmo_veiculo
                and _mesma(a.titulo, b.titulo, vetores, raridade)
            ):
                pai[raiz(j)] = raiz(i)

    grupos: dict[int, list[int]] = {}
    for i in noticias:
        grupos.setdefault(raiz(i), []).append(i)

    # O grupo sai na posição do seu primeiro membro (membros já vêm em ordem de índice).
    no_lugar_do_primeiro: dict[int, Novidade | None] = {}
    for membros in grupos.values():
        itens = [novidades[i] for i in membros]
        ja_chegou = any(
            e.assunto == itens[0].assunto and _mesma(n.titulo, e.titulo, vetores, raridade)
            for n in itens
            for e in entregues
        )
        no_lugar_do_primeiro[membros[0]] = None if ja_chegou else _juntar(itens, ordem_das_fontes)

    saida = []
    for i, n in enumerate(novidades):
        if i not in pai:
            saida.append(n)  # não é notícia agrupável
        elif no_lugar_do_primeiro.get(i) is not None:
            saida.append(no_lugar_do_primeiro[i])
    return saida


def _mesma(a: str, b: str, vetores: dict[str, Vetor], raridade: Raridade) -> bool:
    return a == b or mesma_historia(a, b, vetores[a], vetores[b], raridade)


def _juntar(itens: list[Novidade], ordem_das_fontes: dict[str, int]) -> Novidade:
    itens = sorted(itens, key=lambda n: (ordem_das_fontes.get(n.fonte, 10**6), n.quando))
    principal, outras = itens[0], itens[1:]
    if not outras:
        return principal
    cobertura = tuple(
        Cobertura(
            chave=n.chave, fonte=n.fonte, veiculo=n.noticia.veiculo, titulo=n.titulo, url=n.url
        )
        for n in outras
    )
    return replace(principal, noticia=replace(principal.noticia, cobertura=cobertura))
