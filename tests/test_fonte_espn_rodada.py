import json
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.config import Config, FonteEspnRodada, carregar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, espn_rodada
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, janela_da_edicao

# Rodada real de 21–23/11 (scoreboard por dia, gravado em 13/11).
FIXTURES = Path(__file__).parent / "fixtures" / "espn_rodada"
SABADO = datetime(2026, 11, 21, 8, 0, tzinfo=FUSO)
FONTE = FonteEspnRodada(tipo="espn_rodada", liga="eng.1", assunto="esportes")
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"


def buscar_fixture(http, url, params=None, chamadas=None, mexer=None):
    assert url == URL
    if chamadas is not None:
        chamadas.append(params["dates"])
    caminho = FIXTURES / f"eng1_{params['dates']}.json"
    dados = json.loads(caminho.read_text()) if caminho.exists() else {"events": []}
    if mexer:
        mexer(dados)
    return dados


def _coletar(agora=SABADO, **kwargs):
    janela = janela_da_edicao(agora, None)
    buscar = partial(buscar_fixture, **kwargs)
    return espn_rodada.coletar(FONTE, None, janela, httpx.Client(), buscar=buscar)


def test_rodada_de_sabado_a_segunda_em_ordem():
    chamadas = []
    novidades = _coletar(chamadas=chamadas)
    assert chamadas == ["20261121", "20261122", "20261123"]
    assert len(novidades) == 10
    primeiro, ultimo = novidades[0], novidades[-1]
    assert primeiro.titulo == "Manchester City × Fulham" and primeiro.tipo == "jogo_rodada"
    assert primeiro.assunto == "esportes" and primeiro.seguido is None
    assert primeiro.quando.astimezone(FUSO).strftime("%a %H:%M") == "Sat 13:30"
    assert ultimo.titulo == "Brentford × Everton"  # segunda 21:00 em Amsterdam
    assert ultimo.quando.astimezone(FUSO).strftime("%a %H:%M") == "Mon 21:00"
    assert primeiro.chave.startswith("jogo_rodada:2026-11-21:")


def test_so_no_sabado():
    chamadas = []
    assert _coletar(SABADO - timedelta(days=1), chamadas=chamadas) == []
    assert chamadas == []  # nem consulta


def test_data_fifa_sem_jogos():
    assert _coletar(datetime(2026, 11, 14, 8, 0, tzinfo=FUSO)) == []


def _adiar_liverpool(dados):
    """Simulação (não houve adiamento na temporada até 13/11): status como a ESPN manda."""
    for evento in dados["events"]:
        if "Liverpool" in evento["name"]:
            evento["competitions"][0]["status"]["type"].update(
                {"name": "STATUS_POSTPONED", "state": "post", "completed": False},
                description="Postponed",
            )


CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["esportes"],
        "assuntos": {
            "esportes": {
                "nome": "Esportes",
                "emoji": "⚽",
                "edicoes": {"diaria": None, "sabado": None},
                "fontes": [{"tipo": "espn_rodada", "liga": "eng.1"}],
            }
        },
        "seguidos": [
            {
                "id": "chelsea",
                "nome": "Chelsea",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "soccer", "liga": "all", "time": "363"}],
            }
        ],
    }
)


def test_formato_com_estrela_adiado_e_horario_de_amsterdam():
    novidades = _coletar(mexer=_adiar_liverpool)
    [msg] = formatar_edicao(novidades, CFG, SABADO)
    linhas = msg.texto.split("\n")
    assert linhas[2] == "<i>Rodada: English Premier League</i>"
    assert linhas[3].startswith("1. sáb 13:30 <a href=") and "Manchester City × Fulham" in linhas[3]
    chelsea = next(linha for linha in linhas if "Chelsea" in linha)
    assert chelsea.startswith("4. sáb 16:00 ") and "⭐ Chelsea × Leeds United</a>" in chelsea
    liverpool = next(linha for linha in linhas if "Liverpool" in linha)
    assert liverpool.startswith("9. dom adiado ")
    assert linhas[-1].startswith("10. seg 21:00 ") and "Brentford × Everton" in linhas[-1]


def test_rodada_entra_na_edicao_de_sabado_uma_vez(tmp_path):
    def coletar(fonte, seguido, janela, http):
        return espn_rodada.coletar(fonte, seguido, janela, http, buscar=buscar_fixture)

    coletores = {"espn_rodada": coletar}
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(CFG, estado, http, SABADO, dry_run=True, coletores=coletores)
        assert len(r.mensagens[0].novidades) == 10
        sexta = edicao.executar(
            CFG, estado, http, SABADO - timedelta(days=1), dry_run=True, coletores=coletores
        )
        assert sexta.mensagens[0].novidades == ()


def test_resposta_sem_events_vira_erro():
    def quebrar(dados):
        dados.pop("events")

    with pytest.raises(ErroDeFonte, match="sem `events`"):
        _coletar(mexer=quebrar)


def test_yaml_rodada_da_premier_league_em_esportes():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    assert [f.chave for f in cfg.assuntos["esportes"].fontes] == ["espn_rodada:eng.1"]


@pytest.mark.live
def test_ao_vivo_scoreboard_por_dia_responde():
    from personalnewsletter.fontes import buscar_json, cliente_http

    with cliente_http() as http:
        dados = buscar_json(http, URL, {"dates": "20261121"})
    assert len(dados["events"]) >= 1
