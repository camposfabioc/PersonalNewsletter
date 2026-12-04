from datetime import UTC, datetime
from pathlib import Path

import feedparser
import httpx
import pytest

from personalnewsletter.config import FonteRss, Seguido
from personalnewsletter.fontes import ErroDeFonte, rss
from personalnewsletter.janela import FUSO, janela_da_edicao

FIXTURES = Path(__file__).parent / "fixtures" / "rss"


def _ler(nome):
    return rss.entradas(feedparser.parse((FIXTURES / nome).read_bytes()).entries)


def _http(*respostas):
    """Devolve as respostas na ordem; a última se repete."""
    fila = list(respostas)

    def responder(request):
        r = fila.pop(0) if len(fila) > 1 else fila[0]
        return r if isinstance(r, httpx.Response) else httpx.Response(200, content=r)

    return httpx.Client(transport=httpx.MockTransport(responder))


# --- leitura e normalização ---------------------------------------------------------------


def test_rss_real_com_tags_e_rodape_do_wordpress_removido():
    entradas = _ler("passageiro_transferencia.xml")
    assert len(entradas) == 30
    e = entradas[0]
    assert (
        e.titulo == "ALL Accor começa a creditar os pontos da campanha de transferência com a Azul"
    )
    assert e.publicado == datetime(2026, 11, 12, 13, 40, 4, tzinfo=UTC)
    assert e.tags == ("Promoções", "Transferência de pontos")
    assert e.resumo.startswith("O ALL creditou os pontos da campanha de transferência")
    assert all("apareceu primeiro em" not in x.resumo for x in entradas)


def test_atom_real():
    entradas = _ler("simonwillison_atom.xml")
    assert len(entradas) == 30
    assert entradas[0].titulo == "Gemini Decisions API"
    assert entradas[0].url == "https://simonwillison.net/2026/Nov/11/gemini-decisions-api/"
    assert entradas[0].publicado == datetime(2026, 11, 11, 22, 3, 25, tzinfo=UTC)
    assert entradas[0].tags[:3] == ("ai", "generative-ai", "gemini")
    assert all(len(x.resumo) <= rss.RESUMO_MAX for x in entradas)


def test_data_em_gmt_e_em_fuso_negativo_viram_utc():
    assert _ler("ed_eindhoven.xml")[0].publicado == datetime(2026, 11, 12, 16, 15, tzinfo=UTC)
    # -0300 (Brasília) e +0100 (Amsterdam) na fixture escrita à mão
    [smiles, escritorio] = _ler("casos.xml")
    assert smiles.publicado == datetime(2026, 11, 12, 1, 30, tzinfo=UTC)
    assert escritorio.publicado == datetime(2026, 11, 12, 6, 59, 59, tzinfo=UTC)


def test_entradas_sem_data_link_ou_titulo_sao_ignoradas_e_texto_e_limpo():
    [smiles, escritorio] = _ler("casos.xml")
    assert smiles.titulo == "Smiles & Livelo: bônus de 100% na transferência"
    assert smiles.resumo == "Até domingo, transferências com bônus."
    assert smiles.tags == ("Promoções",)  # a categoria em branco some
    # "The post-" no meio do texto não é o rodapé do WordPress
    assert escritorio.resumo == "The post-pandemic office is back, and so are the queues."


# --- URL e chave --------------------------------------------------------------------------


def test_url_limpa_tira_rastreio_e_fragmento_e_mantem_o_resto():
    suja = "https://WWW.Exemplo.com.br/bonus-smiles/?utm_source=rss&utm_medium=feed&id=7#coment"
    assert rss.url_limpa(suja) == "https://www.exemplo.com.br/bonus-smiles/?id=7"
    assert rss.url_limpa("https://x.com/a?fbclid=1") == "https://x.com/a"


@pytest.mark.parametrize(
    "variante",
    [
        "https://www.exemplo.com/noticia/",
        "http://exemplo.com/noticia",
        "https://exemplo.com/noticia?utm_campaign=x#topo",
    ],
)
def test_mesma_noticia_tem_a_mesma_identidade(variante):
    assert rss.identidade_da_url(variante) == "exemplo.com/noticia"


def test_parametros_de_conteudo_mudam_a_identidade():
    assert rss.identidade_da_url("https://x.com/a?id=1") != rss.identidade_da_url(
        "https://x.com/a?id=2"
    )


# --- coleta pela janela -------------------------------------------------------------------

