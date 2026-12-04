import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from personalnewsletter.config import FonteEspn, Seguido
from personalnewsletter.fontes import espn
from personalnewsletter.janela import FUSO, janela_da_edicao
from personalnewsletter.novidade import Jogo

FIXTURES = Path(__file__).parent / "fixtures" / "espn"


def _resumo(liga, evento):
    return json.loads((FIXTURES / f"summary_{liga}_{evento}.json").read_bytes())


def _jogo(mandante, visitante, mandante_curto=None, visitante_curto=None):
    return Jogo(
        evento_id="1",
        liga="x",
        competicao="x",
        inicio=datetime(2026, 11, 1, tzinfo=UTC),
        horario_definido=True,
        mandante=mandante,
        visitante=visitante,
        mandante_id="1",
        visitante_id="2",
        encerrado=True,
        mandante_curto=mandante_curto,
        visitante_curto=visitante_curto,
    )


# --- frase (recap) ------------------------------------------------------------------------


def test_spurs_usa_o_headline_do_recap():
    assert (
        espn.frase(_resumo("nba", "401909969"))
        == "Wembanyama, Harper lead Spurs to 10th straight win, 124-119 over Bulls"
    )


def test_chelsea_usa_o_headline_do_recap():
    assert (
        espn.frase(_resumo("eng.1", "401879239"))
        == "Chelsea fall to defeat at PL strugglers Sunderland after Enzo Le Fée penalty"
    )


def test_sem_recap_nao_ha_frase():
    assert espn.frase(_resumo("bra.1", "401841296")) is None


# --- destaques: cestinhas (NBA) -----------------------------------------------------------


def test_nba_mostra_o_cestinha_de_cada_time_mandante_primeiro():
    jogo = _jogo("Chicago Bulls", "San Antonio Spurs", "Bulls", "Spurs")
    assert espn.destaques(_resumo("nba", "401909969"), jogo) == (
        "Cestinhas: Jalen Smith 23 (Bulls) · Victor Wembanyama 32 (Spurs)"
    )


def test_nba_sem_nome_curto_usa_o_nome_completo():
    jogo = _jogo("Chicago Bulls", "San Antonio Spurs")
    assert "Victor Wembanyama 32 (San Antonio Spurs)" in espn.destaques(
        _resumo("nba", "401909969"), jogo
    )


# --- destaques: gols (futebol) ------------------------------------------------------------


def test_chelsea_tem_gols_mesmo_com_recap():
    jogo = _jogo("Sunderland", "Chelsea")
    assert (
        espn.destaques(_resumo("eng.1", "401879239"), jogo) == "Sunderland: Enzo Le Fée 36' (pên.)"
    )


def test_sao_paulo_gols_por_time_mandante_primeiro():
    jogo = _jogo("Bahia", "São Paulo")
    assert espn.destaques(_resumo("bra.1", "401841296"), jogo) == (
        "Bahia: Rodrigo Nestor 6'; Erick Pulga 10'; Marcos Victor 81' · "
        "São Paulo: Lucas Moura 43'; Damián Bobadilla 45'+5'"
    )


def test_psv_agrupa_os_gols_do_mesmo_autor():
    texto = espn.destaques(_resumo("ned.1", "401875553"), _jogo("SC Cambuur", "PSV Eindhoven"))
    assert texto.startswith("SC Cambuur: Nicky Souren 41'; Iwan Henstra 78' · PSV Eindhoven: ")
    assert "Sven Mijnans 1', 15', 80'" in texto


def test_ordem_do_placar_mesmo_quando_o_visitante_marca_primeiro():
    jogo = _jogo("PSV Eindhoven", "Club Brugge")
    assert espn.destaques(_resumo("uefa.champions", "401915303"), jogo) == (
        "PSV Eindhoven: Kodai Sano 54' · Club Brugge: Nicolo Tresoldi 25'; Carlos Forbs 65'"
    )


def test_zero_a_zero_sem_recap_fica_so_o_placar():
    resumo = _resumo("bra.1", "401841298")
    assert espn.frase(resumo) is None
    assert espn.destaques(resumo, _jogo("São Paulo", "Corinthians")) is None


def test_penalti_e_gol_contra_sao_marcados():
    resumo = copy.deepcopy(_resumo("uefa.champions", "401915303"))
    resumo["keyEvents"] = [e for e in resumo["keyEvents"] if e.get("scoringPlay")]
    resumo["keyEvents"][0]["type"]["type"] = "penalty---scored"
    resumo["keyEvents"][1]["type"]["type"] = "own-goal"

    texto = espn.destaques(resumo, _jogo("PSV Eindhoven", "Club Brugge"))
    assert "Nicolo Tresoldi 25' (pên.)" in texto
    assert "Kodai Sano 54' (contra)" in texto


def test_cobrancas_da_disputa_de_penaltis_nao_viram_gols():
    resumo = copy.deepcopy(_resumo("eng.league_cup", "401921842"))
    gol = next(e for e in resumo["keyEvents"] if e.get("scoringPlay"))
    cobranca = copy.deepcopy(gol) | {"clock": {"displayValue": "120'"}}
    resumo["keyEvents"] += [{"type": {"type": "start-shootout"}}, cobranca]

    assert espn.destaques(resumo, _jogo("Liverpool", "Chelsea")) == (
        "Liverpool: Cody Gakpo 43' (pên.) · Chelsea: Morgan Rogers 40' (pên.)"
    )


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


def test_coleta_pede_o_resumo_e_preenche_frase_e_cestinhas():
    pedidos = []

    def resumo(request):
        pedidos.append((request.url.path, dict(request.url.params)))
        return httpx.Response(200, content=(FIXTURES / "summary_nba_401909969.json").read_bytes())

    [n] = _coletar(_schedule_e(resumo))

    assert pedidos == [("/apis/site/v2/sports/basketball/nba/summary", {"event": "401909969"})]
    assert n.jogo.frase.startswith("Wembanyama, Harper lead Spurs")
    assert n.jogo.destaques == "Cestinhas: Jalen Smith 23 (Bulls) · Victor Wembanyama 32 (Spurs)"


def test_resumo_fora_do_ar_mantem_a_novidade_so_com_o_placar():
    [n] = _coletar(_schedule_e(lambda r: httpx.Response(503)))
    assert n.jogo.frase is None and n.jogo.destaques is None
    assert n.titulo.startswith("Chicago Bulls 119 × 124 San Antonio Spurs")


def test_resumo_em_formato_inesperado_tambem_nao_derruba():
    [n] = _coletar(_schedule_e(lambda r: httpx.Response(200, json=["inesperado"])))
    assert n.jogo.frase is None


def test_falha_de_rede_no_resumo_e_absorvida():
    def explode(request):
        raise httpx.ConnectError("sem rede")

    [n] = _coletar(_schedule_e(explode))
    assert n.jogo.frase is None
