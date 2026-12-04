import json
from datetime import date, datetime
from functools import partial
from pathlib import Path

import httpx
import pytest
from test_fonte_deezer import buscar_fixture as buscar_deezer

from personalnewsletter import edicao
from personalnewsletter.config import Config, FonteMusicBrainz, Seguido
from personalnewsletter.dedup import deduplicar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, buscar_json, musicbrainz
from personalnewsletter.janela import FUSO, Janela, janela_da_edicao
from personalnewsletter.novidade import chave_de_lancamento

# Listagens reais de 12/11 (enxugadas: só os campos que a Fonte lê).
FIXTURES = Path(__file__).parent / "fixtures" / "musicbrainz"
SELOS = {
    "2185e2e7-55d9-4778-94d7-e303383a10f9": "innervisions",
    "44c2df2a-1fd6-42a0-a4f4-1b0897509866": "diynamic",
    "f92bf0f7-551f-41b4-9d5e-9a956671c44e": "slacker85",
}
INNERVISIONS, DIYNAMIC, SLACKER = SELOS


class RelogioFalso:
    def __init__(self):
        self.agora, self.dormidas = 0.0, []

    def __call__(self):
        return self.agora

    def dormir(self, s):
        self.dormidas.append(s)
        self.agora += s


def _ritmo():
    relogio = RelogioFalso()
    return musicbrainz.Ritmo(relogio=relogio, dormir=relogio.dormir), relogio


def buscar_fixture(http, url, params=None, extras=None, chamadas=None):
    if chamadas is not None:
        chamadas.append(params)
    if extras and params["label"] in extras:
        return extras[params["label"]][params["offset"] // 100]
    assert url == "https://musicbrainz.org/ws/2/release"
    assert params["inc"] == "artist-credits+release-groups" and params["limit"] == 100
    nome = f"releases_{SELOS[params['label']]}_{params['offset']}.json"
    return json.loads((FIXTURES / nome).read_text())


def _selo(id_, nome, mbid):
    fonte = FonteMusicBrainz(tipo="musicbrainz", selo_mbid=mbid)
    return Seguido(id=id_, nome=nome, assunto="musica", fontes=[fonte]), fonte


def _semana(sabado):
    j = janela_da_edicao(sabado, None)
    return Janela(j.inicio_semana, j.fim, j.inicio_semana)


# Edição de sábado 24/10 08:00 com janela da semana: (17/10 08:00, 24/10 08:00].
SABADO = datetime(2026, 10, 24, 8, 0, tzinfo=FUSO)
SEMANA = _semana(SABADO)


def _coletar(seguido, fonte, janela=SEMANA, chamadas=None, **extras):
    ritmo, _ = _ritmo()
    buscar = partial(buscar_fixture, extras=extras, chamadas=chamadas)
    return musicbrainz.coletar(fonte, seguido, janela, httpx.Client(), buscar=buscar, ritmo=ritmo)


def test_lancamento_da_semana_com_artistas_e_selo():
    [n] = _coletar(*_selo("innervisions", "Innervisions", INNERVISIONS))

    assert n.tipo == "lancamento" and n.assunto == "musica" and n.seguido == "innervisions"
    assert n.titulo == "Jimi Jules, Tri/xon, Dixon & Trikk — Looking For You"
    assert n.lancamento.artistas == ("Jimi Jules", "Tri/xon", "Dixon", "Trikk")
    assert n.lancamento.tipo == "ep" and n.lancamento.selo == "Innervisions"
    assert n.lancamento.data == date(2026, 10, 23)
    assert n.quando == datetime(2026, 10, 23, 0, 0, tzinfo=FUSO)
    assert n.chave == "lancamento:looking-for-you:2026-10-23"
    assert n.url.startswith("https://musicbrainz.org/release/")


def test_le_todas_as_paginas_da_listagem_fora_de_ordem():
    chamadas = []
    [n] = _coletar(*_selo("diynamic", "Diynamic", DIYNAMIC), chamadas=chamadas)
    assert [p["offset"] for p in chamadas] == [0, 100, 200]  # 282 lançamentos
    assert n.titulo == "Teenage Mutants — More Chaos" and n.lancamento.tipo == "single"


def test_selo_sem_nada_na_semana():
    assert _coletar(*_selo("slacker-85", "Slacker 85", SLACKER)) == []


def test_edicoes_do_mesmo_lancamento_viram_uma():
    # "Rumpta" (Solomun & Skrillex) tem três releases em 01/07 na Diynamic.
    [n] = _coletar(
        *_selo("diynamic", "Diynamic", DIYNAMIC),
        janela=_semana(datetime(2026, 7, 4, 8, 0, tzinfo=FUSO)),
    )
    assert n.titulo == "Solomun & Skrillex — Rumpta"


def _release(id_, titulo, data, primeira=None, status="Official", tipo="Single", **grupo):
    return {
        "id": id_,
        "title": titulo,
        "status": status,
        "date": data,
        "artist-credit": [{"name": "X", "joinphrase": "", "artist": {"id": "a", "name": "X"}}],
        "release-group": {
            "id": f"rg-{id_}",
            "title": titulo,
            "primary-type": tipo,
            "secondary-types": [],
            "first-release-date": data if primeira is None else primeira,
            **grupo,
        },
    }


def _listagem(*releases):
    return [{"release-offset": 0, "release-count": len(releases), "releases": list(releases)}]


def test_data_incompleta_reedicao_e_bootleg_ficam_de_fora():
    seguido, fonte = _selo("x", "X", SLACKER)
    lista = _listagem(
        _release("1", "Só o ano", "2026"),
        _release("2", "Só o mês", "2026-10"),
        _release("3", "Vinil de um antigo", "2026-10-20", primeira="2024-05-01"),
        _release("4", "Pirata", "2026-10-20", status="Bootleg"),
        _release("5", "Coletânea", "2026-10-20", **{"secondary-types": ["Compilation"]}),
    )
    [n] = _coletar(seguido, fonte, **{SLACKER: lista})
    assert n.lancamento.titulo == "Coletânea" and n.lancamento.tipo == "compile"


def test_chave_igual_a_da_deezer_mesmo_com_hifen_unicode():
    assert chave_de_lancamento("TB‐203", date(2026, 10, 2)) == chave_de_lancamento(
        "TB-203", date(2026, 10, 2)
    )
    assert chave_de_lancamento("Love Is the Dance", date(2026, 11, 6)) == (
        "lancamento:love-is-the-dance:2026-11-06"
    )


def test_lancamento_de_artista_seguido_no_selo_seguido_chega_uma_vez_com_o_link_da_deezer():
    from personalnewsletter.config import FonteDeezer
    from personalnewsletter.fontes import deezer

    jimi_fonte = FonteDeezer(tipo="deezer", artista_id=4314576)
    jimi = Seguido(id="jimi-jules", nome="Jimi Jules", assunto="musica", fontes=[jimi_fonte])
    da_deezer = deezer.coletar(jimi_fonte, jimi, SEMANA, httpx.Client(), buscar=buscar_deezer)
    do_mb = _coletar(*_selo("innervisions", "Innervisions", INNERVISIONS))

    [n] = deduplicar(da_deezer + do_mb, lambda chaves: set())
    assert n.seguido == "jimi-jules" and n.url == "https://www.deezer.com/album/1115124612"


def test_um_segundo_entre_requisicoes_inclusive_entre_selos():
    ritmo, relogio = _ritmo()
    buscar = partial(buscar_fixture)
    for seguido, fonte in (
        _selo("innervisions", "Innervisions", INNERVISIONS),
        _selo("diynamic", "Diynamic", DIYNAMIC),
    ):
        musicbrainz.coletar(fonte, seguido, SEMANA, httpx.Client(), buscar=buscar, ritmo=ritmo)
    assert relogio.dormidas == [1.0] * 4  # 2 + 3 páginas = 5 requisições


def test_ritmo_nao_dorme_se_o_intervalo_ja_passou():
    ritmo, relogio = _ritmo()
    ritmo.esperar()
    relogio.agora += 1.5
    ritmo.esperar()
    relogio.agora += 0.25
    ritmo.esperar()
    assert relogio.dormidas == [0.75]


def test_servidor_ocupado_503_tenta_de_novo():
    pagina = (FIXTURES / "releases_slacker85_0.json").read_text()
    respostas = iter(
        [
            httpx.Response(503, json={"error": "The MusicBrainz web server is currently busy."}),
            httpx.Response(200, text=pagina),
        ]
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda req: next(respostas)))
    dormidas = []
    buscar = partial(buscar_json, dormir=dormidas.append)
    seguido, fonte = _selo("slacker-85", "Slacker 85", SLACKER)
    ritmo, _ = _ritmo()
    janela = _semana(datetime(2026, 10, 3, 8, 0, tzinfo=FUSO))

    [n] = musicbrainz.coletar(fonte, seguido, janela, http, buscar=buscar, ritmo=ritmo)
    assert dormidas == [1.0]
    assert n.titulo == "TB‐203 — TB‐203" and n.lancamento.tipo == "album"


