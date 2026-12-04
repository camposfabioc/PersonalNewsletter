from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from personalnewsletter.config import Config, FonteGematsu, Seguido, carregar
from personalnewsletter.dedup import deduplicar
from personalnewsletter.filtro import filtrar
from personalnewsletter.fontes import gematsu, rss
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.orcamento import cortar

# Feed real de 13/11 (20 anúncios de 11 a 13/11).
FEED = Path(__file__).parent / "fixtures" / "gematsu" / "release_dates.xml"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 13, 12, 0, tzinfo=FUSO)
SEMANA = Janela(AGORA - timedelta(days=7), AGORA, AGORA - timedelta(days=7))
NOV13 = date(2026, 11, 13)


def _http():
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=FEED.read_bytes()))
    )


def _coletar(fonte=None, seguido=None):
    fonte = fonte or FonteGematsu(tipo="gematsu", assunto="games")
    return gematsu.coletar(fonte, seguido, SEMANA, _http())


@pytest.mark.parametrize(
    ("titulo", "tags", "esperado"),
    [
        (
            "Dome Keeper coming to PS5, Switch on December 14",
            ("PS5", "Switch", "Dome Keeper", "Release Dates"),
            ("Dome Keeper", "lanca", date(2026, 12, 14), ("PS5", "Switch")),
        ),
        (
            "The Road of Dust and Sorrow delayed to February 19, 2027",
            ("PC", "PS5", "Switch", "The Road of Dust and Sorrow", "Delays"),
            ("The Road of Dust and Sorrow", "adiado", date(2027, 2, 19), ("PS5", "Switch", "PC")),
        ),
        (
            "Romancing SaGa 3: Destinies United release date moved up to February 4, 2027",
            ("PS5", "Switch 2", "Romancing SaGa 3: Destinies United"),
            ("Romancing SaGa 3: Destinies United", "antecipado", date(2027, 2, 4),
             ("PS5", "Switch 2")),
        ),
        (
            "Herdling – Nintendo Switch 2 Edition now available",
            ("Switch 2", "Herdling", "Game Release"),
            ("Herdling", "disponivel", NOV13, ("Switch 2",)),
        ),
        (
            "Don’t Fret launches December 8",
            ("PC", "PS5", "Don't Fret"),
            ("Don't Fret", "lanca", date(2026, 12, 8), ("PS5", "PC")),
        ),
        (
            "Elements Destiny launches December 8 for PS5, Xbox Series, PS4, Xbox One, and PC; "
            "December 15 for Switch",
            ("PC", "PS4", "PS5", "Switch", "Xbox One", "Xbox Series", "Elements Destiny"),
            ("Elements Destiny", "lanca", date(2026, 12, 8),
             ("PS5", "Switch", "Xbox Series", "PC", "PS4", "Xbox One")),
        ),
        (
            "Cook, Serve, Delicious: Re-Mustard! launches January 18, 2027 for PC, later in 2027",
            ("PC", "Cook Serve Delicious: Re-Mustard!"),
            ("Cook, Serve, Delicious: Re-Mustard!", "lanca", date(2027, 1, 18), ("PC",)),
        ),
    ],
)  # fmt: skip
def test_interpretar_titulos_reais(titulo, tags, esperado):
    lj = gematsu.interpretar(titulo, tags, NOV13)
    assert (lj.jogo, lj.situacao, lj.data, lj.plataformas) == esperado


def test_so_no_japao_e_titulo_sem_data_ficam_de_fora():
    japao = "Girls und Panzer: All-Star Tank Carnival adds PS5 and PC versions, launches March 25, 2027 in Japan"  # noqa: E501
    assert gematsu.interpretar(japao, ("PS5",), NOV13) is None
    assert gematsu.interpretar("Elden Ring sells 30 million copies", ("PS5",), NOV13) is None


