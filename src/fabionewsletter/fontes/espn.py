"""Fonte ESPN (API JSON não oficial): resultados desde a última Edição e jogos das próximas 24 h.

Por time, `.../{esporte}/{liga}/teams/{time}/schedule`. No futebol essa URL só traz jogos
encerrados; os futuros vêm com `?fixture=true`. Na NBA uma chamada traz os dois.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

import httpx

from ..config import FonteEspn, Seguido
from ..janela import FUSO, Janela, dias_antes
from ..novidade import Jogo, Novidade
from . import ErroDeFonte, buscar_json

log = logging.getLogger(__name__)

BASE = "https://site.api.espn.com/apis/site/v2/sports"
# Um jogo que começou pouco antes do fim da janela anterior podia não ter acabado ainda;
# olhar um pouco para trás e deixar o "já entregue" (passo 1.7) cortar o que se repetir.
MARGEM_RESULTADO = timedelta(hours=4)


def urls(fonte: FonteEspn) -> list[tuple[str, dict[str, str] | None]]:
    url = f"{BASE}/{fonte.esporte}/{fonte.liga}/teams/{fonte.time}/schedule"
    if fonte.esporte == "soccer":
        return [(url, None), (url, {"fixture": "true"})]
    return [(url, None)]


def coletar(
    fonte: FonteEspn,
    seguido: Seguido,
    janela: Janela,
    http: httpx.Client,
    *,
    buscar: Callable[..., Any] = buscar_json,
) -> list[Novidade]:
    eventos: dict[str, dict[str, Any]] = {}
    for url, params in urls(fonte):
        resposta = buscar(http, url, params)
        if not isinstance(resposta, dict) or not isinstance(resposta.get("events"), list):
            raise ErroDeFonte(f"{url}: resposta sem `events`")
        for evento in resposta["events"]:
            eventos[str(evento.get("id"))] = evento
    return novidades(eventos.values(), fonte, seguido, janela)


def novidades(
    eventos: Iterable[dict[str, Any]], fonte: FonteEspn, seguido: Seguido, janela: Janela
) -> list[Novidade]:
    assunto = seguido.assunto_da(fonte)
    desde = janela.inicio - MARGEM_RESULTADO
    ate_amanha = dias_antes(janela.fim, -1)  # mesmo horário amanhã, em Amsterdam
    saida = []
    for evento in eventos:
        try:
            jogo, url = _jogo(evento, fonte)
        except (KeyError, TypeError, ValueError, IndexError) as e:
            log.warning("ESPN: evento %s ignorado (%s)", evento.get("id"), e)
            continue
        if jogo.encerrado and desde < jogo.inicio <= janela.fim:
            tipo = "jogo"
            titulo = jogo.placar
        elif not jogo.encerrado and _agendado(evento) and janela.fim < jogo.inicio <= ate_amanha:
            tipo = "jogo_hoje"
            titulo = f"{jogo.mandante} × {jogo.visitante}"
        else:
            continue
        saida.append(
            Novidade(
                chave=_chave(tipo, jogo),
                tipo=tipo,
                assunto=assunto,
                fonte=fonte.chave,
                quando=jogo.inicio,
                titulo=f"{titulo} — {jogo.competicao}",
                url=url,
                seguido=seguido.id,
                jogo=jogo,
            )
        )
    return sorted(saida, key=lambda n: n.quando)


def _chave(tipo: str, jogo: Jogo) -> str:
    """Spec 7.4: jogo = data + times. A data é a de Amsterdam; o tipo separa a agenda de hoje
    do resultado de amanhã (são duas Novidades)."""
    data = jogo.inicio.astimezone(FUSO).date().isoformat()
    return f"{tipo}:{data}:{jogo.mandante_id}-{jogo.visitante_id}"


def _agendado(evento: dict[str, Any]) -> bool:
    # Adiado/cancelado têm state "post" sem `completed`; ao vivo é "in".
    return evento["competitions"][0]["status"]["type"].get("state") == "pre"


def _jogo(evento: dict[str, Any], fonte: FonteEspn) -> tuple[Jogo, str | None]:
    comp = evento["competitions"][0]
    status = comp["status"]["type"]
    lados = {c["homeAway"]: c for c in comp["competitors"]}
    casa, fora = lados["home"], lados["away"]
    encerrado = bool(status.get("completed"))

    liga = evento.get("league") or {}
    notas = [n["headline"] for n in comp.get("notes") or [] if n.get("headline")]
    links = [link["href"] for link in evento.get("links") or [] if "href" in link]

    jogo = Jogo(
        evento_id=str(evento["id"]),
        liga=liga.get("slug") or fonte.liga,
        competicao=liga.get("name") or fonte.liga.upper(),
        inicio=_instante(evento["date"]),
        horario_definido=bool(evento.get("timeValid", True)),
        mandante=casa["team"]["displayName"],
        visitante=fora["team"]["displayName"],
        mandante_id=str(casa["team"]["id"]),
        visitante_id=str(fora["team"]["id"]),
        encerrado=encerrado,
        placar_mandante=_placar(casa) if encerrado else None,
        placar_visitante=_placar(fora) if encerrado else None,
        penaltis=_penaltis(casa, fora) if encerrado else None,
        status=status.get("description", ""),
        nota=notas[0] if notas else None,
        local=(comp.get("venue") or {}).get("fullName"),
    )
    return jogo, (links[0] if links else None)


def _instante(texto: str) -> datetime:
    # A ESPN manda "2026-11-12T01:00Z" (sem segundos); fromisoformat aceita no 3.11+.
    quando = datetime.fromisoformat(texto)
    if quando.tzinfo is None:
        raise ValueError(f"data sem fuso: {texto}")
    return quando


def _placar(lado: dict[str, Any]) -> int:
    placar = lado["score"]
    valor = placar["value"] if isinstance(placar, dict) else placar
    return int(float(valor))


def _penaltis(casa: dict[str, Any], fora: dict[str, Any]) -> tuple[int, int] | None:
    def disputa(lado: dict[str, Any]) -> float | None:
        placar = lado.get("score")
        if isinstance(placar, dict) and placar.get("shootoutScore") is not None:
            return placar["shootoutScore"]
        return lado.get("shootoutScore")

    p_casa, p_fora = disputa(casa), disputa(fora)
    if p_casa is None or p_fora is None:
        return None
    return int(p_casa), int(p_fora)
