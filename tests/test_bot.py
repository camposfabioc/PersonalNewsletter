import httpx
import pytest

from personalnewsletter.bot import Bot, Texto, Toque, evento, tratador_padrao
from personalnewsletter.estado import Estado
from personalnewsletter.telegram import ErroTelegram

LEITOR = "42"


class FalsoTelegram:
    """Guarda os updates como o servidor: devolve os de update_id >= offset."""

    chat_id = LEITOR

    def __init__(self, *updates, erros=()):
        self.updates = list(updates)
        self.erros = list(erros)
        self.offsets = []
        self.toques_respondidos = []
        self.enviadas = []

    def atualizacoes(self, offset, espera=0):
        self.offsets.append(offset)
        if self.erros:
            raise self.erros.pop(0)
        return [u for u in self.updates if u["update_id"] >= offset]

    def responder_toque(self, toque_id, texto=None):
        self.toques_respondidos.append(toque_id)

    def enviar(self, texto, **_):
        self.enviadas.append(texto)
        return [1]


def _texto(update_id, texto="oi", chat=LEITOR):
    return {
        "update_id": update_id,
        "message": {"message_id": update_id * 10, "chat": {"id": int(chat)}, "text": texto},
    }


def _toque(update_id, dados="n:1", chat=LEITOR):
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cq{update_id}",
            "from": {"id": int(chat)},
            "message": {"message_id": 7, "chat": {"id": int(chat)}},
            "data": dados,
        },
    }


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


# --- evento -------------------------------------------------------------------------------


def test_evento_de_toque_e_de_texto():
    assert evento(_toque(1, "n:3"), LEITOR) == Toque(id="cq1", dados="n:3", mensagem_id=7)
    assert evento(_texto(2, "silencia o Paulistão"), LEITOR) == Texto(
        texto="silencia o Paulistão", mensagem_id=20
    )


def test_evento_de_outro_chat_e_descartado():
    assert evento(_toque(1, chat="99"), LEITOR) is None
    assert evento(_texto(2, chat="99"), LEITOR) is None


def test_evento_sem_texto_ou_de_outro_tipo_e_descartado():
    figurinha = {"update_id": 1, "message": {"message_id": 1, "chat": {"id": 42}, "sticker": {}}}
    assert evento(figurinha, LEITOR) is None
    assert evento({"update_id": 2, "edited_message": {}}, LEITOR) is None


# --- passada ------------------------------------------------------------------------------


def test_cada_update_e_tratado_uma_vez_so(estado):
    falso = FalsoTelegram(_toque(100), _texto(101))
    vistos = []
    bot = Bot(falso, estado, vistos.append)

    assert bot.passada() == 2
    assert bot.passada() == 0

    assert [type(e) for e in vistos] == [Toque, Texto]
    assert falso.offsets == [0, 102]


def test_offset_sobrevive_a_reinicio(tmp_path):
    caminho = tmp_path / "estado.sqlite"
    falso = FalsoTelegram(_toque(100), _toque(101))
    with Estado(caminho) as e:
        Bot(falso, e, lambda _: None).passada()

    falso.updates.append(_toque(102))
    vistos = []
    with Estado(caminho) as e:
        Bot(falso, e, vistos.append).passada()

    assert [v.id for v in vistos] == ["cq102"]
    assert falso.offsets[-1] == 102


def test_update_de_estranho_avanca_o_offset_sem_ser_tratado(estado):
    falso = FalsoTelegram(_texto(5, chat="99"), _texto(6))
    vistos = []

    assert Bot(falso, estado, vistos.append).passada() == 1
    assert [v.mensagem_id for v in vistos] == [60]
    assert estado.offset_do_bot() == 7


def test_falha_ao_tratar_nao_trava_a_fila(estado):
    falso = FalsoTelegram(_toque(1, "quebra"), _toque(2, "ok"))
    vistos = []

    def tratar(e):
        if e.dados == "quebra":
            raise RuntimeError("boom")
        vistos.append(e.dados)

    bot = Bot(falso, estado, tratar)
    assert bot.passada() == 2
    assert vistos == ["ok"]
    assert bot.passada() == 0  # o que falhou não volta


def test_tratador_padrao_responde_toque_e_texto():
    falso = FalsoTelegram()
    tratar = tratador_padrao(falso)

    tratar(Toque(id="cq1", dados="n:1", mensagem_id=7))
    tratar(Texto(texto="oi", mensagem_id=3))

    assert falso.toques_respondidos == ["cq1"]
    assert falso.enviadas == ["Por enquanto só entendo os botões."]


# --- escutar ------------------------------------------------------------------------------


def test_escutar_sobrevive_a_erros_do_telegram_e_da_rede(estado):
    falso = FalsoTelegram(
        _toque(1), erros=[ErroTelegram("409: Conflict"), httpx.ConnectError("caiu")]
    )
    vistos, esperas = [], []
    bot = Bot(falso, estado, vistos.append, dormir=esperas.append)

    bot.escutar(espera=0, voltas=3)

    assert len(esperas) == 2
    assert [v.id for v in vistos] == ["cq1"]
