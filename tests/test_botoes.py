from datetime import UTC, datetime

import pytest

from fabionewsletter.bot import Texto, Toque
from fabionewsletter.botoes import (
    SEM_BOTOES,
    SO_BOTOES,
    Botoes,
    teclado_numerado,
    teclado_submenu,
)
from fabionewsletter.estado import Estado
from fabionewsletter.novidade import Novidade
from fabionewsletter.telegram import ErroTelegram

AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=UTC)
MENSAGEM = 700


def _textos(teclado):
    return [[b.texto for b in linha] for linha in teclado]


def _dados(teclado):
    return [[b.dados for b in linha] for linha in teclado]


class FalsoTelegram:
    def __init__(self, erro_ao_trocar=None):
        self.respostas = []  # (toque_id, texto)
        self.teclados = []  # (mensagem_id, teclado)
        self.enviadas = []
        self.erro_ao_trocar = erro_ao_trocar

    def responder_toque(self, toque_id, texto=None):
        self.respostas.append((toque_id, texto))

    def trocar_teclado(self, mensagem_id, teclado):
        if self.erro_ao_trocar:
            raise self.erro_ao_trocar
        self.teclados.append((mensagem_id, teclado))

    def enviar(self, texto, **_):
        self.enviadas.append(texto)
        return [1]


def _novidade(chave, titulo, seguido=None):
    return Novidade(
        chave=chave,
        tipo="jogo",
        assunto="esportes",
        fonte="espn:soccer/eng.1/chelsea",
        quando=AGORA,
        titulo=titulo,
        seguido=seguido,
    )


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        e.guardar_itens(
            MENSAGEM,
            [_novidade("a", "Chelsea 2 × 0 Arsenal", "chelsea"), _novidade("b", "Spurs 99 × 98")],
            AGORA,
        )
        yield e


@pytest.fixture
def tg():
    return FalsoTelegram()


@pytest.fixture
def botoes(tg, estado):
    return Botoes(tg, estado, lambda: AGORA)


def _toque(dados, mensagem_id=MENSAGEM):
    return Toque(id="cq1", dados=dados, mensagem_id=mensagem_id)


# --- teclados -----------------------------------------------------------------------------


def test_teclado_numerado_em_linhas_de_cinco():
    teclado = teclado_numerado(7)
    assert _textos(teclado) == [["1", "2", "3", "4", "5"], ["6", "7"]]
    assert _dados(teclado)[0] == ["n:1", "n:2", "n:3", "n:4", "n:5"]


def test_teclado_sem_itens_e_vazio():
    assert teclado_numerado(0) == []


def test_item_com_feedback_mostra_o_emoji():
    teclado = teclado_numerado(3, {2: "ruim", 3: "silenciar"})
    assert _textos(teclado) == [["1", "2👎", "3🔇"]]
    assert _dados(teclado) == [["n:1", "n:2", "n:3"]]


def test_submenu_do_item():
    teclado = teclado_submenu(3)
    assert _textos(teclado) == [["👍", "👎", "🔇", "↩"]]
    assert _dados(teclado) == [["f:3:u", "f:3:d", "f:3:m", "v"]]


# --- toques -------------------------------------------------------------------------------


def test_tocar_no_numero_abre_o_submenu_e_mostra_o_item(botoes, tg):
    botoes(_toque("n:1"))

    assert tg.respostas == [("cq1", "1. Chelsea 2 × 0 Arsenal")]
    assert tg.teclados == [(MENSAGEM, teclado_submenu(1))]


@pytest.mark.parametrize(
    ("dados", "reacao", "emoji"),
    [("f:2:u", "bom", "👍"), ("f:2:d", "ruim", "👎"), ("f:2:m", "silenciar", "🔇")],
)
def test_reagir_registra_e_volta_aos_numeros_com_a_marca(botoes, tg, estado, dados, reacao, emoji):
    botoes(_toque(dados))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {2: reacao}
    assert tg.respostas == [("cq1", f"{emoji} anotado")]
    assert tg.teclados == [(MENSAGEM, teclado_numerado(2, {2: reacao}))]


def test_mudar_de_ideia_vale_a_ultima_reacao(botoes, tg, estado):
    botoes(_toque("f:1:u"))
    botoes(_toque("f:1:d"))
    botoes(_toque("f:2:m"))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {1: "ruim", 2: "silenciar"}
    assert _textos(tg.teclados[-1][1]) == [["1👎", "2🔇"]]


def test_voltar_nao_registra_nada(botoes, tg, estado):
    botoes(_toque("n:1"))
    botoes(_toque("v"))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {}
    assert tg.teclados[-1] == (MENSAGEM, teclado_numerado(2))


def test_mensagem_de_antes_dos_botoes_avisa_e_nao_mexe(botoes, tg, estado):
    botoes(_toque("n:1", mensagem_id=1))
    botoes(_toque("f:1:u", mensagem_id=1))
    botoes(_toque("n:9"))  # item que não existe

    assert [t for _, t in tg.respostas] == [SEM_BOTOES] * 3
    assert tg.teclados == []
    assert estado.reacoes_da_mensagem(MENSAGEM) == {}


@pytest.mark.parametrize("dados", ["x", "n:abc", "f:1:z", "f:1", "n:1:2"])
def test_toque_malformado_so_tira_o_reloginho(botoes, tg, dados):
    botoes(_toque(dados))

    assert tg.respostas == [("cq1", None)]
    assert tg.teclados == []


def test_tocar_duas_vezes_no_mesmo_botao_nao_quebra(estado):
    tg = FalsoTelegram(
        erro_ao_trocar=ErroTelegram(
            "editMessageReplyMarkup: 400: Bad Request: message is not modified"
        )
    )
    Botoes(tg, estado, lambda: AGORA)(_toque("v"))

    assert tg.respostas == [("cq1", None)]


def test_outro_erro_ao_trocar_o_teclado_sobe(estado):
    tg = FalsoTelegram(
        erro_ao_trocar=ErroTelegram("editMessageReplyMarkup: 400: message to edit not found")
    )
    with pytest.raises(ErroTelegram):
        Botoes(tg, estado, lambda: AGORA)(_toque("v"))


def test_texto_livre_ainda_nao_e_tratado(botoes, tg):
    botoes(Texto(texto="silencia o Chelsea", mensagem_id=3))
    assert tg.enviadas == [SO_BOTOES]
