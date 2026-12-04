import json
from datetime import date, datetime
from functools import partial
from pathlib import Path

import httpx
import pytest
from test_fonte_musicbrainz import SLACKER
from test_fonte_musicbrainz import buscar_fixture as buscar_mb

from personalnewsletter import edicao
from personalnewsletter.config import Config, FonteDeezerSelo, Seguido, carregar
from personalnewsletter.dedup import deduplicar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, Ritmo, deezer, musicbrainz
from personalnewsletter.janela import FUSO, Janela, janela_da_edicao

# Busca real de 12/11 (64 álbuns) e os detalhes dos 20 de maior id, enxugados.
FIXTURES = Path(__file__).parent / "fixtures" / "deezer_selo"
BUSCA = "https://api.deezer.com/search/album"


def buscar_fixture(http, url, params=None, extras=None, chamadas=None):
    if chamadas is not None:
        chamadas.append(url)
    if extras and url in extras:
        return extras[url]
    if url == BUSCA:
        assert params == {"q": 'label:"Slacker 85"', "limit": 100}
        return json.loads((FIXTURES / "busca_slacker85.json").read_text())
    if url.startswith("https://api.deezer.com/album/"):
        return json.loads((FIXTURES / f"album_{url.rsplit('/', 1)[1]}.json").read_text())
    raise AssertionError(f"URL inesperada: {url}")


def _selo(nome="Slacker 85"):
    fonte = FonteDeezerSelo(tipo="deezer_selo", selo=nome)
    return Seguido(id="slacker-85", nome="Slacker 85", assunto="musica", fontes=[fonte]), fonte


def _semana(sabado):
    j = janela_da_edicao(sabado, None)
    return Janela(j.inicio_semana, j.fim, j.inicio_semana)


def _coletar(sabado, chamadas=None, fonte=None, **extras):
    seguido, fonte_padrao = _selo()
    buscar = partial(buscar_fixture, extras=extras, chamadas=chamadas)
    return deezer.coletar_selo(
        fonte or fonte_padrao, seguido, _semana(sabado), httpx.Client(), buscar=buscar
    )


def _sabado(mes, dia):
    return datetime(2026, mes, dia, 8, 0, tzinfo=FUSO)


def test_lancamento_da_semana_que_o_musicbrainz_nao_tem():
    [n] = _coletar(_sabado(11, 14))

    assert n.tipo == "lancamento" and n.assunto == "musica" and n.seguido == "slacker-85"
    assert n.titulo == "Gaiser — What The"
    assert n.lancamento.tipo == "single" and n.lancamento.selo == "Slacker 85"
    assert n.lancamento.data == date(2026, 11, 11)
    assert n.chave == "lancamento:what-the:2026-11-11"
    assert n.fonte == "deezer_selo:Slacker 85"
    assert n.url == "https://www.deezer.com/album/1127900541"


def test_creditos_com_varios_artistas():
    [n] = _coletar(_sabado(9, 26))  # (19/09 08:00, 26/09 08:00]
    assert n.titulo == "Ben Sterling, Deep Mariano — Miracles"


def test_so_consulta_os_detalhes_dos_mais_recentes():
    chamadas = []
    _coletar(_sabado(10, 31), chamadas=chamadas)
    assert chamadas[0] == BUSCA and len(chamadas) == 1 + deezer.RECENTES_DO_SELO
    detalhes = [int(u.rsplit("/", 1)[1]) for u in chamadas[1:]]
    assert detalhes == sorted(detalhes, reverse=True) and detalhes[0] == 1127900541


def test_semana_sem_nada():
    assert _coletar(_sabado(10, 24)) == []  # entre "TB-203" (02/10) e "Perfect Stranger" (28/10)


def test_album_de_outro_selo_na_busca_fica_de_fora_e_sufixo_vale():
    def album(id_, selo):
        return {
            "id": id_,
            "title": f"Album {id_}",
            "link": f"https://www.deezer.com/album/{id_}",
            "label": selo,
            "release_date": "2026-10-23",
            "record_type": "ep",
            "contributors": [{"id": 1, "name": "X", "role": "Main"}],
        }

    busca = {"data": [{"id": 1, "title": "Album 1"}, {"id": 2, "title": "Album 2"}]}
    extras = {
        BUSCA: busca,
        "https://api.deezer.com/album/1": album(1, "Diynamic Music"),
        "https://api.deezer.com/album/2": album(2, "Dynamic Records"),
    }
    _, fonte = _selo("Diynamic")
    [n] = _coletar(_sabado(10, 24), fonte=fonte, **extras)
    assert n.lancamento.selo == "Diynamic Music"