def test_resposta_sem_releases_vira_erro_da_fonte():
    seguido, fonte = _selo("x", "X", SLACKER)
    with pytest.raises(ErroDeFonte, match="busy"):
        _coletar(seguido, fonte, **{SLACKER: [{"error": "busy"}]})


def test_musicbrainz_entra_no_sabado(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["musica"],
            "assuntos": {"musica": {"nome": "Música", "edicoes": {"sabado": {"janela": "semana"}}}},
            "seguidos": [
                {
                    "id": "diynamic",
                    "nome": "Diynamic",
                    "assunto": "musica",
                    "fontes": [{"tipo": "musicbrainz", "selo_mbid": DIYNAMIC}],
                }
            ],
        }
    )
    ritmo, _ = _ritmo()

    def coletar(fonte, seguido, janela, http):
        return musicbrainz.coletar(fonte, seguido, janela, http, buscar=buscar_fixture, ritmo=ritmo)

    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(
            cfg, estado, http, SABADO, dry_run=True, coletores={"musicbrainz": coletar}
        )
    assert [n.titulo for n in r.mensagens[0].novidades] == ["Teenage Mutants — More Chaos"]
    assert "(single · Diynamic)" in r.mensagens[0].texto


def _selos_do_yaml():
    from personalnewsletter.config import carregar

    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    return [(s.id, f.selo_mbid) for s in cfg.seguidos for f in s.fontes if f.tipo == "musicbrainz"]


@pytest.mark.live
@pytest.mark.parametrize(("seguido", "mbid"), _selos_do_yaml())
def test_ao_vivo_todo_selo_do_yaml_existe_e_tem_lancamentos(seguido, mbid):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        lancamentos = musicbrainz._lancamentos(http, mbid, buscar_json, musicbrainz.RITMO)
    assert lancamentos, f"{seguido}: selo {mbid} sem nenhum lançamento no MusicBrainz"
