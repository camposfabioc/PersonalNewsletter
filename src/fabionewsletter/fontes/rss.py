"""Fonte RSS/Atom genérica (spec 6): busca o feed, normaliza as entradas e recorta pela janela.

O feedparser já devolve as datas em UTC, venham elas em `+0000`, `GMT`, `-0300` ou ISO 8601.
Entrada sem título, link ou data é ignorada; um feed com entradas mas nenhuma utilizável é erro
da Fonte (aparece na saúde), não "nada novo".
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx

from .. import filtro
from ..config import FonteRss, Seguido
from ..janela import Janela
from ..novidade import Noticia, Novidade
from . import ErroDeFonte, buscar

RESUMO_MAX = 600  # caracteres; o resumo serve ao Filtro e aos embeddings, não vai na mensagem

# Parâmetros que só rastreiam o clique: não mudam o conteúdo nem a identidade da notícia.
RASTREIO = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid)$", re.IGNORECASE)

# "The post X appeared first on Y." / "O post X apareceu primeiro em Y."
RODAPE_WORDPRESS = re.compile(
    r"\b(The post|O post)\s.*?\s(appeared first on|apareceu primeiro em)\s.*$", re.DOTALL
)


@dataclass(frozen=True)
class Entrada:
    titulo: str
    resumo: str
    url: str
    publicado: datetime  # UTC
    tags: tuple[str, ...] = ()


def coletar(
    fonte: FonteRss,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    ler: Callable[..., list[Entrada]] | None = None,  # padrão: buscar_entradas
) -> list[Novidade]:
    """Notícias do feed publicadas dentro da janela, na ordem do feed."""
    ler = ler or buscar_entradas
    assunto = seguido.assunto_da(fonte) if seguido else fonte.assunto
    if assunto is None:  # o orquestrador preenche o Assunto das Fontes diretas
        raise ValueError(f"{fonte.chave}: Fonte sem Assunto")
    veiculo = fonte.nome or _host(fonte.url)

    novidades = []
    for e in ler(http, fonte.url):
        if not janela.contem(e.publicado):
            continue
        if not filtro.passa(fonte.filtro, "\n".join([e.titulo, " · ".join(e.tags)]), e.resumo):
            continue
        url = url_limpa(e.url)
        novidades.append(
            Novidade(
                chave=f"noticia:{identidade_da_url(url)}",
                tipo="noticia",
                assunto=assunto,
                fonte=fonte.chave,
                quando=e.publicado,
                titulo=e.titulo,
                url=url,
                seguido=seguido.id if seguido else None,
                noticia=Noticia(veiculo=veiculo, idioma=fonte.idioma, resumo=e.resumo, tags=e.tags),
            )
        )
    return novidades


def buscar_entradas(http: httpx.Client, url: str, **kwargs) -> list[Entrada]:
    resposta = buscar(http, url, **kwargs)
    feed = feedparser.parse(
        resposta.content,
        response_headers={"content-type": resposta.headers.get("content-type", "")},
    )
    # `bozo` sozinho não basta: content-type errado ou XML levemente quebrado ainda dão um
    # feed útil. Ilegível é quando nem a versão (rss20, atom10…) foi reconhecida.
    if not feed.version and not feed.entries:
        raise ErroDeFonte(f"{url}: feed ilegível ({type(feed.bozo_exception).__name__})")
    lidas = entradas(feed.entries)
    if feed.entries and not lidas:
        raise ErroDeFonte(f"{url}: nenhuma entrada com título, link e data")
    return lidas


def entradas(itens: Iterable[dict]) -> list[Entrada]:
    saida = []
    for item in itens:
        data = item.get("published_parsed") or item.get("updated_parsed")
        titulo = _texto(item.get("title", ""))
        link = (item.get("link") or "").strip()
        if not data or not titulo or not link.startswith(("http://", "https://")):
            continue
        tags = tuple(t for t in ((x.get("term") or "").strip() for x in item.get("tags", [])) if t)
        saida.append(
            Entrada(
                titulo=titulo,
                resumo=_texto(item.get("summary", ""))[:RESUMO_MAX],
                url=link,
                publicado=datetime(*data[:6], tzinfo=UTC),
                tags=tags,
            )
        )
    return saida


def url_limpa(url: str) -> str:
    """Sem fragmento nem parâmetros de rastreio; host em minúsculas."""
    p = urlsplit(url.strip())
    query = urlencode(
        [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not RASTREIO.match(k)]
    )
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, query, ""))


def identidade_da_url(url: str) -> str:
    """O que identifica a notícia: sem esquema, sem `www.` e sem barra final."""
    p = urlsplit(url_limpa(url))
    host = p.netloc.removeprefix("www.")
    caminho = p.path.rstrip("/")
    return f"{host}{caminho}" + (f"?{p.query}" if p.query else "")


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


def _texto(html_bruto: str) -> str:
    texto = html.unescape(re.sub(r"<[^>]+>", " ", html_bruto))
    texto = RODAPE_WORDPRESS.sub("", texto)
    texto = re.sub(r"\s+", " ", texto)
    return re.sub(r" ([,.;:!?])", r"\1", texto).strip()  # "<b>x</b>, y" não vira "x , y"