def test_erro_da_deezer_vira_erro_da_fonte():
    erro = {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}
    with pytest.raises(ErroDeFonte, match="Quota limit exceeded"):
        _coletar(_sabado(11, 14), **{BUSCA: erro})


def test_ritmo_entre_requisicoes(monkeypatch):
    dormidas = []
    agora = [0.0]
    ritmo = Ritmo(0.1, relogio=lambda: agora[0], dormir=dormidas.append)
    seguido, fonte = _selo()
    deezer.coletar_selo(
        fonte, seguido, _semana(_sabado(11, 14)), httpx.Client(), buscar=buscar_fixture, ritmo=ritmo
    )
    assert dormidas == [0.1] * deezer.RECENTES_DO_SELO  # relógio parado: espera antes de cada uma


def test_com_o_musicbrainz_o_mesmo_lancamento_chega_uma_vez_com_o_link_da_deezer():
    # "TB-203" (Deezer) e "TB‐203" com hífen Unicode (MusicBrainz), ambos em 02/10.
    sabado = _sabado(10, 3)
    da_deezer = _coletar(sabado)
    seguido, _ = _selo()
    fonte_mb = musicbrainz.FonteMusicBrainz(tipo="musicbrainz", selo_mbid=SLACKER)
    do_mb = musicbrainz.coletar(
        fonte_mb,
        seguido,
        _semana(sabado),
        httpx.Client(),
        buscar=buscar_mb,
        ritmo=Ritmo(0),
    )
    assert len(da_deezer) == len(do_mb) == 1

    [n] = deduplicar(da_deezer + do_mb, lambda chaves: set())
    assert n.url == "https://www.deezer.com/album/1072918302" and n.titulo == "TB-203 — TB-203"


def test_selo_entra_no_sabado_pela_edicao(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["musica"],
            "assuntos": {"musica": {"nome": "Música", "edicoes": {"sabado": {"janela": "semana"}}}},
            "seguidos": [
                {
                    "id": "slacker-85",
                    "nome": "Slacker 85",
                    "assunto": "musica",
                    "fontes": [{"tipo": "deezer_selo", "selo": "Slacker 85"}],
                }
            ],
        }
    )

    def coletar(fonte, seguido, janela, http):
        return deezer.coletar_selo(fonte, seguido, janela, http, buscar=buscar_fixture)

    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(
            cfg, estado, http, _sabado(11, 14), dry_run=True, coletores={"deezer_selo": coletar}
        )
    assert r.mensagens[0].texto.endswith(
        '<a href="https://www.deezer.com/album/1127900541">Gaiser — What The</a>'
        " <i>(single · Slacker 85)</i>"
    )


def test_no_yaml_a_deezer_vem_antes_do_musicbrainz_em_todo_selo():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    selos = [s for s in cfg.seguidos if any(f.tipo == "musicbrainz" for f in s.fontes)]
    assert selos
    for s in selos:
        tipos = [f.tipo for f in s.fontes if f.tipo in ("deezer_selo", "musicbrainz")]
        assert tipos == ["deezer_selo", "musicbrainz"], s.id


def _selos_do_yaml():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    return [(s.id, f) for s in cfg.seguidos for f in s.fontes if f.tipo == "deezer_selo"]


@pytest.mark.live
@pytest.mark.parametrize(("seguido", "fonte"), _selos_do_yaml())
def test_ao_vivo_a_busca_do_selo_acha_albuns_dele(seguido, fonte):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        consultar = deezer._consultor(http, deezer.buscar_json, Ritmo(0.1))
        [mais_novo, *_] = sorted(
            deezer._paginas(
                consultar, deezer.BASE + "/search/album", {"q": f'label:"{fonte.selo}"'}
            ),
            key=lambda a: -a["id"],
        )
        detalhes = consultar(f"{deezer.BASE}/album/{mais_novo['id']}", None)
    assert deezer.normalizar(detalhes["label"]).startswith(deezer.normalizar(fonte.selo)), seguido
