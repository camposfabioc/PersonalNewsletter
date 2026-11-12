"""Fonte MusicBrainz: lançamentos dos selos Seguidos (passo 2.7b). API pública, sem chave.

- `ws/2/release?label=<mbid>` lista **todos** os lançamentos do selo, fora de ordem de data
  (páginas de 100); a busca por intervalo de datas não devolve nada. Filtra pela janela.
- Regra do MusicBrainz: no máximo 1 requisição/s e User-Agent identificável. O ritmo vale para
  o módulo inteiro (entre páginas e entre selos); o "servidor ocupado" vem como 503 e
  `buscar_json` tenta de novo.
- Cada edição (digital, vinil, promo) é um `release`; o release-group junta todas. A data é a
  `first-release-date` do grupo: o vinil que sai meses depois não volta como novidade. Data só
  com ano ou ano-mês fica de fora.
- Chave igual à da Deezer (título + data): o lançamento de um artista Seguido num selo Seguido
  chega uma vez, com o link da Deezer (os artistas vêm antes dos selos no YAML).

Cobertura: Innervisions e Diynamic estão em dia; a Slacker 85 tem poucos lançamentos
cadastrados (8 em 12/11, contra 64 na Deezer).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime
from datetime import time as hora
from typing import Any

import httpx

from ..config import FonteMusicBrainz, Seguido
from ..janela import FUSO, Janela
from ..novidade import Lancamento, Novidade, chave_de_lancamento
from . import ErroDeFonte, buscar_json

BASE = "https://musicbrainz.org/ws/2"
POR_PAGINA = 100
MAX_PAGINAS = 10
STATUS_IGNORADOS = frozenset({"Bootleg", "Pseudo-Release"})


class Ritmo:
    """Garante um intervalo mínimo entre requisições."""

    def __init__(
        self,
        intervalo: float = 1.0,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self.intervalo, self.relogio, self.dormir = intervalo, relogio, dormir
        self._ultima: float | None = None

    def esperar(self) -> None:
        if self._ultima is not None:
            falta = self._ultima + self.intervalo - self.relogio()
            if falta > 0:
                self.dormir(falta)
        self._ultima = self.relogio()


RITMO = Ritmo()


def coletar(
    fonte: FonteMusicBrainz,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
    ritmo: Ritmo = RITMO,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte MusicBrainz precisa de um Seguido (o selo)")
    novidades: dict[str, Novidade] = {}  # por release-group: as edições viram uma
    for release in _lancamentos(http, fonte.selo_mbid, buscar, ritmo):
        grupo = release.get("release-group") or {}
        if release.get("status") in STATUS_IGNORADOS or grupo.get("id") in novidades:
            continue
        dia = _dia(grupo.get("first-release-date") or release.get("date"))
        if dia is None:
            continue
        quando = datetime.combine(dia, hora(0), tzinfo=FUSO)
        if not janela.contem(quando):
            continue
        titulo = grupo.get("title") or release["title"]
        creditos = release.get("artist-credit", [])
        artistas = tuple(dict.fromkeys(c["name"] for c in creditos)) or (seguido.nome,)
        assinatura = "".join(c["name"] + c.get("joinphrase", "") for c in creditos)
        novidades[grupo.get("id") or release["id"]] = Novidade(
            chave=chave_de_lancamento(titulo, dia),
            tipo="lancamento",
            assunto=seguido.assunto_da(fonte),
            fonte=fonte.chave,
            quando=quando,
            titulo=f"{assinatura or seguido.nome} — {titulo}",
            url=f"https://musicbrainz.org/release/{release['id']}",
            seguido=seguido.id,
            lancamento=Lancamento(
                album_id=release["id"],
                titulo=titulo,
                tipo=_tipo(grupo),
                artistas=artistas,
                selo=seguido.nome,
                data=dia,
            ),
        )
    return list(novidades.values())


def _lancamentos(http: httpx.Client, mbid: str, buscar, ritmo: Ritmo) -> list[dict]:
    url = f"{BASE}/release"
    lancamentos: list[dict] = []
    for pagina in range(MAX_PAGINAS):
        params = {
            "label": mbid,
            "inc": "artist-credits+release-groups",
            "limit": POR_PAGINA,
            "offset": pagina * POR_PAGINA,
            "fmt": "json",
        }
        ritmo.esperar()
        dados = buscar(http, url, params)
        if not isinstance(dados, dict) or "releases" not in dados:
            erro = dados.get("error") if isinstance(dados, dict) else None
            raise ErroDeFonte(f"{url}?label={mbid}: MusicBrainz: {erro or 'resposta inesperada'}")
        lancamentos += dados["releases"]
        if not dados["releases"] or len(lancamentos) >= dados.get("release-count", 0):
            break
    return lancamentos


def _tipo(grupo: dict) -> str:
    """Nos nomes da Deezer (é o que a formatação conhece)."""
    if "Compilation" in (grupo.get("secondary-types") or []):
        return "compile"
    return (grupo.get("primary-type") or "other").lower()


def _dia(texto: str | None) -> date | None:
    try:
        return date.fromisoformat(texto) if texto and len(texto) == 10 else None
    except ValueError:
        return None
