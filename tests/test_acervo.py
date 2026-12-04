import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from personalnewsletter import acervo
from personalnewsletter.estado import MIGRACOES, Estado
from personalnewsletter.novidade import Jogo, Noticia, Novidade, de_dict, para_dict

AGORA = datetime(2026, 11, 12, 7, 0, tzinfo=UTC)


def _noticia(chave="noticia:x", fonte="rss:a", quando=AGORA - timedelta(hours=3), titulo="X"):
    return Novidade(
        chave=chave,
        tipo="noticia",
        assunto="ai",
        fonte=fonte,
        quando=quando,
        titulo=titulo,
        url="https://x.com/a",
        noticia=Noticia(veiculo="X", idioma="en", resumo="r", tags=("AI", "Google")),
    )


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "e.sqlite") as e:
        yield e


# --- momento ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("publicado_ha", "esperado"),
    [
        (timedelta(hours=3), "visto"),  # normal: conta de quando a coleta viu
        (timedelta(days=2), "visto"),  # atraso no limite tolerado (feed por scraping)
        (timedelta(days=2, seconds=1), "publicado"),  # histórico do feed: não volta à tona
        (timedelta(days=9), "publicado"),
        (-timedelta(hours=5), "publicado"),  # data no futuro: espera a hora dela
    ],
)
def test_momento(publicado_ha, esperado):
    quando = AGORA - publicado_ha
    assert acervo.momento(quando, AGORA) == (AGORA if esperado == "visto" else quando)


# --- gravação -----------------------------------------------------------------------------


def _conhecer_a_fonte(estado, fonte="rss:a"):
    """Uma coleta antiga da Fonte: as próximas já não são a primeira."""
    antiga = _noticia(chave="noticia:antiga", fonte=fonte, quando=AGORA - timedelta(days=10))
    estado.guardar_candidatas([antiga], AGORA - timedelta(days=10), acervo.momento)


def test_primeira_coleta_de_uma_fonte_usa_a_data_de_publicacao(estado):
    n = _noticia(quando=AGORA - timedelta(hours=30))  # dentro do atraso tolerado
    estado.guardar_candidatas([n], AGORA, acervo.momento)
    [(_, momento)] = estado.candidatas(AGORA - timedelta(days=2), AGORA)
    assert momento == n.quando  # feed novo: o histórico não entra todo de uma vez

    outra = _noticia(chave="noticia:y", quando=AGORA - timedelta(hours=30))
    estado.guardar_candidatas([outra], AGORA + timedelta(hours=3), acervo.momento)
    assert estado.momentos([("noticia:y", "rss:a")]) == {
        ("noticia:y", "rss:a"): AGORA + timedelta(hours=3)  # fonte conhecida: conta de quando viu
    }


def test_mesma_candidata_coletada_duas_vezes_fica_uma_com_o_momento_da_primeira(estado):
    _conhecer_a_fonte(estado)
    n = _noticia()
    assert estado.guardar_candidatas([n], AGORA, acervo.momento) == 1

    corrigida = replace(n, titulo="X (corrigido)")
    assert estado.guardar_candidatas([corrigida], AGORA + timedelta(hours=3), acervo.momento) == 0

    [(lida, momento)] = estado.candidatas(AGORA - timedelta(days=1), AGORA + timedelta(days=1))
    assert lida.titulo == "X (corrigido)"  # conteúdo da coleta mais recente
    assert momento == AGORA  # momento da primeira: não pula para a janela seguinte


def test_mesma_chave_de_duas_fontes_fica_nas_duas(estado):
    a, b = _noticia(fonte="rss:a"), _noticia(fonte="rss:b")
    assert estado.guardar_candidatas([a, b], AGORA, acervo.momento) == 2
    assert len(estado.candidatas(AGORA - timedelta(days=1), AGORA)) == 2
    assert estado.fontes_no_acervo(["rss:a", "rss:b", "rss:c"]) == {"rss:a", "rss:b"}


def test_leitura_usa_o_intervalo_semiaberto_do_momento(estado):
    _conhecer_a_fonte(estado)
    estado.guardar_candidatas([_noticia()], AGORA, acervo.momento)
    assert estado.candidatas(AGORA, AGORA + timedelta(hours=1)) == []  # (desde, ...]
    assert len(estado.candidatas(AGORA - timedelta(seconds=1), AGORA)) == 1  # [..., ate]


def test_retencao_apaga_so_o_que_ficou_para_tras(estado):
    velha = _noticia(chave="noticia:velha", quando=AGORA - timedelta(days=20))
    estado.guardar_candidatas([velha], AGORA - timedelta(days=20), acervo.momento)
    estado.guardar_candidatas([_noticia()], AGORA, acervo.momento)

    assert estado.apagar_candidatas(AGORA - acervo.RETENCAO) == 1
    [(n, _)] = estado.candidatas(AGORA - timedelta(days=30), AGORA)
    assert n.chave == "noticia:x"


def test_momentos_ja_gravados(estado):
    _conhecer_a_fonte(estado)
    estado.guardar_candidatas([_noticia()], AGORA, acervo.momento)
    assert estado.momentos([("noticia:x", "rss:a"), ("noticia:y", "rss:a")]) == {
        ("noticia:x", "rss:a"): AGORA
    }


# --- serialização -------------------------------------------------------------------------


def test_novidade_vai_e_volta_do_json():
    noticia = _noticia()
    jogo = Novidade(
        chave="jogo:1",
        tipo="jogo",
        assunto="esportes",
        fonte="espn:x",
        quando=AGORA,
        titulo="A 1 × 1 B (pên. 6–5)",
        seguido="chelsea",
        jogo=Jogo(
            evento_id="1",
            liga="eng.1",
            competicao="EPL",
            inicio=AGORA,
            horario_definido=True,
            mandante="A",
            visitante="B",
            mandante_id="1",
            visitante_id="2",
            encerrado=True,
            placar_mandante=1,
            placar_visitante=1,
            penaltis=(6, 5),
        ),
    )
    for n in (noticia, jogo):
        assert de_dict(para_dict(n)) == n


# --- migração de um banco que já existe (o do Pi está na versão 1) -------------------------


def test_banco_na_versao_1_ganha_as_tabelas_novas_sem_perder_nada(tmp_path):
    caminho = tmp_path / "pi.sqlite"
    db = sqlite3.connect(caminho)
    db.executescript(MIGRACOES[0])  # o banco do Pi hoje: só a primeira migração
    db.execute(
        "INSERT INTO saude_fontes (fonte, ultima_execucao) VALUES ('espn:x', ?)",
        (AGORA.isoformat(),),
    )
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()

    with Estado(caminho) as e:
        assert e.versao == len(MIGRACOES)
        assert e.saude("espn:x") is not None
        assert e.guardar_candidatas([_noticia()], AGORA, acervo.momento) == 1
