import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from personalnewsletter import acervo, edicao
from personalnewsletter.config import (
    Config,
    Seguido,
    carregar,
)
from personalnewsletter.dedup import deduplicar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, Ritmo, ra
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.novidade import de_dict, para_dict

# Respostas reais do RA em 13/11 (consulta da própria Fonte).
FIXTURES = Path(__file__).parent / "fixtures" / "ra"
ARQUIVOS = {"758": "artista_758_dixon", "39167": "promotor_39167_awakenings"}
ARQUIVOS["109027"] = "club_109027_thuishaven"
AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=FUSO)
JANELA = Janela(AGORA - timedelta(days=15), AGORA, AGORA - timedelta(days=15))


def buscar_fixture(http, url, params=None, *, corpo, cabecalhos, extras=None):
    assert url == "https://ra.co/graphql" and cabecalhos["Referer"] == "https://ra.co/"
    assert "events(type: LATEST" in corpo["query"]
    id_ = corpo["variables"]["id"]
    if extras and id_ in extras:
        return extras[id_]
    return json.loads((FIXTURES / f"{ARQUIVOS[id_]}.json").read_text())


DIXON = Seguido(
    id="dixon",
    nome="Dixon",
    assunto="musica",
    fontes=[{"tipo": "ra_artista", "artista_id": "758", "assunto": "shows"}],
)
AWAKENINGS = Seguido(
    id="awakenings",
    nome="Awakenings",
    assunto="shows",
    fontes=[{"tipo": "ra_promotor", "promotor_id": "39167"}],
)
THUISHAVEN = Seguido(
    id="thuishaven",
    nome="Thuishaven",
    assunto="musica",
    fontes=[{"tipo": "ra_club", "club_id": "109027"}],
)


def _coletar(seguido, janela=JANELA, **extras):
    [fonte] = seguido.fontes
    buscar = partial(buscar_fixture, extras=extras)
    return ra.coletar(fonte, seguido, janela, httpx.Client(), buscar=buscar, ritmo=Ritmo(0))


def test_shows_do_artista_fora_dos_paises_ficam_de_fora():
    assert _coletar(DIXON) == []  # Dixon só tem datas fora da NL (padrão do Seguido)


def test_show_do_artista_com_local_data_e_anuncio():
    dixon = DIXON.model_copy(update={"paises": ["ES"]})
    novidades = {n.show.evento_id: n for n in _coletar(dixon)}
    assert set(novidades) == {"2583695", "2580404"}  # Madrid e Primavera Bits Barcelona

    n = novidades["2583695"]
    assert n.tipo == "show" and n.assunto == "shows" and n.seguido == "dixon"
    assert n.chave == "show:ra:2583695" and n.fonte == "ra_artista:758"
    assert n.url == "https://ra.co/events/2583695"
    assert n.quando == datetime(2026, 11, 12, 15, 29, 41, 720000, tzinfo=UTC)
    s = n.show
    assert (s.titulo, s.local, s.cidade, s.pais) == ("Dixon / TBC / Argia", "Mondo", "Madrid", "ES")
    assert s.data == date(2027, 1, 5) and s.fim == date(2027, 1, 6)  # vira a noite
    assert ("758", "Dixon") in s.artistas and not s.festival


def test_festival_do_promotor_so_na_holanda():
    novidades = _coletar(AWAKENINGS)
    assert {n.show.titulo for n in novidades} == {"UPCLOSE 2027", "Awakenings Festival 2027"}
    festival = next(n for n in novidades if n.show.festival)
    assert festival.assunto == "shows" and festival.show.cidade == "All"  # Beekse Bergen
    assert (festival.show.data, festival.show.fim) == (date(2027, 7, 9), date(2027, 7, 11))


def test_club_traz_todos_os_eventos_sem_filtro_de_pais():
    novidades = _coletar(THUISHAVEN)
    assert len(novidades) == 21 and {n.assunto for n in novidades} == {"musica"}
    assert {n.show.local for n in novidades} == {"Thuishaven"}


def _evento(id_, inicio, fim, pais="NL"):
    return {
        "id": id_,
        "title": f"Evento {id_}",
        "startTime": inicio,
        "endTime": fim,
        "datePosted": "2026-11-01T10:00:00.000Z",
        "isFestival": False,
        "contentUrl": f"/events/{id_}",
        "venue": {"name": "V", "area": {"name": "Amsterdam", "country": {"urlCode": pais}}},
        "artists": [],
    }


def _resposta(*eventos, entidade="venue"):
    return {"data": {entidade: {"name": "X", "events": list(eventos)}}}


def test_evento_que_ja_terminou_fica_de_fora_e_o_de_hoje_entra():
    resposta = _resposta(
        _evento("1", "2026-11-12T23:00:00.000", "2026-11-13T06:00:00.000"),  # termina hoje
        _evento("2", "2026-11-11T23:00:00.000", "2026-11-12T06:00:00.000"),  # terminou ontem
    )
    assert [n.show.evento_id for n in _coletar(THUISHAVEN, **{"109027": resposta})] == ["1"]


