"""Eindhoven e Taubaté (passo 4.2): feeds reais de 13/11 com o Filtro do YAML."""

from datetime import datetime, timedelta
from pathlib import Path

import httpx

from fabionewsletter.config import carregar
from fabionewsletter.filtro import filtrar
from fabionewsletter.fontes import rss
from fabionewsletter.janela import FUSO, Janela
from fabionewsletter.orcamento import cortar

FIXTURES = Path(__file__).parent / "fixtures" / "local"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 13, 12, 0, tzinfo=FUSO)
SEMANA = Janela(AGORA - timedelta(days=30), AGORA, AGORA - timedelta(days=30))
ARQUIVOS = {
    "www.ed.nl": "ed_eindhoven.xml",
    "www.dutchnews.nl": "dutchnews_eindhoven.xml",
    "www.eindhoven.nl": "gemeente_eindhoven.xml",
    "g1.globo.com": "g1_vale.xml",
    "www.vale360news.com.br": "vale360_taubate.xml",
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


def test_taubate_so_o_que_cita_taubate():
    passaram = filtrar(_coletar("taubate"), CFG)
    assert len(passaram) >= 15
    assert all("taubat" in (n.titulo + n.noticia.resumo).lower() for n in passaram)
    assert {n.noticia.veiculo for n in passaram} == {"g1 Vale do Paraíba", "Vale360"}


def test_sabado_traz_no_maximo_cinco_de_cada():
    novidades = filtrar(_coletar("eindhoven") + _coletar("taubate"), CFG)
    corte = cortar(novidades, CFG, "sabado")
    por_assunto = {
        a: sum(n.assunto == a for n in corte.escolhidas) for a in ("eindhoven", "taubate")
    }
    assert por_assunto == {"eindhoven": 5, "taubate": 5}


def test_eindhoven_e_taubate_so_no_sabado():
    for assunto_id in ("eindhoven", "taubate"):
        assert set(CFG.assuntos[assunto_id].edicoes) == {"sabado"}