def test_mes_sem_ano_que_ja_passou_e_do_ano_seguinte():
    lj = gematsu.interpretar("X launches January 18", ("PS5", "X"), NOV13)
    assert lj.data == date(2027, 1, 18)


def test_fonte_do_assunto_so_ps5_e_switch():
    novidades = _coletar()
    jogos = {n.lancamento_jogo.jogo for n in novidades}
    assert "Dome Keeper" in jogos and "Station to Station" in jogos
    assert "Tinker Islands" not in jogos  # só PC
    assert "Cook, Serve, Delicious: Re-Mustard!" not in jogos  # só PC por enquanto
    assert not any("Girls und Panzer" in j for j in jogos)  # só no Japão
    n = next(n for n in novidades if n.lancamento_jogo.jogo == "Dome Keeper")
    assert n.tipo == "lancamento_jogo" and n.assunto == "games" and n.seguido is None
    assert n.chave == f"noticia:{rss.identidade_da_url(n.url)}"  # a mesma do Gematsu geral


def test_dlc_e_atualizacao_caem_no_filtro_de_games():
    titulos = [n.titulo for n in filtrar(_coletar(), CFG)]
    assert not any("DLC" in t for t in titulos)
    assert any(t.startswith("Dome Keeper") for t in titulos)


def test_jogo_seguido_so_o_dele_e_ligado_ao_seguido():
    seguido = Seguido(
        id="dome-keeper", nome="Dome Keeper", assunto="games", fontes=[{"tipo": "gematsu"}]
    )
    [n] = gematsu.coletar(seguido.fontes[0], seguido, SEMANA, _http())
    assert n.seguido == "dome-keeper" and n.fonte == "gematsu:todos"

    # O mesmo artigo vindo da Fonte do Assunto e do RSS geral do Gematsu chega uma vez.
    geral = rss.coletar(
        CFG.assuntos["games"].fontes[1].model_copy(update={"assunto": "games"}),
        None,
        SEMANA,
        _http(),
    )
    todos = [n, *_coletar(), *geral]
    dome = [x for x in deduplicar(todos, lambda c: set()) if "Dome Keeper" in x.titulo]
    assert len(dome) == 1 and dome[0].seguido == "dome-keeper"


def test_lancamentos_tem_teto_proprio_e_nao_disputam_o_das_noticias():
    lancamentos = filtrar(_coletar(), CFG)
    assert len(lancamentos) > 5
    noticias = [
        n.__class__(**{**n.__dict__, "tipo": "noticia", "chave": f"x{i}", "lancamento_jogo": None})
        for i, n in enumerate(lancamentos * 2)
    ]
    corte = cortar(lancamentos + noticias, CFG, "sabado")
    escolhidas = [n for n in corte.escolhidas if n.assunto == "games"]
    assert sum(n.tipo == "noticia" for n in escolhidas) == 5  # teto: 5
    assert sum(n.tipo == "lancamento_jogo" for n in escolhidas) == 5  # teto_lancamentos: 5
    omitidos = [n for n in corte.omitidas if n.tipo == "lancamento_jogo"]
    assert len(omitidos) == len(lancamentos) - 5


def test_formato():
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 30},
            "prioridade": ["games"],
            "assuntos": {"games": {"nome": "Games", "emoji": "🎮", "edicoes": {"sabado": None}}},
        }
    )
    por_jogo = {n.lancamento_jogo.jogo: n for n in _coletar()}
    dome, road = por_jogo["Dome Keeper"], por_jogo["The Road of Dust and Sorrow"]
    [msg] = formatar_edicao([road, dome], cfg, AGORA)
    linhas = msg.texto.split("\n")
    assert linhas[2].endswith(">Dome Keeper</a> <i>(14/12 · PS5, Switch)</i>")
    assert linhas[3].endswith(
        ">The Road of Dust and Sorrow</a> "
        "<i>(adiado para 19/02/2027 · PS5, Switch 2, Switch, Xbox Series, PC)</i>"
    )
