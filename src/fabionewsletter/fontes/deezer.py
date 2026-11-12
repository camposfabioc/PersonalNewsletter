"""Fonte Deezer: lançamentos dos artistas Seguidos (passo 2.7). API pública, sem chave.

- `artist/{id}/albums` traz `release_date` e `record_type`, mas **não em ordem de data**: busca a
  lista inteira (páginas de 100) e filtra pela janela.
- A data é um dia (sem hora): conta como meia-noite de Amsterdam (lançamentos saem à 0h de sexta).
  Data no futuro é pré-lançamento e fica para quando sair.
- O mesmo lançamento aparece em cada artista que participa ("Looking For You" saiu em Jimi Jules,
  Trikk, Dixon e Tri/xon): a chave é título + data, sem o artista, e os créditos (`album/{id}`)
  dão todos os artistas e o selo.
- Erros da Deezer vêm com HTTP 200 e `{"error": …}` (ex.: cota): viram erro da Fonte.

Selos (Innervisions, Diynamic) ficam para depois: a busca por `label:` da Deezer não traz data e
vem por relevância.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any

import httpx

from ..config import FonteDeezer, Seguido
from ..janela import FUSO, Janela
from ..novidade import Lancamento, Novidade
from . import ErroDeFonte, buscar_json

BASE = "https://api.deezer.com"
MAX_PAGINAS = 5


def coletar(
    fonte: FonteDeezer,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte Deezer precisa de um Seguido")
    novidades = []
    for album in _albuns(http, fonte.artista_id, buscar):
        dia = _dia(album.get("release_date"))
        if dia is None:
            continue
        quando = datetime.combine(dia, time(0), tzinfo=FUSO)
        if not janela.contem(quando):
            continue
        detalhes = _consultar(http, f"{BASE}/album/{album['id']}", None, buscar)
        artistas = tuple(
            dict.fromkeys(
                c["name"] for c in detalhes.get("contributors", []) if c.get("role") != "Featured"
            )
        ) or (seguido.nome,)
        lancamento = Lancamento(
            album_id=str(album["id"]),
            titulo=album["title"],
            tipo=album.get("record_type", "album"),
            artistas=artistas,
            selo=detalhes.get("label") or None,
            data=dia,
        )
        novidades.append(
            Novidade(
                chave=f"lancamento:{_normal(album['title'])}:{dia.isoformat()}",
                tipo="lancamento",
                assunto=seguido.assunto_da(fonte),
                fonte=fonte.chave,
                quando=quando,
                titulo=f"{', '.join(artistas)} — {album['title']}",
                url=album.get("link") or f"https://www.deezer.com/album/{album['id']}",
                seguido=seguido.id,
                lancamento=lancamento,
            )
        )
    return novidades


def _albuns(http: httpx.Client, artista_id: int, buscar) -> list[dict]:
    url, params = f"{BASE}/artist/{artista_id}/albums", {"limit": 100}
    albuns: list[dict] = []
    for _ in range(MAX_PAGINAS):
        pagina = _consultar(http, url, params, buscar)
        albuns += pagina.get("data", [])
        url, params = pagina.get("next"), None
        if not url:
            break
    return albuns


def _consultar(http: httpx.Client, url: str, params: dict | None, buscar) -> dict:
    dados = buscar(http, url, params)
    if not isinstance(dados, dict):
        raise ErroDeFonte(f"{url}: resposta inesperada da Deezer")
    if "error" in dados:
        erro = dados["error"]
        raise ErroDeFonte(f"{url}: Deezer: {erro.get('message', erro)} ({erro.get('code', '?')})")
    return dados


def _dia(texto: str | None) -> date | None:
    try:
        return date.fromisoformat(texto) if texto else None
    except ValueError:  # "0000-00-00" em lançamentos sem data
        return None


def _normal(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")