def test_erros_do_graphql_viram_erro_da_fonte():
    erro = {"errors": [{"message": "Internal server error"}], "data": None}
    with pytest.raises(ErroDeFonte, match="Internal server error"):
        _coletar(THUISHAVEN, **{"109027": erro})
    with pytest.raises(ErroDeFonte, match="venue não existe"):
        _coletar(THUISHAVEN, **{"109027": {"data": {"venue": None}}})


def test_um_segundo_entre_consultas():
    agora, dormidas = [0.0], []
    ritmo = Ritmo(1.0, relogio=lambda: agora[0], dormir=dormidas.append)
    for seguido in (AWAKENINGS, THUISHAVEN):
        [fonte] = seguido.fontes
        ra.coletar(fonte, seguido, JANELA, httpx.Client(), buscar=buscar_fixture, ritmo=ritmo)
    assert dormidas == [1.0]


def test_json_do_acervo_ida_e_volta():
    n = _coletar(AWAKENINGS)[0]
    assert de_dict(json.loads(json.dumps(para_dict(n)))) == n


# --- acervo: "anúncio novo" = primeira vez visto --------------------------------------------


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "e.sqlite") as e:
        yield e


def _show(id_="1", fonte="ra_artista:758", anunciado=AGORA - timedelta(days=60), dia=None):
    n = _coletar(AWAKENINGS)[0]
    dia = dia or date(2027, 7, 9)
    return replace(
        n,
        chave=f"show:ra:{id_}",
        fonte=fonte,
        quando=anunciado,
        show=replace(n.show, evento_id=id_, data=dia, fim=dia),
    )


def test_show_antigo_numa_fonte_conhecida_conta_de_quando_foi_visto(estado):
    estado.guardar_candidatas([_show("velho")], AGORA - timedelta(days=1), acervo.momento)
    # Dixon entra no line-up de um festival anunciado há 2 meses: é novidade hoje.
    estado.guardar_candidatas([_show("novo")], AGORA, acervo.momento)
    momentos = {
        n.show.evento_id: m for n, m in estado.candidatas(AGORA - timedelta(days=90), AGORA)
    }
    assert momentos["novo"] == AGORA
    assert momentos["velho"] == AGORA - timedelta(days=60)  # 1ª coleta da Fonte: data do anúncio


def test_show_fica_no_acervo_ate_acontecer(estado):
    dia = (AGORA + timedelta(days=40)).date()
    estado.guardar_candidatas([_show(dia=dia)], AGORA, acervo.momento)
    depois = AGORA + timedelta(days=20)
    assert estado.apagar_candidatas(depois - acervo.RETENCAO, depois) == 0
    assert estado.momentos([("show:ra:1", "ra_artista:758")])  # ainda lá: não volta como novo

    passou = datetime.combine(dia + timedelta(days=2), datetime.min.time(), tzinfo=FUSO)
    assert estado.apagar_candidatas(passou - acervo.RETENCAO, passou) == 1


# --- dedup e formato ------------------------------------------------------------------------


def test_mesmo_evento_pelo_club_e_pelo_artista_fica_o_do_artista():
    do_club = replace(_show(fonte="ra_club:109027"), assunto="musica", seguido="thuishaven")
    do_artista = replace(_show(fonte="ra_artista:758"), assunto="shows", seguido="dixon")
    [n] = deduplicar([do_club, do_artista], lambda chaves: set())
    assert n.fonte == "ra_artista:758" and n.assunto == "shows"


CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["shows", "musica"],
        "assuntos": {
            "shows": {"nome": "Shows", "emoji": "🎧", "edicoes": {"diaria": None}},
            "musica": {"nome": "Música", "emoji": "🎵", "edicoes": {"sabado": None}},
        },
        "seguidos": [
            DIXON.model_dump(),
            AWAKENINGS.model_dump(),
            THUISHAVEN.model_dump(),
        ],
    }
)


def test_formato_dos_shows():
    dixon = DIXON.model_copy(update={"paises": ["ES"]})
    madrid = next(n for n in _coletar(dixon) if n.show.evento_id == "2583695")
    festival = next(n for n in _coletar(AWAKENINGS) if n.show.festival)
    [msg] = formatar_edicao([festival, madrid], CFG, AGORA)
    assert msg.texto == (
        "<b>🎧 Shows</b>\n\n<i>Novos anúncios</i>\n"
        '1. <a href="https://ra.co/events/2583695">⭐ Dixon — Dixon / TBC / Argia</a>'
        " <i>(Mondo, Madrid, Espanha · ter 05/01/2027)</i>\n"
        '2. <a href="https://ra.co/events/2543921">⭐ Awakenings Festival 2027</a>'
        " <i>(Beekse Bergen · sex 09/07/2027)</i>"
    )


