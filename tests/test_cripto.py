"""Cripto (passo 4.5): feeds reais de 13/11; o top 5 do sábado sai do agrupamento."""

from datetime import datetime, timedelta
from pathlib import Path

import httpx

from personalnewsletter.config import carregar
from personalnewsletter.filtro import filtrar
from personalnewsletter.fontes import rss
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.orcamento import cortar

FIXTURES = Path(__file__).parent / "fixtures" / "cripto"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 13, 12, 0, tzinfo=FUSO)
SEMANA = Janela(AGORA - timedelta(days=7), AGORA, AGORA - timedelta(days=7))
ARQUIVOS = {
    "www.coindesk.com": "coindesk.xml",
    "cointelegraph.com": "cointelegraph.xml",
    "www.theblock.co": "theblock.xml",
    "portaldobitcoin.uol.com.br": "portaldobitcoin.xml",
}


def _coletar():
    def responder(request):
        return httpx.Response(200, content=(FIXTURES / ARQUIVOS[request.url.host]).read_bytes())

    http = httpx.Client(transport=httpx.MockTransport(responder))
    novidades = []
    for fonte in CFG.assuntos["cripto"].fontes:
        novidades += rss.coletar(fonte.model_copy(update={"assunto": "cripto"}), None, SEMANA, http)
    return novidades


def test_quatro_veiculos_sem_filtro():
    candidatas = _coletar()
    assert len(candidatas) == 90
    assert filtrar(candidatas, CFG) == candidatas
    veiculos = {n.noticia.veiculo for n in candidatas}
    assert veiculos == {"CoinDesk", "Cointelegraph", "The Block", "Portal do Bitcoin"}


def test_sabado_traz_cinco_e_so_no_sabado():
    corte = cortar(_coletar(), CFG, "sabado")
    assert sum(n.assunto == "cripto" for n in corte.escolhidas) == 5
    assert set(CFG.assuntos["cripto"].edicoes) == {"sabado"}
