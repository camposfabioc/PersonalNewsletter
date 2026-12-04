import json

import httpx
import pytest

from personalnewsletter.telegram import (
    LIMITE,
    Botao,
    ErroTelegram,
    Telegram,
    dividir,
    escapar,
)

TOKEN = "123:segredo"


class FalsoTelegram:
    """Responde em sequência com as respostas dadas e guarda o que recebeu."""

    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.chamadas.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        r = self.respostas.pop(0) if self.respostas else _ok(len(self.chamadas))
        if isinstance(r, Exception):
            raise r
        return r


def _ok(message_id=1):
    return httpx.Response(200, json={"ok": True, "result": {"message_id": message_id}})


def _erro(codigo, descricao, **parametros):
    corpo = {"ok": False, "error_code": codigo, "description": descricao}
    if parametros:
        corpo["parameters"] = parametros
    return httpx.Response(codigo, json=corpo)


def _bot(falso, esperas=None):
    cliente = httpx.Client(transport=httpx.MockTransport(falso))
    dormir = esperas.append if esperas is not None else (lambda s: None)
    return Telegram(TOKEN, 42, cliente=cliente, dormir=dormir)


# --- dividir ------------------------------------------------------------------------------


def test_texto_curto_fica_inteiro():
    assert dividir("olá") == ["olá"]
    assert dividir("") == [""]


def test_divide_entre_paragrafos_sem_quebrar_nenhum():
    paragrafos = [f"{i}. " + "x" * 1000 + "\nlink" for i in range(10)]
    partes = dividir("\n\n".join(paragrafos))

    assert all(len(p) <= LIMITE for p in partes)
    assert len(partes) == 3
    assert "\n\n".join(partes) == "\n\n".join(paragrafos)


def test_paragrafo_gigante_e_cortado_entre_linhas():
    linhas = [f"{i:03d} " + "y" * 95 for i in range(100)]  # 100 linhas de 100 caracteres
    partes = dividir("\n".join(linhas))

    assert all(len(p) <= LIMITE for p in partes)
    assert [linha for p in partes for linha in p.split("\n")] == linhas


def test_linha_gigante_e_cortada_no_espaco():
    palavras = ["palavra"] * 1500
    partes = dividir(" ".join(palavras))

    assert all(len(p) <= LIMITE for p in partes)
    assert " ".join(partes).split() == palavras


def test_escapar_html():
    assert escapar("Spurs <3 & Chelsea > 2") == "Spurs &lt;3 &amp; Chelsea &gt; 2"


# --- enviar -------------------------------------------------------------------------------


def test_envia_html_sem_previa_de_links():
    falso = FalsoTelegram(_ok(7))
    assert _bot(falso).enviar("<b>Esportes</b>") == [7]

    metodo, payload = falso.chamadas[0]
    assert metodo == "sendMessage"
    assert payload == {
        "chat_id": 42,
        "text": "<b>Esportes</b>",
        "parse_mode": "HTML",
        "disable_notification": False,
        "link_preview_options": {"is_disabled": True},
    }


def test_mensagem_silenciosa():
    falso = FalsoTelegram()
    _bot(falso).enviar("oi", silenciosa=True)
    assert falso.chamadas[0][1]["disable_notification"] is True


def test_mensagem_longa_so_a_primeira_parte_notifica_e_teclado_vai_na_ultima():
    falso = FalsoTelegram()
    teclado = [[Botao("1", "n:1"), Botao("2", "n:2")]]
    texto = "\n\n".join("z" * 3000 for _ in range(3))

    ids = _bot(falso).enviar(texto, teclado=teclado)

    assert ids == [1, 2, 3]
    payloads = [p for _, p in falso.chamadas]
    assert [p["disable_notification"] for p in payloads] == [False, True, True]
    assert ["reply_markup" in p for p in payloads] == [False, False, True]
    assert payloads[-1]["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "1", "callback_data": "n:1"}, {"text": "2", "callback_data": "n:2"}]
        ]
    }


def test_callback_data_acima_de_64_bytes():
    with pytest.raises(ValueError, match="64 bytes"):
        Botao("x", "é" * 33)


# --- erros e novas tentativas -------------------------------------------------------------


