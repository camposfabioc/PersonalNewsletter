import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from personalnewsletter import edicao, traducao
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.novidade import Noticia, Novidade

AGORA = datetime(2026, 11, 14, 8, 0, tzinfo=FUSO)


def _noticia(titulo, idioma="nl", chave=None):
    return Novidade(
        chave=chave or f"noticia:{titulo}",
        tipo="noticia",
        assunto="eindhoven",
        fonte="rss:ed",
        quando=AGORA - timedelta(hours=2),
        titulo=titulo,
        url=f"https://ed.nl/{len(titulo)}",
        noticia=Noticia(veiculo="ED", idioma=idioma),
    )


class Falso:
    modelo = "falso"

    def __init__(self, erro=None):
        self.chamadas, self.erro = [], erro

    def traduzir(self, titulos):
        self.chamadas.append(list(titulos))
        if self.erro:
            raise self.erro
        return [f"EN: {t}" for t in titulos]


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "e.sqlite") as e:
        yield e


def test_so_holandes_e_traduzido_e_o_cache_evita_repetir(estado):
    nl, en = _noticia("Enorm tekort aan laadpalen"), _noticia("WWII explosives found", "en")
    falso = Falso()
    saida = traducao.traduzir_holandes([nl, en], falso, estado, AGORA)
    assert saida[0].noticia.titulo_traduzido == "EN: Enorm tekort aan laadpalen"
    assert saida[0].titulo == "Enorm tekort aan laadpalen"  # o original continua registrado
    assert saida[1].noticia.titulo_traduzido is None
    assert falso.chamadas == [["Enorm tekort aan laadpalen"]]

    traducao.traduzir_holandes([nl], falso, estado, AGORA)
    assert len(falso.chamadas) == 1  # veio do cache


def test_dry_run_nao_grava_no_cache(estado):
    falso = Falso()
    traducao.traduzir_holandes([_noticia("A")], falso, estado, AGORA, somente_leitura=True)
    traducao.traduzir_holandes([_noticia("A")], falso, estado, AGORA, somente_leitura=True)
    assert len(falso.chamadas) == 2


def _ollama(resposta, status=200):
    def responder(request):
        corpo = json.loads(request.content)
        assert corpo["model"] == "gemma4:e2b" and corpo["keep_alive"] == 0
        assert corpo["format"]["properties"]["en"]["type"] == "array"
        assert "1. Enorm tekort" in corpo["messages"][0]["content"]
        return httpx.Response(status, json={"message": {"content": json.dumps(resposta)}})

    return traducao.Ollama(httpx.Client(transport=httpx.MockTransport(responder)))


def test_ollama_traduz_em_lote():
    t = _ollama({"en": ["Huge shortage of charging points looms in Eindhoven", "GLOW"]})
    assert t.traduzir(["Enorm tekort aan laadpalen dreigt in Eindhoven", "GLOW"]) == [
        "Huge shortage of charging points looms in Eindhoven",
        "GLOW",
    ]


@pytest.mark.parametrize(
    ("resposta", "status", "erro"),
    [
        ({"en": ["só uma"]}, 200, "1 traduções para 2 títulos"),
        ({"outra": []}, 200, "sem a lista"),
        ({"en": []}, 500, "HTTP 500"),
    ],
)
def test_resposta_ruim_vira_erro(resposta, status, erro):
    with pytest.raises(traducao.ErroDeTraducao, match=erro):
        _ollama(resposta, status).traduzir(["Enorm tekort aan laadpalen", "B"])


CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 30},
        "prioridade": ["eindhoven"],
        "assuntos": {
            "eindhoven": {
                "nome": "Eindhoven",
                "edicoes": {"sabado": {"janela": "semana"}},
                "fontes": [{"tipo": "rss", "url": "https://ed.nl/rss", "idioma": "nl"}],
            }
        },
    }
)


def _coletor(fonte, seguido, janela: Janela, http):
    n = _noticia("Enorm tekort aan laadpalen dreigt in Eindhoven")
    return [n.__class__(**{**n.__dict__, "fonte": fonte.chave})]


def test_edicao_mostra_a_traducao_e_registra_o_original(tmp_path):
    class Telegram:
        textos: list = []

        def enviar(self, texto, *, silenciosa=False, teclado=None):
            self.textos.append(texto)
            return [1]

    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        tg = Telegram()
        r = edicao.executar(
            CFG, estado, http, AGORA, mensageiro=tg, coletores={"rss": _coletor}, tradutor=Falso()
        )
        assert "EN: Enorm tekort aan laadpalen dreigt in Eindhoven" in tg.textos[0]
        assert r.falhas == {}
        [registrada] = estado.noticias_entregues_desde(AGORA - timedelta(days=1))
        assert registrada.titulo == "Enorm tekort aan laadpalen dreigt in Eindhoven"


def test_ollama_fora_do_ar_a_edicao_sai_com_o_original(tmp_path):
    erro = traducao.ErroDeTraducao("Ollama em http://localhost:11434: ConnectError")
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(
            CFG,
            estado,
            http,
            AGORA,
            dry_run=True,
            coletores={"rss": _coletor},
            tradutor=Falso(erro),
        )
    assert "Enorm tekort aan laadpalen dreigt in Eindhoven" in r.mensagens[0].texto
    assert "ConnectError" in r.falhas["traducao"]


def test_sem_utc_perdido_no_cache(estado):
    estado.guardar_traducoes("m", {"a": "b"}, datetime(2026, 11, 13, tzinfo=UTC))
    assert estado.traducoes_em_cache("m", ["a", "x"]) == {"a": "b"}
