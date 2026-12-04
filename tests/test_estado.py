import sqlite3
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from personalnewsletter.estado import MIGRACOES, Estado, NovidadeEntregue, Resto

AMS = ZoneInfo("Europe/Amsterdam")
SEG = datetime(2026, 11, 9, 8, 0, tzinfo=AMS)
TER = SEG + timedelta(days=1)
QUA = TER + timedelta(days=1)


def _nov(chave, assunto="esportes"):
    return NovidadeEntregue(chave=chave, assunto=assunto, tipo="jogo", titulo=f"t {chave}")


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


# --- migração -----------------------------------------------------------------------------


def test_banco_novo_recebe_o_esquema(tmp_path):
    caminho = tmp_path / "sub" / "estado.sqlite"  # cria a pasta
    with Estado(caminho) as e:
        assert e.versao == len(MIGRACOES)

    tabelas = {
        r[0]
        for r in sqlite3.connect(caminho).execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {"edicoes", "novidades_entregues", "saude_fontes"} <= tabelas


def test_migrar_duas_vezes_nao_muda_nada_e_preserva_dados(tmp_path):
    caminho = tmp_path / "estado.sqlite"
    with Estado(caminho) as e:
        e.registrar_entrega("diaria", SEG, TER, [_nov("a")], agora=TER)
        e.migrar()  # 2ª vez na mesma conexão

    with Estado(caminho) as e:  # 3ª vez, ao reabrir
        assert e.versao == len(MIGRACOES)
        assert e.ja_entregues(["a"]) == {"a"}


def test_usa_wal(estado, tmp_path):
    modo = sqlite3.connect(tmp_path / "estado.sqlite").execute("PRAGMA journal_mode").fetchone()
    assert modo[0] == "wal"


# --- Edições ------------------------------------------------------------------------------


def test_sem_edicoes(estado):
    assert estado.ultima_entregue() is None
    assert estado.ultima_edicao() is None


def test_registra_e_consulta_entrega(estado):
    id1 = estado.registrar_entrega("diaria", SEG, TER, [_nov("a"), _nov("b")], agora=TER)
    id2 = estado.registrar_entrega("diaria", TER, QUA, [_nov("c")], agora=QUA)

    ultima = estado.ultima_entregue()
    assert ultima.id == id2 != id1
    assert ultima.janela_inicio == TER and ultima.janela_fim == QUA  # comparável entre fusos
    assert ultima.janela_fim.tzinfo is not None
    assert estado.ja_entregues(["a", "c", "x", "a"]) == {"a", "c"}


def test_falha_nao_move_a_janela(estado):
    estado.registrar_entrega("diaria", SEG, TER, [], agora=TER)
    estado.registrar_falha("diaria", TER, QUA, "ESPN fora do ar", agora=QUA)

    assert estado.ultima_entregue().janela_fim == TER
    falha = estado.ultima_edicao()
    assert falha.status == "falhou" and falha.erro == "ESPN fora do ar"


def test_novidade_repetida_fica_com_a_primeira_edicao(estado):
    id1 = estado.registrar_entrega("diaria", SEG, TER, [_nov("a")], agora=TER)
    estado.registrar_entrega("diaria", TER, QUA, [_nov("a"), _nov("b")], agora=QUA)

    linha = estado._db.execute(
        "SELECT edicao_id FROM novidades_entregues WHERE chave = 'a'"
    ).fetchone()
    assert linha[0] == id1
    assert estado.ja_entregues(["a", "b"]) == {"a", "b"}


def test_erro_no_meio_desfaz_a_edicao_inteira(estado):
    with pytest.raises(AttributeError):
        estado.registrar_entrega("diaria", SEG, TER, [_nov("a"), object()], agora=TER)

    assert estado.ultima_edicao() is None
    assert estado.ja_entregues(["a"]) == set()


def test_ja_entregues_com_muitas_chaves(estado):
    chaves = [f"k{i}" for i in range(1200)]
    estado.registrar_entrega("diaria", SEG, TER, [_nov(c) for c in chaves[::2]], agora=TER)
    assert estado.ja_entregues(chaves) == set(chaves[::2])


def test_datetime_sem_fuso_e_recusado(estado):
    with pytest.raises(ValueError, match="sem fuso"):
        estado.registrar_entrega("diaria", datetime(2026, 11, 9), TER, [], agora=TER)


# --- saúde das Fontes ---------------------------------------------------------------------


def test_saude_conta_falhas_seguidas_e_sucesso_zera(estado):
    t = datetime(2026, 11, 9, 7, 0, tzinfo=UTC)
    estado.registrar_coleta("espn:soccer/all/363", t, erro="timeout")
    assert estado.fontes_falhando() == []  # 1 falha não aparece

    estado.registrar_coleta("espn:soccer/all/363", t + timedelta(days=1), erro="502")
    [falhando] = estado.fontes_falhando()
    assert falhando.fonte == "espn:soccer/all/363"
    assert falhando.falhas_seguidas == 2 and falhando.ultimo_erro == "502"
    assert falhando.ultimo_sucesso is None

    estado.registrar_coleta("espn:soccer/all/363", t + timedelta(days=2))
    saude = estado.saude("espn:soccer/all/363")
    assert saude.falhas_seguidas == 0 and saude.ultimo_erro is None
    assert saude.ultimo_sucesso == t + timedelta(days=2)
    assert estado.fontes_falhando() == []


def test_fonte_desconhecida(estado):
    assert estado.saude("rss:https://x") is None


# --- itens enviados e Feedback ------------------------------------------------------------


def test_itens_numerados_a_partir_de_1_e_feedback_vale_o_ultimo(estado):
    from personalnewsletter.novidade import Novidade

    def nov(chave):
        return Novidade(
            chave=chave,
            tipo="noticia",
            assunto="ai",
            fonte="rss:x",
            quando=SEG,
            titulo=f"t {chave}",
        )

    estado.guardar_itens(50, [nov("a"), nov("b")], SEG)

    assert estado.total_de_itens(50) == 2
    assert estado.item(50, 2).chave == "b"
    assert estado.item(50, 3) is None
    assert estado.item(51, 1) is None

    estado.registrar_feedback(50, 1, "bom", TER)
    estado.registrar_feedback(50, 1, "ruim", QUA)
    estado.registrar_feedback(50, 2, "silenciar", QUA)
    assert estado.reacoes_da_mensagem(50) == {1: "ruim", 2: "silenciar"}


def test_feedback_de_item_inexistente_e_recusado(estado):
    with pytest.raises(sqlite3.IntegrityError):
        estado.registrar_feedback(99, 1, "bom", SEG)


# --- ver o resto --------------------------------------------------------------------------


def test_resto_ligado_a_ultima_mensagem_da_edicao_e_marcado_entregue(estado):
    from personalnewsletter.novidade import Cobertura, Noticia, Novidade

    def nov(chave, **kw):
        return Novidade(
            chave=chave, tipo="noticia", assunto="ai", fonte="rss:x", quando=SEG, titulo=chave, **kw
        )

    estado.guardar_itens(10, [nov("a")], SEG)
    estado.guardar_itens(11, [nov("b")], SEG)
    com_cobertura = nov(
        "o1",
        noticia=Noticia(
            veiculo="A",
            idioma="en",
            cobertura=(Cobertura(chave="o1b", fonte="rss:y", veiculo="B", titulo="o1b"),),
        ),
    )
    edicao_id = estado.registrar_entrega(
        "diaria", SEG, TER, [], TER, omitidas=[com_cobertura, nov("o2")], mensagens=[10, 11]
    )

    assert estado.resto_da_mensagem(10) is None  # não é a última
    assert estado.resto_da_mensagem(99) is None  # nem existe
    assert estado.resto_da_mensagem(11) == Resto(edicao_id, 2, False)
    assert estado.ja_entregues(["o1", "o1b", "o2"]) == set()

    assert estado.marcar_resto_enviado(edicao_id, QUA) is True
    assert estado.resto_da_mensagem(11) == Resto(edicao_id, 2, True)
    assert estado.ja_entregues(["o1", "o1b", "o2"]) == {"o1", "o1b", "o2"}  # e a cobertura
    assert estado.marcar_resto_enviado(edicao_id, QUA) is False  # só uma vez


def test_edicao_sem_omitidas_nao_tem_resto(estado):
    estado.guardar_itens(10, [], SEG)
    estado.registrar_entrega("diaria", SEG, TER, [], TER, mensagens=[10])
    assert estado.resto_da_mensagem(10) is None