def test_429_espera_o_retry_after_e_tenta_de_novo():
    esperas = []
    falso = FalsoTelegram(_erro(429, "Too Many Requests", retry_after=5), _ok(9))

    assert _bot(falso, esperas).enviar("oi") == [9]
    assert esperas == [5.0]


def test_erro_5xx_e_rede_tentam_de_novo():
    esperas = []
    falso = FalsoTelegram(_erro(502, "Bad Gateway"), httpx.ConnectError("boom"), _ok(3))

    assert _bot(falso, esperas).enviar("oi") == [3]
    assert esperas == [1.0, 2.0]


def test_erro_400_nao_tenta_de_novo():
    falso = FalsoTelegram(_erro(400, "Bad Request: can't parse entities"))

    with pytest.raises(ErroTelegram, match="400: Bad Request: can't parse entities"):
        _bot(falso).enviar("<b>quebrado")
    assert len(falso.chamadas) == 1


def test_desiste_depois_das_tentativas_sem_vazar_o_token():
    req = httpx.Request("POST", f"https://api.telegram.org/bot{TOKEN}/sendMessage")
    falso = FalsoTelegram(*[httpx.ConnectError(f"falhou {req.url}", request=req)] * 3)

    with pytest.raises(ErroTelegram) as exc:
        _bot(falso).enviar("oi")
    assert "após 3 tentativas" in str(exc.value)
    assert "segredo" not in str(exc.value)


def test_do_ambiente_exige_token_e_chat(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    with pytest.raises(ErroTelegram, match="TELEGRAM_BOT_TOKEN"):
        Telegram.do_ambiente()


# --- leitura ------------------------------------------------------------------------------


def test_atualizacoes_pede_so_mensagens_e_toques_com_long_polling():
    falso = FalsoTelegram(httpx.Response(200, json={"ok": True, "result": [{"update_id": 5}]}))

    assert _bot(falso).atualizacoes(5, espera=50) == [{"update_id": 5}]
    assert falso.chamadas == [
        (
            "getUpdates",
            {"offset": 5, "timeout": 50, "allowed_updates": ["message", "callback_query"]},
        )
    ]


def test_long_polling_nao_estoura_o_tempo_limite_do_cliente():
    tempos = []

    def transporte(request):
        tempos.append(request.extensions["timeout"]["read"])
        envio = request.url.path.endswith("sendMessage")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1} if envio else []})

    bot = Telegram(TOKEN, 42, cliente=httpx.Client(transport=httpx.MockTransport(transporte)))
    bot.atualizacoes(0, espera=50)
    bot.enviar("oi")

    assert tempos[0] > 50
    assert tempos[1] == 5.0  # padrão do httpx.Client nos outros métodos


def test_responder_toque():
    falso = FalsoTelegram(httpx.Response(200, json={"ok": True, "result": True}))
    _bot(falso).responder_toque("cq1", "Anotado")
    assert falso.chamadas == [
        ("answerCallbackQuery", {"callback_query_id": "cq1", "text": "Anotado"})
    ]


def test_trocar_teclado():
    falso = FalsoTelegram(httpx.Response(200, json={"ok": True, "result": True}))
    _bot(falso).trocar_teclado(7, [[Botao("👍", "f:1:u"), Botao("↩", "v")]])
    assert falso.chamadas == [
        (
            "editMessageReplyMarkup",
            {
                "chat_id": 42,
                "message_id": 7,
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {"text": "👍", "callback_data": "f:1:u"},
                            {"text": "↩", "callback_data": "v"},
                        ]
                    ]
                },
            },
        )
    ]


def test_editar_texto_com_e_sem_teclado():
    falso = FalsoTelegram(
        httpx.Response(200, json={"ok": True, "result": True}),
        httpx.Response(200, json={"ok": True, "result": True}),
    )
    bot = _bot(falso)
    bot.editar_texto(7, "<b>feito</b>")
    bot.editar_texto(8, "lista", [[Botao("↩ 1", "u:1")]])

    (_, sem), (_, com) = falso.chamadas
    assert sem == {
        "chat_id": 42,
        "message_id": 7,
        "text": "<b>feito</b>",
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }  # sem reply_markup: os botões saem
    assert com["reply_markup"] == {"inline_keyboard": [[{"text": "↩ 1", "callback_data": "u:1"}]]}
