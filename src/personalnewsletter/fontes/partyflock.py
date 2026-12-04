"""Fonte Partyflock: eventos de festivais e festas holandeses sem perfil no Resident Advisor
(passo 2.8b). Sem API nem RSS: lê a página da organização, que traz os próximos eventos em
microdados do schema.org (`<tbody itemprop="event">` com `startDate`, `endDate`, `url`, local,
cidade e país). 1 consulta por segundo.

- O Partyflock não dá a data de anúncio. Como no RA, o que conta é a primeira vez que a coleta
  vê o evento (ver `acervo.py`); `quando` fica no início da janela da coleta, então a primeira
  coleta da Fonte não traz o que já estava marcado.
- O link é a página da festa (`/party/<id>`) ou, quando ela ainda não existe, a da série
  (`/event/<nome>`): a chave usa o id da festa, ou a série + o dia.
- Eventos cancelados ficam de fora. País em ISO ("GB" vira "UK", como no RA).
- Página sem o link da organização (desafio do Cloudflare) é erro, não "nenhum evento": em 13/11
  a primeira coleta no Pi voltou vazia sem erro.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from datetime import date, datetime

import httpx

from ..config import FontePartyflock, Seguido
from ..janela import Janela
from ..novidade import Novidade, Show
from . import ErroDeFonte, Ritmo, buscar

SITE = "https://partyflock.nl"
RITMO = Ritmo(1.0)

_EVENTO = re.compile(r'<tbody[^>]*itemprop="event".*?</tbody>', re.S)
_FESTA = re.compile(r"/party/(\d+)")
_SERIE = re.compile(r"/event/([a-z0-9-]+)")


def baixar(http: httpx.Client, url: str) -> str:
    return buscar(http, url).text


def coletar(
    fonte: FontePartyflock,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    baixar: Callable[[httpx.Client, str], str] = baixar,
    ritmo: Ritmo | None = None,
) -> list[Novidade]:
    if seguido is None:
        raise ValueError(f"{fonte.chave}: Fonte Partyflock precisa de um Seguido")
    (ritmo or RITMO).esperar()
    pagina = baixar(http, f"{SITE}/organization/{fonte.organizacao_id}")
    # A página de desafio do Cloudflare ("Just a moment...") vem com HTTP 200 e sem eventos:
    # sem o link da própria organização, é erro da Fonte, não "nenhum evento".
    if f"/organization/{fonte.organizacao_id}" not in pagina:
        raise ErroDeFonte(
            f"{fonte.chave}: página inesperada do Partyflock (desafio do Cloudflare?)"
        )
    hoje = janela.fim.date()
    novidades = []
    for bloco in _EVENTO.findall(pagina):
        show = _show(bloco)
        if show is None or show.fim < hoje or "EventCancelled" in bloco:
            continue
        if not seguido.acompanha_pais(show.pais):
            continue
        novidades.append(
            Novidade(
                chave=f"show:partyflock:{show.evento_id}",
                tipo="show",
                assunto=seguido.assunto_da(fonte),
                fonte=fonte.chave,
                quando=janela.inicio,
                titulo=f"{show.titulo} — {show.local}, {show.cidade}",
                url=_meta(bloco, "url"),
                seguido=seguido.id,
                show=show,
            )
        )
    return novidades


def _show(bloco: str) -> Show | None:
    inicio, fim = _dia(_meta(bloco, "startDate")), _dia(_meta(bloco, "endDate"))
    url = _meta(bloco, "url") or ""
    if inicio is None:
        return None
    festa = _FESTA.search(url) or _FESTA.search(bloco)
    serie = _SERIE.search(url)
    if festa:
        evento_id = festa.group(1)
    elif serie:
        evento_id = f"{serie.group(1)}:{inicio.isoformat()}"
    else:
        return None
    nome = re.search(r'<span itemprop="name">([^<]*)', bloco)
    local = _depois(bloco, 'itemprop="location"', "name")
    pais_nome = _depois(bloco, 'itemprop="addressCountry"', "name")
    pais = (_meta(bloco, "alternateName") or "").upper()
    return Show(
        evento_id=evento_id,
        titulo=html.unescape(nome.group(1)).strip() if nome else "",
        data=inicio,
        fim=max(inicio, fim or inicio),
        local=local or "TBA",
        cidade=_meta(bloco, "addressLocality") or "",
        pais="UK" if pais == "GB" else pais,
        pais_nome=pais_nome or "",
    )


def _meta(bloco: str, prop: str) -> str | None:
    m = re.search(rf'itemprop="{prop}" content="([^"]*)"', bloco)
    return html.unescape(m.group(1)) if m else None


def _depois(bloco: str, marcador: str, prop: str) -> str | None:
    """`prop` do primeiro item depois de `marcador` (o `name` do local, não o do evento)."""
    i = bloco.find(marcador)
    return _meta(bloco[i:], prop) if i >= 0 else None


def _dia(texto: str | None) -> date | None:
    """A data local do evento (o horário vem com o fuso da NL)."""
    try:
        return datetime.fromisoformat(texto).date() if texto else None
    except ValueError:
        return None
