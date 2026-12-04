"""Eindhoven (passo 4.2): feeds reais de 13/11 com o Filtro do YAML. (Taubaté saiu em 15/11.)"""

from datetime import datetime, timedelta
from pathlib import Path

import httpx

from personalnewsletter.config import carregar
from personalnewsletter.filtro import filtrar
from personalnewsletter.fontes import rss
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.orcamento import cortar

FIXTURES = Path(__file__).parent / "fixtures" / "local"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 13, 12, 0, tzinfo=FUSO)
SEMANA = Janela(AGORA - timedelta(days=30), AGORA, AGORA - timedelta(days=30))
ARQUIVOS = {
    "www.ed.nl": "ed_eindhoven.xml",
    "www.dutchnews.nl": "dutchnews_eindhoven.xml",
    "www.eindhoven.nl": "gemeente_eindhoven.xml",
}


def _http():
    def responder(request):
        arquivo = FIXTURES / ARQUIVOS[request.url.host]
        return httpx.Response(200, content=arquivo.read_bytes())

    return httpx.Client(transport=httpx.MockTransport(responder))


def _coletar(assunto_id):
    novidades = []
    for fonte in CFG.assuntos[assunto_id].fontes:
        fonte = fonte.model_copy(update={"assunto": assunto_id})
        novidades += rss.coletar(fonte, None, SEMANA, _http())
    return novidades


def test_eindhoven_so_o_que_cita_a_cidade_e_sem_futebol_do_psv():
    candidatas = _coletar("eindhoven")
    passaram = filtrar(candidatas, CFG)
    assert 15 <= len(passaram) < len(candidatas)
    titulos = [n.titulo for n in passaram]
    assert "Enorm tekort aan laadpalen dreigt in Eindhoven" in titulos
    assert not any("PSV" in t for t in titulos)  # DutchNews: "PSV back on top of Eredivisie…"
    assert "WWII explosives found at Eindhoven airport" in titulos
    assert {n.noticia.idioma for n in passaram} == {"nl", "en"}


def test_sabado_traz_no_maximo_cinco():
    corte = cortar(filtrar(_coletar("eindhoven"), CFG), CFG, "sabado")
    assert sum(n.assunto == "eindhoven" for n in corte.escolhidas) == 5


def test_eindhoven_so_no_sabado_e_taubate_nao_existe_mais():
    assert set(CFG.assuntos["eindhoven"].edicoes) == {"sabado"}
    assert "taubate" not in CFG.assuntos and "taubate" not in CFG.prioridade
