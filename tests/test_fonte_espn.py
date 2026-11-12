import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from fabionewsletter.config import FonteEspn, Seguido
from fabionewsletter.fontes import ErroDeFonte, buscar_json, espn
from fabionewsletter.janela import FUSO, janela_da_edicao

FIXTURES = Path(__file__).parent / "fixtures" / "espn"

SPURS = FonteEspn(tipo="espn", esporte="basketball", liga="nba", time="sa")
CHELSEA = FonteEspn(tipo="espn", esporte="soccer", liga="all", time="363")
SAO_PAULO = FonteEspn(tipo="espn", esporte="soccer", liga="all", time="2026")
PSV = FonteEspn(tipo="espn", esporte="soccer", liga="all", time="148")


def _seguido(fonte, id_="time"):
    return Seguido(id=id_, nome=id_, assunto="esportes", fontes=[fonte])


def _ams(*args):
    return datetime(*args, tzinfo=FUSO)


def _janela(agora, ultima=None):
    return janela_da_edicao(agora, ultima)


def _fixture(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/summary"):
        liga = request.url.path.split("/")[-2]
        caminho = FIXTURES / f"summary_{liga}_{request.url.params['event']}.json"
        if not caminho.exists():
            return httpx.Response(404)
        return httpx.Response(200, content=caminho.read_bytes())
    *_, esporte, liga, _teams, time, _schedule = request.url.path.split("/")
    sufixo = "_fixture" if request.url.params.get("fixture") == "true" else ""
    caminho = FIXTURES / f"{esporte}_{liga}_{time}{sufixo}.json"
    return httpx.Response(200, content=caminho.read_bytes())


def _http(handler=_fixture):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _coletar(fonte, agora, ultima=None, http=None):
    return espn.coletar(fonte, _seguido(fonte), _janela(agora, ultima), http or _http())


# --- resultados ---------------------------------------------------------------------------


def test_spurs_resultado_da_madrugada():
    [n] = _coletar(SPURS, _ams(2026, 11, 12, 8, 0), _ams(2026, 11, 11, 8, 0))

    assert n.tipo == "jogo"
    assert n.chave == "jogo:2026-11-12:4-24"
    assert n.assunto == "esportes" and n.seguido == "time"
    assert n.fonte == "espn:basketball/nba/sa"
    assert n.quando == datetime(2026, 11, 12, 1, 0, tzinfo=UTC)
    assert n.titulo == "Chicago Bulls 119 × 124 San Antonio Spurs — NBA"
    assert n.url.startswith("https://www.espn.com/nba/game")

    j = n.jogo
    assert j.encerrado and j.liga == "nba" and j.competicao == "NBA"
    assert (j.placar_mandante, j.placar_visitante, j.penaltis) == (119, 124, None)
    assert j.local == "United Center"


def test_chelsea_nos_penaltis_na_copa_da_liga():
    [n] = _coletar(CHELSEA, _ams(2026, 10, 29, 8, 0), _ams(2026, 10, 28, 8, 0))

    j = n.jogo
    assert j.liga == "eng.league_cup" and j.competicao == "English Carabao Cup"
    assert j.placar == "Liverpool 1 × 1 Chelsea (pên. 6–5)"
    assert j.status == "Final Score - After Penalties"
    assert j.nota == "Liverpool win 6-5 on penalties"


def test_psv_resultado_na_eredivisie():
    [n] = _coletar(PSV, _ams(2026, 11, 9, 8, 0), _ams(2026, 11, 8, 8, 0))
    assert n.jogo.placar == "SC Cambuur 2 × 5 PSV Eindhoven"
    assert n.jogo.liga == "ned.1"


def test_varios_resultados_desde_a_ultima_edicao():
    # Última Edição na segunda 02/11; Spurs jogaram 03/11 02:30 e 05/11 03:30 (Amsterdam).
    novidades = _coletar(SPURS, _ams(2026, 11, 5, 8, 0), _ams(2026, 11, 2, 8, 0))
    assert [n.titulo.split(" — ")[0] for n in novidades] == [
        "San Antonio Spurs 119 × 97 Utah Jazz",
        "San Antonio Spurs 112 × 111 Dallas Mavericks",
    ]


def test_teto_de_3_dias_corta_resultados_antigos():
    # Última Edição em 28/10: a janela começa em 02/11 08:00; 29/10 e 01/11 ficam de fora.
    novidades = _coletar(SPURS, _ams(2026, 11, 5, 8, 0), _ams(2026, 10, 28, 8, 0))
    datas = [n.quando.astimezone(FUSO).strftime("%d/%m") for n in novidades]
    assert datas == ["03/11", "05/11"]


def test_jogo_fora_da_janela_nao_entra():
    # Spurs x Bulls (02:00 em Amsterdam) foi entregue na Edição de 12/11; em 13/11 não volta.
    novidades = _coletar(SPURS, _ams(2026, 11, 13, 8, 0), _ams(2026, 11, 12, 8, 0))
    assert [n.tipo for n in novidades] == ["jogo_hoje"]


# --- jogos de hoje ------------------------------------------------------------------------


def test_spurs_jogo_da_proxima_madrugada_entra_como_jogo_de_hoje():
    [n] = _coletar(SPURS, _ams(2026, 11, 13, 8, 0), _ams(2026, 11, 12, 8, 0))

    assert n.tipo == "jogo_hoje"
    assert n.chave == "jogo_hoje:2026-11-14:24-9"
    assert n.titulo == "San Antonio Spurs × Golden State Warriors — NBA"
    assert n.jogo.nota == "NBA Cup - Group Play"
    assert not n.jogo.encerrado and n.jogo.placar_mandante is None
    assert n.jogo.inicio.astimezone(FUSO).hour == 3


def test_chelsea_hoje_a_tarde():
    [n] = _coletar(CHELSEA, _ams(2026, 11, 21, 8, 0), _ams(2026, 11, 20, 8, 0))
    assert n.tipo == "jogo_hoje"
    assert n.titulo == "Chelsea × Leeds United — English Premier League"
    assert n.jogo.inicio.astimezone(FUSO).strftime("%H:%M") == "16:00"


def test_sao_paulo_jogo_noturno_no_brasil_aparece_na_edicao_da_vespera():
    # 21:30 em Brasília = 01:30 do dia seguinte em Amsterdam.
    [n] = _coletar(SAO_PAULO, _ams(2026, 11, 19, 8, 0), _ams(2026, 11, 18, 8, 0))
    assert n.tipo == "jogo_hoje"
    assert n.titulo == "São Paulo × Fluminense — Brazilian Serie A"
    assert n.jogo.inicio.astimezone(FUSO).strftime("%d %H:%M") == "20 01:30"


def test_jogo_sem_horario_definido():
    [n] = _coletar(PSV, _ams(2027, 2, 13, 8, 0), _ams(2027, 2, 12, 8, 0))
    assert n.jogo.mandante == "PSV Eindhoven" and n.jogo.visitante == "FC Twente"
    assert n.jogo.horario_definido is False


# --- robustez -----------------------------------------------------------------------------


def _com_evento_alterado(alterar):
    """Transporte que serve a fixture do Chelsea com o jogo de 21/11 modificado."""

    def handler(request):
        resposta = _fixture(request)
        dados = json.loads(resposta.content)
        for evento in dados["events"]:
            if evento["date"] == "2026-11-21T15:00Z":
                alterar(evento)
        return httpx.Response(200, json=dados)

    return _http(handler)


def test_jogo_adiado_nao_aparece():
    def adiar(evento):
        evento["competitions"][0]["status"]["type"].update(
            name="STATUS_POSTPONED", state="post", completed=False, description="Postponed"
        )

    http = _com_evento_alterado(adiar)
    assert _coletar(CHELSEA, _ams(2026, 11, 21, 8, 0), _ams(2026, 11, 20, 8, 0), http) == []


def test_evento_malformado_e_ignorado_sem_derrubar_a_fonte():
    def quebrar(evento):
        evento["competitions"][0]["competitors"] = []

    http = _com_evento_alterado(quebrar)
    assert _coletar(CHELSEA, _ams(2026, 11, 21, 8, 0), _ams(2026, 11, 20, 8, 0), http) == []


def test_mesmo_evento_nas_duas_respostas_conta_uma_vez():
    def duplicar(request):
        resposta = _fixture(request)
        if request.url.params.get("fixture") != "true":
            dados = json.loads(resposta.content)
            futuro = json.loads((FIXTURES / "soccer_all_363_fixture.json").read_bytes())
            dados["events"] += copy.deepcopy(futuro["events"][:1])
            return httpx.Response(200, json=dados)
        return resposta

    novidades = _coletar(
        CHELSEA, _ams(2026, 11, 21, 8, 0), _ams(2026, 11, 20, 8, 0), _http(duplicar)
    )
    assert len(novidades) == 1


def test_resposta_sem_events_vira_erro_de_fonte():
    http = _http(lambda r: httpx.Response(200, json={"code": 404, "message": "not found"}))
    with pytest.raises(ErroDeFonte, match="sem `events`"):
        _coletar(SPURS, _ams(2026, 11, 12, 8, 0), http=http)


# --- buscar_json --------------------------------------------------------------------------


def test_buscar_json_tenta_de_novo_em_5xx_e_falha_de_rede():
    respostas = [httpx.Response(502), httpx.ConnectError("x"), httpx.Response(200, json={"ok": 1})]

    def handler(request):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    esperas = []
    assert buscar_json(_http(handler), "https://x/y", dormir=esperas.append) == {"ok": 1}
    assert esperas == [1.0, 2.0]


def test_buscar_json_4xx_falha_na_hora():
    chamadas = []

    def handler(request):
        chamadas.append(1)
        return httpx.Response(404)

    with pytest.raises(ErroDeFonte, match="HTTP 404"):
        buscar_json(_http(handler), "https://x/y", dormir=lambda s: None)
    assert len(chamadas) == 1


def test_buscar_json_desiste_depois_das_tentativas():
    with pytest.raises(ErroDeFonte, match="HTTP 503 após 3 tentativas"):
        buscar_json(_http(lambda r: httpx.Response(503)), "https://x/y", dormir=lambda s: None)


def test_buscar_json_resposta_que_nao_e_json():
    with pytest.raises(ErroDeFonte, match="não é JSON"):
        buscar_json(_http(lambda r: httpx.Response(200, text="<html>")), "https://x/y")


# --- ao vivo (pytest -m live) -------------------------------------------------------------


@pytest.mark.live
@pytest.mark.parametrize("fonte", [SPURS, CHELSEA, SAO_PAULO, PSV], ids=lambda f: f.chave)
def test_ao_vivo_a_espn_ainda_responde_no_formato_esperado(fonte):
    from fabionewsletter.fontes import cliente_http

    agora = datetime.now(FUSO)
    with cliente_http() as http:
        eventos = {}
        for url, params in espn.urls(fonte):
            eventos.update({e["id"]: e for e in buscar_json(http, url, params)["events"]})
        assert eventos, "a ESPN não devolveu nenhum evento"
        for evento in eventos.values():
            espn._jogo(evento, fonte)  # todo evento real tem de ser interpretável
        espn.coletar(fonte, _seguido(fonte), _janela(agora), http)