ARS = FonteRss(
    tipo="rss", url="https://arstechnica.com/ai/feed/", nome="Ars Technica", assunto="ai"
)
# Edição de 12/11 08:00 com a anterior em 11/11 08:00: janela (11/11 07:00, 12/11 07:00] UTC.
JANELA = janela_da_edicao(datetime(2026, 11, 12, 8, 0, tzinfo=FUSO), None)


def test_coleta_so_o_que_saiu_na_janela():
    http = _http((FIXTURES / "arstechnica_ai.xml").read_bytes())
    novidades = rss.coletar(ARS, None, JANELA, http)

    titulos = [n.titulo for n in novidades]
    assert "Taiwan’s chipmaking giant TSMC to invest $1B in Anthropic, OpenAI" in titulos
    # 12/11 14:50 UTC: depois do fim da janela, fica para a próxima Edição
    assert not any("smartglasses" in t for t in titulos)
    assert all(JANELA.contem(n.quando) for n in novidades)

    n = novidades[0]
    assert n.tipo == "noticia" and n.assunto == "ai" and n.seguido is None
    assert n.fonte == "rss:https://arstechnica.com/ai/feed/"
    assert n.chave == f"noticia:{rss.identidade_da_url(n.url)}"
    assert n.noticia.veiculo == "Ars Technica" and n.noticia.idioma == "en"
    assert "AI" in n.noticia.tags


def test_coleta_de_seguido_usa_o_assunto_do_seguido_e_o_host_como_veiculo():
    fonte = FonteRss(tipo="rss", url="https://www.exemplo.com.br/feed/", idioma="pt")
    seguido = Seguido(id="exemplo", nome="Exemplo", assunto="milhas", fontes=[fonte])
    http = _http((FIXTURES / "casos.xml").read_bytes())

    [smiles, _] = rss.coletar(fonte, seguido, JANELA, http)

    assert smiles.assunto == "milhas" and smiles.seguido == "exemplo"
    assert smiles.noticia.veiculo == "exemplo.com.br"
    assert smiles.url == "https://www.exemplo.com.br/bonus-smiles/?id=7"
    assert smiles.chave == "noticia:exemplo.com.br/bonus-smiles?id=7"


# --- falhas -------------------------------------------------------------------------------


def test_502_seguido_de_sucesso():
    http = _http(httpx.Response(502), (FIXTURES / "hnrss_llm.xml").read_bytes())
    entradas = rss.buscar_entradas(http, "https://hnrss.org/newest", dormir=lambda s: None)
    assert entradas[0].titulo == "Anthropic IPO"


def test_feed_ilegivel_vira_erro_de_fonte():
    with pytest.raises(ErroDeFonte, match="feed ilegível"):
        rss.buscar_entradas(_http(b"<<<"), "https://x.com/feed")


def test_feed_so_com_entradas_inutilizaveis_vira_erro_e_nao_silencio():
    sem_datas = b"""<rss version="2.0"><channel><title>x</title>
        <item><title>a</title><link>https://x.com/a</link></item></channel></rss>"""
    with pytest.raises(ErroDeFonte, match="nenhuma entrada com título, link e data"):
        rss.buscar_entradas(_http(sem_datas), "https://x.com/feed")


def test_feed_vazio_e_so_nada_novo():
    vazio = b'<rss version="2.0"><channel><title>x</title></channel></rss>'
    assert rss.buscar_entradas(_http(vazio), "https://x.com/feed") == []


# --- ao vivo ------------------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.parametrize(
    "url",
    [
        "https://arstechnica.com/ai/feed/",
        "https://simonwillison.net/atom/everything/",
        "https://passageirodeprimeira.com/categorias/promocoes/transferencia-de-pontos/feed/",
    ],
)
def test_ao_vivo_feeds_continuam_legiveis(url):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        assert rss.buscar_entradas(http, url)


def _feeds_do_yaml():
    from personalnewsletter.config import carregar

    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    fontes = [f for a in cfg.assuntos.values() for f in a.fontes]
    fontes += [f for s in cfg.seguidos for f in s.fontes]
    return sorted({f.url for f in fontes if f.tipo == "rss"})


@pytest.mark.live
@pytest.mark.parametrize("url", _feeds_do_yaml())
def test_ao_vivo_todo_feed_do_yaml_responde_com_entradas(url):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        assert rss.buscar_entradas(http, url)
