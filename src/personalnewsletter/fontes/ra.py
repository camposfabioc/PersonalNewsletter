"""Fonte Resident Advisor: eventos de artistas, promotores (festivais, festas, selos) e clubs
Seguidos (passo 2.8). GraphQL não oficial em `ra.co/graphql`, sem chave.

- `artist|promoter|venue(id) { events(type: LATEST) }` traz os eventos futuros (e o de hoje),
  com line-up, venue, área e país. Uma consulta por Fonte, 1 por segundo no módulo inteiro.
- Shows de artistas, promotores e selos valem nos países do Seguido (`paises`, padrão NL; "*" =
  qualquer lugar). O código de país é o do RA: quase sempre ISO, mas o Reino Unido é "UK".
- `quando` é o `datePosted` (anúncio no RA). O que conta para a janela é a primeira vez que a
  coleta viu o evento naquela Fonte (ver `acervo.py`): um Seguido que entra depois no line-up de
  um festival aparece como novidade.
- Chave = id do evento: o mesmo evento visto pelo artista e pelo club chega uma vez.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx

from ..config import FonteRaArtista, FonteRaClub, FonteRaPromotor, Seguido
from ..janela import Janela
from ..novidade import Novidade, Show
from . import ErroDeFonte, Ritmo, buscar_json

URL = "https://ra.co/graphql"
SITE = "https://ra.co"
# Como o site faz. Em 13/11 o RA também respondia sem ele, com o nosso User-Agent.
CABECALHOS = {"Referer": "https://ra.co/"}
LIMITE = 100
RITMO = Ritmo(1.0)

EVENTO = """
  id title date startTime endTime datePosted dateCreated isFestival contentUrl
  venue { id name area { name country { name urlCode } } }
  area { name country { name urlCode } }
  artists { id name }
"""
CONSULTAS = {
    "ra_artista": ("artist", "artista_id"),
    "ra_promotor": ("promoter", "promotor_id"),
    "ra_club": ("venue", "club_id"),
}

Fonte = FonteRaArtista | FonteRaPromotor | FonteRaClub


def coletar(
    fonte: Fonte,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
    ritmo: Ritmo | None = None,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte do Resident Advisor precisa de um Seguido")
    hoje = janela.fim.date()
    novidades = []
    for evento in eventos(fonte, http, buscar=buscar, ritmo=ritmo or RITMO):
        show = _show(evento)
        if show is None or show.fim < hoje:
            continue
        if fonte.tipo != "ra_club" and not seguido.acompanha_pais(show.pais):
            continue
        quando = _instante(evento.get("datePosted") or evento.get("dateCreated")) or janela.fim
        novidades.append(
            Novidade(
                chave=f"show:ra:{show.evento_id}",
                tipo="show",
                assunto=seguido.assunto_da(fonte),
                fonte=fonte.chave,
                quando=quando,
                titulo=_resumo(show, seguido, fonte),
                url=SITE + evento["contentUrl"] if evento.get("contentUrl") else None,
                seguido=seguido.id,
                show=show,
            )
        )
    return novidades


def eventos(fonte: Fonte, http: httpx.Client, *, buscar=buscar_json, ritmo: Ritmo = RITMO):
    entidade, campo = CONSULTAS[fonte.tipo]
    consulta = (
        f"query($id: ID!) {{ {entidade}(id: $id) {{ name "
        f"events(type: LATEST, limit: {LIMITE}) {{ {EVENTO} }} }} }}"
    )
    ritmo.esperar()
    dados = buscar(
        http,
        URL,
        corpo={"query": consulta, "variables": {"id": getattr(fonte, campo)}},
        cabecalhos=CABECALHOS,
    )
    if not isinstance(dados, dict):
        raise ErroDeFonte(f"{fonte.chave}: resposta inesperada do RA")
    if dados.get("errors"):
        mensagens = "; ".join(e.get("message", "?") for e in dados["errors"])
        raise ErroDeFonte(f"{fonte.chave}: RA: {mensagens}")
    objeto = (dados.get("data") or {}).get(entidade)
    if objeto is None:
        raise ErroDeFonte(f"{fonte.chave}: {entidade} não existe no RA")
    return objeto.get("events") or []


def _show(evento: dict) -> Show | None:
    inicio = _dia(evento.get("startTime") or evento.get("date"))
    if inicio is None:
        return None
    venue = evento.get("venue") or {}
    area = venue.get("area") or evento.get("area") or {}
    pais = area.get("country") or {}
    return Show(
        evento_id=str(evento["id"]),
        titulo=(evento.get("title") or "").strip(),
        data=inicio,
        fim=max(inicio, _dia(evento.get("endTime")) or inicio),
        local=(venue.get("name") or "TBA").strip(),
        cidade=area.get("name") or "",
        pais=pais.get("urlCode") or "",
        pais_nome=pais.get("name") or "",
        artistas=tuple((str(a["id"]), a["name"]) for a in evento.get("artists") or []),
        festival=bool(evento.get("isFestival")),
    )


def _resumo(show: Show, seguido: Seguido, fonte: Fonte) -> str:
    """Texto puro para o registro; a formatação monta a linha a partir do `Show`."""
    if fonte.tipo == "ra_artista":
        return f"{seguido.nome} — {show.titulo} — {show.local}, {show.cidade}"
    return f"{show.titulo} — {show.local}, {show.cidade}"


def _dia(texto: str | None) -> date | None:
    try:
        return datetime.fromisoformat(texto).date() if texto else None
    except ValueError:
        return None


def _instante(texto: str | None) -> datetime | None:
    try:
        valor = datetime.fromisoformat(texto.replace("Z", "+00:00")) if texto else None
    except ValueError:
        return None
    return valor if valor is None or valor.tzinfo else None