def test_formato_do_club_com_seguido_no_lineup_primeiro():
    eventos = {n.show.evento_id: n for n in _coletar(THUISHAVEN)}
    comum = eventos["2582809"]  # 13/12
    com_dixon = eventos["2583987"]  # 20/02/2027
    com_dixon = replace(
        com_dixon, show=replace(com_dixon.show, artistas=(("1", "Mees Salomé"), ("758", "Dixon")))
    )
    [msg] = formatar_edicao([comum, com_dixon], CFG, AGORA)
    linhas = msg.texto.split("\n")
    assert linhas[0] == "<b>🎵 Música · Clubs</b>"
    assert linhas[2] == "<i>Novos anúncios</i>"
    assert linhas[3] == (
        '1. <a href="https://ra.co/events/2583987">Thuishaven with Mees Salomé 5HRS</a>'
        " <i>(sáb 20/02/2027 · com ⭐ Dixon)</i>"  # o título já diz o club: sem "Thuishaven:"
    )
    assert linhas[4] == "   Mees Salomé, ⭐ Dixon"  # line-up embaixo
    assert linhas[5].startswith("2. ") and linhas[5].endswith("<i>(dom 13/12)</i>")


# --- Edição: a coleta periódica vê, a Diária entrega uma vez ---------------------------------


def test_show_novo_chega_uma_vez_na_diaria(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["shows"],
            "assuntos": {"shows": {"nome": "Shows", "edicoes": {"diaria": None}}},
            "seguidos": [AWAKENINGS.model_dump()],
        }
    )
    sem_upclose = json.loads((FIXTURES / "promotor_39167_awakenings.json").read_text())
    eventos = sem_upclose["data"]["promoter"]["events"]
    sem_upclose["data"]["promoter"]["events"] = [e for e in eventos if e["id"] != "2448226"]
    respostas = {"39167": sem_upclose}

    def coletar(fonte, seguido, janela, http):
        buscar = partial(buscar_fixture, extras=respostas)
        return ra.coletar(fonte, seguido, janela, http, buscar=buscar, ritmo=Ritmo(0))

    class Telegram:
        def __init__(self):
            self.textos = []

        def enviar(self, texto, *, silenciosa=False, teclado=None):
            self.textos.append(texto)
            return [len(self.textos)]

    coletores = {"ra_promotor": coletar}
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        quinta = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)
        edicao.coletar(cfg, estado, http, quinta - timedelta(hours=1), coletores=coletores)
        tg = Telegram()
        edicao.executar(cfg, estado, http, quinta, mensageiro=tg, coletores=coletores)
        assert tg.textos == ["Nada novo hoje ✌️"]  # 1ª coleta: anúncios antigos não entram

        # O UPCLOSE aparece no RA (anunciado em maio): é novidade na sexta, uma vez só.
        respostas.pop("39167")
        tg = Telegram()
        edicao.executar(cfg, estado, http, AGORA, mensageiro=tg, coletores=coletores)
        assert "UPCLOSE 2027" in tg.textos[0] and "Awakenings Festival" not in tg.textos[0]

        tg = Telegram()
        sabado = AGORA + timedelta(days=1)
        edicao.executar(cfg, estado, http, sabado, mensageiro=tg, coletores=coletores)
        assert tg.textos == ["Nada novo hoje ✌️"]


# --- YAML e ao vivo -------------------------------------------------------------------------


def _fontes_do_yaml():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    return [(s.id, f) for s in cfg.seguidos for f in s.fontes if f.tipo.startswith("ra_")]


def test_yaml_artistas_e_selos_mandam_os_shows_para_shows():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    for s in cfg.seguidos:
        for f in s.fontes:
            if f.tipo in ("ra_artista", "ra_promotor"):
                assert s.assunto_da(f) == "shows", s.id
            if f.tipo == "ra_club":
                assert s.assunto_da(f) == "musica", s.id


@pytest.mark.live
@pytest.mark.parametrize(("seguido", "fonte"), _fontes_do_yaml())
def test_ao_vivo_todo_id_do_ra_existe(seguido, fonte):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        ra.eventos(fonte, http)  # ErroDeFonte se o id não existir


def test_yaml_shows_dos_djs_na_europa_ocidental_e_central():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    djs = [s for s in cfg.seguidos if any(f.tipo == "ra_artista" for f in s.fontes)]
    assert len(djs) == 23  # Tri/xon (Trikk + Dixon) só tem lançamentos
    assert all(s.id != "trixon" for s in djs)
    for s in djs:
        assert {"NL", "BE", "DE", "AT", "CH", "UK", "FR", "ES", "PT", "IT"} <= set(s.paises), s.id
        assert "*" not in s.paises and "US" not in s.paises, s.id
