"""Rodada da liga no fim de semana (passo 2.11): só na Edição de Sábado, os jogos de sábado a
segunda com dia e horário de Amsterdam. Hoje: Premier League (`eng.1`).

- Scoreboard da ESPN por dia: `.../soccer/{liga}/scoreboard?dates=AAAAMMDD`. Em 13/11 o
  intervalo `AAAAMMDD-AAAAMMDD` parou de funcionar (0 jogos); um dia por vez funciona.
- O dia da consulta é o da ESPN (EUA); a seleção usa o dia em Amsterdam.
- Jogo adiado ou cancelado continua na lista, marcado; jogo já encerrado (nada, às 08:00 de
  sábado) fica de fora.
- Na data FIFA não há rodada: a lista vem vazia e a seção não aparece.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import httpx

from ..config import FonteEspnRodada, Seguido
from ..janela import FUSO, Janela, tipo_da_edicao
from ..novidade import Novidade
from . import ErroDeFonte, buscar_json
from .espn import BASE, _jogo

DIAS = 3  # sábado, domingo, segunda


def coletar(
    fonte: FonteEspnRodada,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
) -> list[Novidade]:
    if tipo_da_edicao(janela.fim) != "sabado":
        return []
    sabado = janela.fim.astimezone(FUSO).date()
    dias = [sabado + timedelta(days=i) for i in range(DIAS)]
    url = f"{BASE}/soccer/{fonte.liga}/scoreboard"
    eventos: dict[str, dict] = {}
    nome_da_liga = None
    for dia in dias:
        resposta = buscar(http, url, {"dates": dia.strftime("%Y%m%d")})
        if not isinstance(resposta, dict) or not isinstance(resposta.get("events"), list):
            raise ErroDeFonte(f"{url}: resposta sem `events`")
        for evento in resposta["events"]:
            eventos[str(evento.get("id"))] = evento
        for liga in resposta.get("leagues") or []:
            nome_da_liga = nome_da_liga or liga.get("name")

    saida = []
    for evento in eventos.values():
        jogo, link = _jogo(evento, fonte)
        if nome_da_liga and not evento.get("league"):  # no scoreboard a liga vem no topo
            jogo = replace(jogo, competicao=nome_da_liga)
        dia = jogo.inicio.astimezone(FUSO).date()
        if dia not in dias or jogo.encerrado:
            continue
        saida.append(
            Novidade(
                chave=f"jogo_rodada:{dia.isoformat()}:{jogo.mandante_id}-{jogo.visitante_id}",
                tipo="jogo_rodada",
                assunto=fonte.assunto or (seguido.assunto_da(fonte) if seguido else "esportes"),
                fonte=fonte.chave,
                quando=jogo.inicio,
                titulo=f"{jogo.mandante} × {jogo.visitante}",
                url=link,
                seguido=seguido.id if seguido else None,
                jogo=jogo,
            )
        )
    return sorted(saida, key=lambda n: n.quando)
