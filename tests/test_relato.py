from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import feedparser
import httpx
import pytest

from fabionewsletter.config import FonteEspn, Seguido
from fabionewsletter.fontes import ErroDeFonte, espn, relato
from fabionewsletter.janela import FUSO, janela_da_edicao
from fabionewsletter.novidade import Jogo

FIXTURES = Path(__file__).parent / "fixtures"
GAZETA = FIXTURES / "relatos" / "gazeta_sao_paulo.xml"
URL_GAZETA = "https://www.gazetaesportiva.com/times/sao-paulo/feed/"

# São Paulo 0 x 0 Corinthians, 04/11 21:30 em Brasília.
CLASSICO = Jogo(
    evento_id="401841298",
    liga="bra.1",
    competicao="Brazilian Serie A",
    inicio=datetime(2026, 11, 5, 0, 30, tzinfo=UTC),
    horario_definido=True,
    mandante="São Paulo",
    visitante="Corinthians",
    mandante_id="2026",
    visitante_id="874",
    encerrado=True,
    mandante_curto="São Paulo",
    visitante_curto="Corinthians",
)


@pytest.fixture(scope="module")
def entradas():
    return relato.entradas(feedparser.parse(GAZETA.read_bytes()).entries)


def _entrada(titulo, depois=timedelta(hours=2), jogo=CLASSICO):
    return relato.Entrada(
        titulo=titulo, resumo="", url="https://x/y", publicado=jogo.inicio + depois
    )


# --- escolha do relato --------------------------------------------------------------------


def test_le_o_feed_real_com_titulo_resumo_e_data(entradas):
    assert len(entradas) == 50
    e = next(e for e in entradas if "empatam clássico" in e.titulo)
    assert e.resumo.startswith("São Paulo e Corinthians empataram sem gols na Vila Belmiro")
    assert "O post" not in e.resumo
    assert e.publicado == datetime(2026, 11, 5, 2, 30, 26, tzinfo=UTC)  # 23:30:26 em Brasília


def test_encontra_o_relato_do_classico(entradas):
    r = relato.encontrar_relato(entradas, CLASSICO)
    assert r.titulo == (
        "São Paulo e Corinthians empatam clássico com chances perdidas, gol anulado e expulsão"
    )
    assert r.url.startswith("https://www.gazetaesportiva.com/campeonatos/brasileiro-serie-a/")


def test_sem_o_relato_nao_pega_materia_acessoria(entradas):
    sem_relato = [e for e in entradas if "empatam clássico" not in e.titulo]
    # Sobram "Veja os melhores momentos de São Paulo 0 x 0 Corinthians", "Rafael reclama…",
    # "São Paulo perde trio para jogo contra o Fluminense", fotos…
    assert relato.encontrar_relato(sem_relato, CLASSICO) is None


@pytest.mark.parametrize(
    "titulo",
    [
        "São Paulo vence Corinthians e avança à semifinal do Paulista sub-17",
        "São Paulo x Corinthians: veja fotos do clássico",
        "Atuações do São Paulo contra o Corinthians",
        "Escalação do São Paulo contra o Corinthians",
    ],
)
def test_descarta_base_galeria_atuacoes_escalacao(titulo):
    assert relato.encontrar_relato([_entrada(titulo)], CLASSICO) is None


def test_precisa_citar_o_adversario_certo():
    assert relato.encontrar_relato([_entrada("São Paulo vence o Santos")], CLASSICO) is None


def test_fora_do_horario_do_jogo_nao_vale():
    titulo = "São Paulo e Corinthians empatam clássico"
    assert relato.encontrar_relato([_entrada(titulo, timedelta(minutes=30))], CLASSICO) is None
    assert relato.encontrar_relato([_entrada(titulo, timedelta(hours=7))], CLASSICO) is None


def test_apelido_do_adversario():
    jogo = replace(CLASSICO, visitante="Internacional", visitante_curto="Internacional")
    r = relato.encontrar_relato([_entrada("Inter bate o São Paulo no Morumbis")], jogo)
    assert r is not None


def test_nome_que_e_prefixo_de_outro_nao_casa():
    jogo = replace(CLASSICO, visitante="Santos", visitante_curto="Santos")
    assert relato.encontrar_relato([_entrada("São Paulo vence o Santos-AP")], jogo) is None


def test_feed_ilegivel_vira_erro_de_fonte():
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<<<")))
    with pytest.raises(ErroDeFonte, match="RSS ilegível"):
        relato.buscar_entradas(http, URL_GAZETA)


# --- integração com a Fonte ESPN ----------------------------------------------------------

SAO_PAULO = FonteEspn(
    tipo="espn", esporte="soccer", liga="all", time="2026", relato_rss=[URL_GAZETA]
)


def _handler(gazeta=lambda: httpx.Response(200, content=GAZETA.read_bytes())):
    def handler(request):
        if request.url.host == "www.gazetaesportiva.com":
            return gazeta()
        if request.url.path.endswith("/summary"):
            arquivo = f"summary_bra.1_{request.url.params['event']}.json"
            return httpx.Response(200, content=(FIXTURES / "espn" / arquivo).read_bytes())
        sufixo = "_fixture" if request.url.params.get("fixture") == "true" else ""
        arquivo = f"soccer_all_2026{sufixo}.json"
        return httpx.Response(200, content=(FIXTURES / "espn" / arquivo).read_bytes())

    return handler


def _coletar(handler):
    seguido = Seguido(id="sao-paulo", nome="São Paulo", assunto="esportes", fontes=[SAO_PAULO])
    janela = janela_da_edicao(
        datetime(2026, 11, 5, 8, tzinfo=FUSO), datetime(2026, 11, 4, 8, tzinfo=FUSO)
    )
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return espn.coletar(SAO_PAULO, seguido, janela, http)


def test_resultado_do_sao_paulo_ganha_o_relato_em_portugues():
    [n] = _coletar(_handler())

    assert n.jogo.placar == "São Paulo 0 × 0 Corinthians"
    assert n.jogo.frase.startswith("São Paulo e Corinthians empatam clássico")
    assert n.url.startswith("https://www.gazetaesportiva.com/")


def test_gazeta_fora_do_ar_mantem_o_resultado_sem_relato():
    [n] = _coletar(_handler(gazeta=lambda: httpx.Response(404)))

    assert n.jogo.frase is None
    assert n.url.startswith("https://www.espn.com/")


@pytest.mark.live
def test_ao_vivo_feed_da_gazeta_responde():
    from fabionewsletter.fontes import cliente_http

    with cliente_http() as http:
        assert relato.buscar_entradas(http, URL_GAZETA)
