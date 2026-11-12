"""Fonte ESPN (API JSON não oficial): resultados desde a última Edição, com recap e gols ou
cestinhas, e jogos das próximas 24 h.

Por time, `.../{esporte}/{liga}/teams/{time}/schedule`. No futebol essa URL só traz jogos
encerrados; os futuros vêm com `?fixture=true`. Na NBA uma chamada traz os dois.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import httpx

from ..config import FonteEspn, Seguido
from ..janela import FUSO, Janela, dias_antes
from ..novidade import Jogo, Novidade
from . import ErroDeFonte, buscar_json, relato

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
    saida = [
        _com_resumo(n, fonte, http, buscar) if n.tipo == "jogo" else n
        for n in novidades(eventos.values(), fonte, seguido, janela)
    ]
    if fonte.relato_rss and any(n.tipo == "jogo" for n in saida):
        saida = _com_relatos(saida, fonte, http)
    return saida


def _com_relatos(saida: list[Novidade], fonte: FonteEspn, http: httpx.Client) -> list[Novidade]:
    candidatas: list[relato.Entrada] = []
    for url in fonte.relato_rss:
        try:
            candidatas += relato.buscar_entradas(http, url)
        except ErroDeFonte as e:
            log.warning("relato: %s", e)
    resultado = []
    for n in saida:
        achado = relato.encontrar_relato(candidatas, n.jogo) if n.tipo == "jogo" else None
        if achado:
            n = replace(n, url=achado.url, jogo=replace(n.jogo, frase=achado.titulo))
        resultado.append(n)
    return resultado


# --- frase e destaques do jogo (passo 1.6) ------------------------------------------------


def url_resumo(fonte: FonteEspn, jogo: Jogo) -> str:
    return f"{BASE}/{fonte.esporte}/{jogo.liga}/summary"


def _com_resumo(
    novidade: Novidade, fonte: FonteEspn, http: httpx.Client, buscar: Callable[..., Any]
) -> Novidade:
    """Sem resumo (erro ou formato estranho) a Novidade segue só com o placar."""
    jogo = novidade.jogo
    try:
        resumo = buscar(http, url_resumo(fonte, jogo), {"event": jogo.evento_id})
        texto = frase(resumo)
        extra = destaques(resumo, jogo)
    except (ErroDeFonte, KeyError, TypeError, ValueError, AttributeError) as e:
        log.warning("ESPN: sem resumo para o evento %s (%s)", jogo.evento_id, e)
        return novidade
    return replace(novidade, jogo=replace(jogo, frase=texto, destaques=extra))


def frase(resumo: dict[str, Any]) -> str | None:
    """Headline do recap da ESPN (em inglês), se houver."""
    artigo = resumo.get("article") or {}
    for campo in ("headline", "description"):
        texto = (artigo.get(campo) or "").strip().lstrip("—–- ").strip()
        if texto:
            return texto
    return None


def destaques(resumo: dict[str, Any], jogo: Jogo) -> str | None:
    """Futebol: os gols por time. NBA: o cestinha de cada time. Mandante primeiro."""
    ordem = (jogo.mandante, jogo.visitante)
    if resumo.get("leaders") and not resumo.get("keyEvents"):
        curtos = {jogo.mandante: jogo.mandante_curto, jogo.visitante: jogo.visitante_curto}
        return _cestinhas(resumo["leaders"], ordem, curtos)
    return _gols(resumo.get("keyEvents") or [], ordem)


def _cestinhas(
    leaders: list[dict[str, Any]], ordem: tuple[str, ...], curtos: dict[str, str | None]
) -> str | None:
    por_time: dict[str, str] = {}
    for time in leaders:
        nome = (time.get("team") or {}).get("displayName")
        pontos = next((c for c in time.get("leaders") or [] if c.get("name") == "points"), None)
        if not nome or not pontos or not pontos.get("leaders"):
            continue
        lider = pontos["leaders"][0]
        jogador = (lider.get("athlete") or {}).get("displayName")
        if jogador:
            por_time[nome] = f"{jogador} {lider.get('displayValue')} ({curtos.get(nome) or nome})"
    if not por_time:
        return None
    return "Cestinhas: " + " · ".join(por_time[t] for t in _na_ordem(por_time, ordem))


def _na_ordem(times: Iterable[str], ordem: tuple[str, ...]) -> list[str]:
    return sorted(times, key=lambda t: ordem.index(t) if t in ordem else len(ordem))


def _gols(eventos: list[dict[str, Any]], ordem: tuple[str, ...]) -> str | None:
    por_time: dict[str, dict[str, list[str]]] = {}  # time → autor → minutos, na ordem
    for evento in eventos:
        tipo = (evento.get("type") or {}).get("type") or ""
        if tipo == "start-shootout":
            break  # cobranças da disputa de pênaltis não são gols do jogo
        if not evento.get("scoringPlay"):
            continue
        participantes = evento.get("participants") or []
        autor = ((participantes[0] if participantes else {}).get("athlete") or {}).get(
            "displayName"
        )
        time = (evento.get("team") or {}).get("displayName")
        if not autor or not time:
            continue
        minuto = (evento.get("clock") or {}).get("displayValue", "").strip()
        if "own" in tipo:
            minuto += " (contra)"
        elif tipo.startswith("penalty"):
            minuto += " (pên.)"
        por_time.setdefault(time, {}).setdefault(autor, []).append(minuto)
    if not por_time:
        return None
    return " · ".join(
        f"{time}: " + "; ".join(f"{autor} {', '.join(m)}" for autor, m in por_time[time].items())
        for time in _na_ordem(por_time, ordem)
    )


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
        mandante_curto=casa["team"].get("shortDisplayName"),
        visitante_curto=fora["team"].get("shortDisplayName"),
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
