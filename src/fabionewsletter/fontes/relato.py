"""Relato de jogo em português a partir do RSS de um portal (ex.: Gazeta Esportiva por time).

Depois de um resultado, procura no feed a matéria publicada logo após o jogo que cita os dois
times, descartando galerias, vídeos, base, escalação etc. Sem relato, nada muda.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import feedparser
import httpx

from ..novidade import Jogo
from . import ErroDeFonte, buscar

# O relato sai quando o jogo acaba (~1h50 depois do início) e até umas horas depois.
DEPOIS_DO_INICIO = (timedelta(minutes=80), timedelta(hours=6))

NAO_E_RELATO = re.compile(
    r"\b(veja|fotos?|melhores momentos|v[ií]deo|atua[cç][oõ]es|notas|sub-?\d+|feminin[oa]|"
    r"escala[cç][aã]o|prov[aá]vel|onde assistir|ao vivo|desfalques?|perde (trio|dupla)|"
    r"pendurados?|ingressos?|arbitragem|[aá]rbitro)\b",
    re.IGNORECASE,
)

# Como os portais chamam times que a ESPN escreve diferente.
APELIDOS = {
    "internacional": ["inter"],
    "athletico paranaense": ["athletico", "athletico-pr"],
    "atletico-mg": ["atletico mineiro", "galo"],
    "vasco da gama": ["vasco"],
    "red bull bragantino": ["bragantino"],
}


@dataclass(frozen=True)
class Entrada:
    titulo: str
    resumo: str
    url: str
    publicado: datetime


def buscar_entradas(http: httpx.Client, url: str, **kwargs) -> list[Entrada]:
    resposta = buscar(http, url, **kwargs)
    feed = feedparser.parse(resposta.content)
    if feed.bozo and not feed.entries:
        raise ErroDeFonte(f"{url}: RSS ilegível ({feed.bozo_exception})")
    return entradas(feed.entries)


def entradas(itens: Iterable[dict]) -> list[Entrada]:
    saida = []
    for item in itens:
        data = item.get("published_parsed") or item.get("updated_parsed")
        if not data or not item.get("title") or not item.get("link"):
            continue
        saida.append(
            Entrada(
                titulo=html.unescape(item["title"]).strip(),
                resumo=_texto(item.get("summary", "")),
                url=item["link"],
                publicado=datetime(*data[:6], tzinfo=UTC),
            )
        )
    return saida


def encontrar_relato(candidatas: Iterable[Entrada], jogo: Jogo) -> Entrada | None:
    """A primeira matéria publicada depois do jogo que cita os dois times e não é acessória."""
    de, ate = (jogo.inicio + d for d in DEPOIS_DO_INICIO)
    times = [
        _nomes(jogo.mandante, jogo.mandante_curto),
        _nomes(jogo.visitante, jogo.visitante_curto),
    ]
    validas = [
        e
        for e in candidatas
        if de <= e.publicado <= ate
        and not NAO_E_RELATO.search(_normal(e.titulo))
        and all(_cita(e.titulo, nomes) for nomes in times)
    ]
    return min(validas, key=lambda e: e.publicado, default=None)


def _nomes(nome: str, curto: str | None) -> set[str]:
    nomes = {_normal(n) for n in (nome, curto) if n and n.strip()}
    for n in list(nomes):
        nomes.update(_normal(a) for a in APELIDOS.get(n, []))
    return nomes


def _cita(titulo: str, nomes: set[str]) -> bool:
    titulo = _normal(titulo)
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", titulo) for n in nomes)


def _normal(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def _texto(html_bruto: str) -> str:
    texto = html.unescape(re.sub(r"<[^>]+>", " ", html_bruto))
    texto = re.split(r"\bO post\b", texto)[0]  # rodapé padrão do WordPress
    return re.sub(r"\s+", " ", texto).strip()
