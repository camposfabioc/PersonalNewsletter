from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from personalnewsletter.config import Config, carregar
from personalnewsletter.filtro import filtrar, seguido_citado
from personalnewsletter.fontes import rss
from personalnewsletter.janela import FUSO, Janela

# Feed real de 13/11 (10 anúncios, nenhum de Seguido) + 3 itens sintéticos marcados no arquivo.
FEED = Path(__file__).parent / "fixtures" / "podiuminfo" / "news.xml"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=FUSO)


def _podiuminfo():
    [fonte] = [f for f in CFG.assuntos["shows"].fontes if f.tipo == "rss"]
    return fonte.model_copy(update={"assunto": "shows"})


def _coletar():
    http = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=FEED.read_bytes()))
    )
    janela = Janela(AGORA - timedelta(days=7), AGORA, AGORA - timedelta(days=7))
    return rss.coletar(_podiuminfo(), None, janela, http)


def test_so_passam_anuncios_de_seguidos_e_ficam_ligados_a_eles():
    candidatas = _coletar()
    assert len(candidatas) == 13 and {n.assunto for n in candidatas} == {"shows"}

    passaram = {n.titulo: n.seguido for n in filtrar(candidatas, CFG)}
    assert passaram == {
        "Solomun komt in juni 2027 naar de Ziggo Dome": "solomun",
        "Mano Le Tough en Ameland Festival maken programma bekend": "manoletough",  # apelido
    }


def test_so_o_titulo_conta_e_nome_e_palavra_inteira():
    # "Dixons" e "Ameland" não são Dixon nem Âme; o resumo cita Dixon e Solomun, mas não conta.
    candidatas = [n for n in _coletar() if n.titulo.startswith("Ameland Festival")]
    assert candidatas and filtrar(candidatas, CFG) == []


@pytest.mark.parametrize(
    ("titulo", "esperado"),
    [
        ("Âme speelt in Paradiso", "ame"),
        ("Ame speelt in Paradiso", "ame"),  # sem acento
        ("ADE maakt eerste namen bekend", "ade"),
        ("Amsterdam Dance Event 2027 maakt data bekend", "ade"),
        ("DEADMAU5 komt naar AFAS Live", "deadmau5"),
        ("Motor City Drum Ensemble en MCDE", "motor-city-drum-ensemble"),
        ("Tri/xon speelt in Melkweg", None),  # Trikk + Dixon: só lançamentos, sem shows
        ("Amsterdam Dance Event met Dixon", "ade"),  # o nome mais longo ganha
        ("Thuishaven maakt winterprogramma bekend", None),  # club não entra em Shows
        ("Racoon kondigt extra jubileumconcert aan", None),
    ],
)
def test_seguido_citado(titulo, esperado):
    assert seguido_citado(titulo, CFG, "shows") == esperado


def test_noticia_que_ja_e_de_um_seguido_nao_passa_pelo_filtro():
    [n] = [n for n in _coletar() if n.titulo.startswith("Racoon")]
    n = n.__class__(**{**n.__dict__, "seguido": "dixon"})
    assert filtrar([n], CFG) == [n]


def test_cita_seguidos_so_no_filtro_do_assunto():
    dados = {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["shows"],
        "assuntos": {
            "shows": {
                "nome": "Shows",
                "edicoes": {"diaria": None},
                "fontes": [
                    {"tipo": "rss", "url": "https://x.nl/rss", "filtro": {"cita_seguidos": True}}
                ],
            }
        },
    }
    with pytest.raises(ValueError, match="cita_seguidos` só vale no Filtro do Assunto"):
        Config.model_validate(dados)


@pytest.mark.live
def test_ao_vivo_feed_do_podiuminfo_responde():
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        entradas = rss.buscar_entradas(http, _podiuminfo().url)
    assert len(entradas) >= 5
