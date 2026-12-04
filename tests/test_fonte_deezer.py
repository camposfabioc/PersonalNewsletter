import json
from datetime import date, datetime
from functools import partial
from pathlib import Path

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.config import Config, FonteDeezer, Seguido
from personalnewsletter.dedup import deduplicar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, deezer
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, janela_da_edicao

FIXTURES = Path(__file__).parent / "fixtures" / "deezer"
ARTISTAS = {4314576: "jimi_jules", 179975: "solomun", 30: "eric_prydz"}


def _ler(nome):
    return json.loads((FIXTURES / nome).read_text())


def buscar_fixture(http, url, params=None, extras=None):
    """Responde a partir das fixtures; `extras` sobrepõe URLs (casos sintéticos)."""
    if extras and url in extras:
        return extras[url]
    if url.startswith("https://api.deezer.com/artist/"):
        artista = int(url.split("/")[4])
        return _ler(f"albums_{ARTISTAS[artista]}.json")
    if url.startswith("https://api.deezer.com/album/"):
        return _ler(f"album_{url.rsplit('/', 1)[1]}.json")
    raise AssertionError(f"URL inesperada: {url}")


def _seguido(id_, nome, artista_id):
    fonte = FonteDeezer(tipo="deezer", artista_id=artista_id)
    return Seguido(id=id_, nome=nome, assunto="musica", fontes=[fonte]), fonte


# Edição de sábado 24/10 08:00 com janela da semana: (17/10 08:00, 24/10 08:00].
SABADO = datetime(2026, 10, 24, 8, 0, tzinfo=FUSO)
SEMANA = janela_da_edicao(SABADO, None)
SEMANA = SEMANA.__class__(SEMANA.inicio_semana, SEMANA.fim, SEMANA.inicio_semana)


def _coletar(seguido, fonte, janela=SEMANA, **extras):
    return deezer.coletar(
        fonte, seguido, janela, httpx.Client(), buscar=partial(buscar_fixture, extras=extras)
    )


def test_lancamento_da_semana_com_todos_os_artistas_e_o_selo():
    [n] = _coletar(*_seguido("jimi-jules", "Jimi Jules", 4314576))

    assert n.tipo == "lancamento" and n.assunto == "musica" and n.seguido == "jimi-jules"
    assert n.titulo == "Jimi Jules, Tri/xon, Dixon, Trikk — Looking For You"
    assert n.lancamento.tipo == "ep" and n.lancamento.selo == "Innervisions"
    assert n.lancamento.data == date(2026, 10, 23)
    assert n.quando == datetime(2026, 10, 23, 0, 0, tzinfo=FUSO)
    assert n.chave == "lancamento:looking-for-you:2026-10-23"
    assert n.url == "https://www.deezer.com/album/1115124612"


def test_lista_fora_de_ordem_ainda_acha_o_lancamento():
    albuns = _ler("albums_solomun.json")["data"]
    datas = [a["release_date"] for a in albuns]
    assert datas != sorted(datas, reverse=True)  # a Deezer não ordena por data

    janela = janela_da_edicao(datetime(2026, 10, 3, 8, 0, tzinfo=FUSO), None)
    janela = janela.__class__(janela.inicio_semana, janela.fim, janela.inicio_semana)
    [n] = _coletar(*_seguido("solomun", "Solomun", 179975), janela=janela)
    assert n.titulo == "Dom Dolla, Solomun, Skepta — DANGER DANGER"
    assert n.lancamento.selo == "Three Six Zero Recordings/Columbia Records"


def test_nada_novo():
    assert _coletar(*_seguido("eric-prydz", "Eric Prydz", 30)) == []


def test_mesmo_lancamento_em_dois_seguidos_vira_um_so():
    jimi = _coletar(*_seguido("jimi-jules", "Jimi Jules", 4314576))
    dixon_seguido, dixon_fonte = _seguido("dixon", "Dixon", 4314576)  # mesmo álbum, outro Seguido
    dixon = _coletar(dixon_seguido, dixon_fonte)

    [n] = deduplicar(jimi + dixon, lambda chaves: set())
    assert n.seguido == "jimi-jules"


