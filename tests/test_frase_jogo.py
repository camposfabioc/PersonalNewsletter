import copy
import json
from datetime import datetime
from pathlib import Path

import httpx

from fabionewsletter.config import FonteEspn, Seguido
from fabionewsletter.fontes import espn
from fabionewsletter.janela import FUSO, janela_da_edicao

FIXTURES = Path(__file__).parent / "fixtures" / "espn"


def _resumo(liga, evento):
    return json.loads((FIXTURES / f"summary_{liga}_{evento}.json").read_bytes())


# --- frase a partir do resumo -------------------------------------------------------------


def test_spurs_usa_o_headline_do_recap():
    assert (
        espn.frase(_resumo("nba", "401909969"))
        == "Wembanyama, Harper lead Spurs to 10th straight win, 124-119 over Bulls"
    )


def test_chelsea_usa_o_headline_do_recap_mesmo_com_gols_disponiveis():
    assert (
        espn.frase(_resumo("eng.1", "401879239"))
        == "Chelsea fall to defeat at PL strugglers Sunderland after Enzo Le Fée penalty"
    )


def test_sao_paulo_sem_recap_lista_os_gols_mandante_primeiro():
    assert espn.frase(_resumo("bra.1", "401841296"), ordem=("Bahia", "São Paulo")) == (
        "Bahia: Rodrigo Nestor 6'; Erick Pulga 10'; Marcos Victor 81' · "
        "São Paulo: Lucas Moura 43'; Damián Bobadilla 45'+5'"
    )


def test_psv_agrupa_os_gols_do_mesmo_autor():
    frase = espn.frase(_resumo("ned.1", "401875553"), ordem=("SC Cambuur", "PSV Eindhoven"))
    assert frase.startswith("SC Cambuur: Nicky Souren 41'; Iwan Henstra 78' · PSV Eindhoven: ")
    assert "Sven Mijnans 1', 15', 80'" in frase


def test_ordem_do_placar_mesmo_quando_o_visitante_marca_primeiro():
    frase = espn.frase(
        _resumo("uefa.champions", "401915303"), ordem=("PSV Eindhoven", "Club Brugge")
    )
    assert frase == (
        "PSV Eindhoven: Kodai Sano 54' · Club Brugge: Nicolo Tresoldi 25'; Carlos Forbs 65'"
    )


def test_zero_a_zero_sem_recap_fica_so_o_placar():
    assert espn.frase(_resumo("bra.1", "401841298")) is None


def test_penalti_e_gol_contra_sao_marcados():
    resumo = copy.deepcopy(_resumo("uefa.champions", "401915303"))
    resumo["keyEvents"] = [e for e in resumo["keyEvents"] if e.get("scoringPlay")]
    resumo["keyEvents"][0]["type"]["type"] = "penalty---scored"
    resumo["keyEvents"][1]["type"]["type"] = "own-goal"

    frase = espn.frase(resumo, ordem=("PSV Eindhoven", "Club Brugge"))
    assert "Nicolo Tresoldi 25' (pên.)" in frase
    assert "Kodai Sano 54' (contra)" in frase


def test_cobrancas_da_disputa_de_penaltis_nao_viram_gols():
    resumo = copy.deepcopy(_resumo("eng.league_cup", "401921842"))
    resumo.pop("article")
    gol = next(e for e in resumo["keyEvents"] if e.get("scoringPlay"))
    cobranca = copy.deepcopy(gol) | {"clock": {"displayValue": "120'"}}
    resumo["keyEvents"].append({"type": {"type": "start-shootout"}})
    resumo["keyEvents"].append(cobranca)

    frase = espn.frase(resumo, ordem=("Liverpool", "Chelsea"))
    assert frase == "Liverpool: Cody Gakpo 43' (pên.) · Chelsea: Morgan Rogers 40' (pên.)"


# --- integração com a coleta --------------------------------------------------------------

SPURS = FonteEspn(tipo="espn", esporte="basketball", liga="nba", time="sa")


def _coletar(handler):
    seguido = Seguido(id="spurs", nome="Spurs", assunto="esportes", fontes=[SPURS])
    janela = janela_da_edicao(
        datetime(2026, 11, 12, 8, tzinfo=FUSO), datetime(2026, 11, 11, 8, tzinfo=FUSO)
    )
    http = httpx.Client(transport=httpx.MockTransport(handler))
    sem_espera = lambda *a, **k: espn.buscar_json(*a, **k, dormir=lambda s: None)  # noqa: E731
    return espn.coletar(SPURS, seguido, janela, http, buscar=sem_espera)


def _schedule_e(resumo_handler):
    def handler(request):
        if request.url.path.endswith("/summary"):
            return resumo_handler(request)
        return httpx.Response(200, content=(FIXTURES / "basketball_nba_sa.json").read_bytes())

    return handler


def test_coleta_pede_o_resumo_do_jogo_encerrado_e_preenche_a_frase():
    pedidos = []

    def resumo(request):
        pedidos.append((request.url.path, dict(request.url.params)))
        return httpx.Response(200, content=(FIXTURES / "summary_nba_401909969.json").read_bytes())

    [n] = _coletar(_schedule_e(resumo))

    assert pedidos == [("/apis/site/v2/sports/basketball/nba/summary", {"event": "401909969"})]
    assert n.jogo.frase.startswith("Wembanyama, Harper lead Spurs")


def test_resumo_fora_do_ar_mantem_a_novidade_so_com_o_placar():
    [n] = _coletar(_schedule_e(lambda r: httpx.Response(503)))
    assert n.jogo.frase is None
    assert n.titulo.startswith("Chicago Bulls 119 × 124 San Antonio Spurs")


def test_resumo_em_formato_inesperado_tambem_nao_derruba():
    [n] = _coletar(_schedule_e(lambda r: httpx.Response(200, json=["inesperado"])))
    assert n.jogo.frase is None


def test_erro_de_fonte_no_resumo_e_capturado():
    def explode(request):
        raise httpx.ConnectError("sem rede")

    [n] = _coletar(_schedule_e(explode))
    assert n.jogo.frase is None
