"""Fonte Deezer: lançamentos dos artistas (passo 2.7) e dos selos (2.7c) Seguidos. API pública,
sem chave.

Artistas (`deezer`):
- `artist/{id}/albums` traz `release_date` e `record_type`, mas **não em ordem de data**: busca a
  lista inteira (páginas de 100) e filtra pela janela.
- O mesmo lançamento aparece em cada artista que participa ("Looking For You" saiu em Jimi Jules,
  Trikk, Dixon e Tri/xon): a chave é título + data, sem o artista, e os créditos (`album/{id}`)
  dão todos os artistas e o selo.

Selos (`deezer_selo`):
- `search/album?q=label:"<selo>"` traz o catálogo do selo, mas por relevância, sem data e com no
  máximo 300 resultados (a Diynamic bate no teto). O id do álbum cresce com a entrada no catálogo:
  os `RECENTES_DO_SELO` maiores ids cobrem as últimas semanas (em 12/11, o lançamento mais novo de
  cada selo estava entre os 8 primeiros). Só esses têm os detalhes consultados.
- A busca é aproximada: fica só o álbum cujo selo nos detalhes começa pelo nome procurado
  ("Diynamic" aceita "Diynamic Music").
- O MusicBrainz (`musicbrainz.py`) complementa: cobre o teto de 300 e lançamentos fora da Deezer
  (só vinil).

Os dois:
- A data é um dia (sem hora): conta como meia-noite de Amsterdam (lançamentos saem à 0h de sexta).
  Data no futuro é pré-lançamento e fica para quando sair.
- Erros da Deezer vêm com HTTP 200 e `{"error": …}` (ex.: cota): viram erro da Fonte. A cota é de
  50 requisições a cada 5 s: o módulo espera 0,1 s entre requisições.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any

import httpx

from ..config import FonteDeezer, FonteDeezerSelo, Seguido
from ..janela import FUSO, Janela
from ..novidade import Lancamento, Novidade, chave_de_lancamento, normalizar
from . import ErroDeFonte, Ritmo, buscar_json

BASE = "https://api.deezer.com"
MAX_PAGINAS = 5
RECENTES_DO_SELO = 20
RITMO = Ritmo(0.1)


def coletar(
    fonte: FonteDeezer,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
    ritmo: Ritmo | None = None,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte Deezer precisa de um Seguido")
    consultar = _consultor(http, buscar, ritmo or RITMO)
    novidades = []
    url = f"{BASE}/artist/{fonte.artista_id}/albums"
    for album in _paginas(consultar, url, {"limit": 100}):
        dia = _dia(album.get("release_date"))
        if dia is None or not janela.contem(_meia_noite(dia)):
            continue
        detalhes = consultar(f"{BASE}/album/{album['id']}", None)
        novidades.append(_novidade({**detalhes, **album}, dia, fonte, seguido))
    return novidades


def coletar_selo(
    fonte: FonteDeezerSelo,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
    ritmo: Ritmo | None = None,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte Deezer de selo precisa de um Seguido (o selo)")
    consultar = _consultor(http, buscar, ritmo or RITMO)
    catalogo = _paginas(
        consultar, f"{BASE}/search/album", {"q": f'label:"{fonte.selo}"', "limit": 100}
    )
    recentes = sorted({a["id"]: a for a in catalogo}.values(), key=lambda a: -a["id"])
    procurado = normalizar(fonte.selo)
    novidades = []
    for album in recentes[:RECENTES_DO_SELO]:
        detalhes = consultar(f"{BASE}/album/{album['id']}", None)
        if not normalizar(detalhes.get("label") or "").startswith(procurado):
            continue
        dia = _dia(detalhes.get("release_date"))
        if dia is None or not janela.contem(_meia_noite(dia)):
            continue
        novidades.append(_novidade({**album, **detalhes}, dia, fonte, seguido))
    return novidades


def _novidade(
    album: dict, dia: date, fonte: FonteDeezer | FonteDeezerSelo, seguido: Seguido
) -> Novidade:
    """`album`: item da lista com os detalhes de `album/{id}` (créditos e selo)."""
    artistas = tuple(
        dict.fromkeys(
            c["name"] for c in album.get("contributors", []) if c.get("role") != "Featured"
        )
    ) or (seguido.nome,)
    return Novidade(
        chave=chave_de_lancamento(album["title"], dia),
        tipo="lancamento",
        assunto=seguido.assunto_da(fonte),
        fonte=fonte.chave,
        quando=_meia_noite(dia),
        titulo=f"{', '.join(artistas)} — {album['title']}",
        url=album.get("link") or f"https://www.deezer.com/album/{album['id']}",
        seguido=seguido.id,
        lancamento=Lancamento(
            album_id=str(album["id"]),
            titulo=album["title"],
            tipo=album.get("record_type", "album"),
            artistas=artistas,
            selo=album.get("label") or None,
            data=dia,
        ),
    )


def _paginas(consultar, url: str, params: dict | None) -> list[dict]:
    itens: list[dict] = []
    for _ in range(MAX_PAGINAS):
        pagina = consultar(url, params)
        itens += pagina.get("data", [])
        url, params = pagina.get("next"), None
        if not url:
            break
    return itens


def _consultor(http: httpx.Client, buscar, ritmo: Ritmo) -> Callable[[str, dict | None], dict]:
    def consultar(url: str, params: dict | None) -> dict:
        ritmo.esperar()
        dados = buscar(http, url, params)
        if not isinstance(dados, dict):
            raise ErroDeFonte(f"{url}: resposta inesperada da Deezer")
        if "error" in dados:
            erro = dados["error"]
            raise ErroDeFonte(
                f"{url}: Deezer: {erro.get('message', erro)} ({erro.get('code', '?')})"
            )
        return dados

    return consultar


def _meia_noite(dia: date) -> datetime:
    return datetime.combine(dia, time(0), tzinfo=FUSO)


def _dia(texto: str | None) -> date | None:
    try:
        return date.fromisoformat(texto) if texto else None
    except ValueError:  # "0000-00-00" em lançamentos sem data
        return None