def test_pre_lancamento_e_data_invalida_ficam_de_fora():
    seguido, fonte = _seguido("x", "X", 1)
    url = "https://api.deezer.com/artist/1/albums"
    albuns = {
        "data": [
            {"id": 1, "title": "Futuro", "release_date": "2026-10-30", "record_type": "single"},
            {"id": 2, "title": "Sem data", "release_date": "0000-00-00", "record_type": "single"},
        ]
    }
    assert _coletar(seguido, fonte, **{url: albuns}) == []


def test_segue_as_paginas():
    seguido, fonte = _seguido("x", "X", 1)
    p1, p2 = (
        "https://api.deezer.com/artist/1/albums",
        "https://api.deezer.com/artist/1/albums?index=100",
    )
    album = {"id": 9, "title": "Na página 2", "release_date": "2026-10-22", "record_type": "ep"}
    [n] = _coletar(
        seguido,
        fonte,
        **{
            p1: {"data": [], "next": p2},
            p2: {"data": [album]},
            "https://api.deezer.com/album/9": {"label": "Selo", "contributors": []},
        },
    )
    assert n.titulo == "X — Na página 2"  # sem créditos, vale o nome do Seguido


def test_erro_da_deezer_com_http_200_vira_erro_da_fonte():
    seguido, fonte = _seguido("x", "X", 1)
    erro = {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}
    with pytest.raises(ErroDeFonte, match="Quota limit exceeded"):
        _coletar(seguido, fonte, **{"https://api.deezer.com/artist/1/albums": erro})


def test_formato_do_lancamento():
    [n] = _coletar(*_seguido("jimi-jules", "Jimi Jules", 4314576))
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["musica"],
            "assuntos": {"musica": {"nome": "Música", "emoji": "🎵", "edicoes": {"sabado": None}}},
            "seguidos": [],
        }
    )
    [msg] = formatar_edicao([n], cfg, SABADO)
    assert msg.texto == (
        "<b>🎵 Música</b>\n\n"
        '1. <a href="https://www.deezer.com/album/1115124612">'
        "Jimi Jules, Tri/xon, Dixon, Trikk — Looking For You</a> <i>(EP · Innervisions)</i>"
    )


def test_musica_so_e_consultada_no_sabado_e_com_a_semana(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["musica"],
            "assuntos": {"musica": {"nome": "Música", "edicoes": {"sabado": {"janela": "semana"}}}},
            "seguidos": [
                {
                    "id": "jimi-jules",
                    "nome": "Jimi Jules",
                    "assunto": "musica",
                    "fontes": [{"tipo": "deezer", "artista_id": 4314576}],
                }
            ],
        }
    )
    chamadas = []

    def coletar(fonte, seguido, janela, http):
        chamadas.append(janela)
        return deezer.coletar(fonte, seguido, janela, http, buscar=buscar_fixture)

    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        quinta = edicao.executar(
            cfg,
            estado,
            http,
            datetime(2026, 10, 22, 8, 0, tzinfo=FUSO),
            dry_run=True,
            coletores={"deezer": coletar},
        )
        assert chamadas == [] and quinta.mensagens[0].novidades == ()

        sabado = edicao.executar(
            cfg, estado, http, SABADO, dry_run=True, coletores={"deezer": coletar}
        )
        [janela] = chamadas
        assert janela.inicio == SEMANA.inicio
        assert [n.titulo for n in sabado.mensagens[0].novidades] == [
            "Jimi Jules, Tri/xon, Dixon, Trikk — Looking For You"
        ]


def _ids_do_yaml():
    from personalnewsletter.config import carregar

    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    return [(s.id, f.artista_id) for s in cfg.seguidos for f in s.fontes if f.tipo == "deezer"]


@pytest.mark.live
@pytest.mark.parametrize(("seguido", "artista_id"), _ids_do_yaml())
def test_ao_vivo_todo_artista_do_yaml_existe_e_tem_lancamentos(seguido, artista_id):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        consultar = deezer._consultor(http, deezer.buscar_json, deezer.Ritmo(0.1))
        albuns = deezer._paginas(consultar, f"{deezer.BASE}/artist/{artista_id}/albums", None)
    assert albuns, f"{seguido}: artista {artista_id} sem nenhum lançamento na Deezer"
