import json
import math
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from personalnewsletter.embeddings import (
    PREFIXO,
    RETENCAO,
    Embeddings,
    ErroDeEmbedding,
    Ollama,
    similaridade,
)
from personalnewsletter.estado import Estado

AGORA = datetime(2026, 11, 12, 7, 0, tzinfo=UTC)


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "e.sqlite") as e:
        yield e


class Falso:
    """Calculador falso: vetor determinístico por texto e registro de cada chamada."""

    modelo = "falso:1"

    def __init__(self):
        self.chamadas = []

    def calcular(self, textos):
        self.chamadas.append(list(textos))
        return [(float(len(t)), 1.0, 0.5) for t in textos]


# --- cliente do Ollama --------------------------------------------------------------------


def _ollama(responder):
    pedidos = []

    def transporte(request):
        pedidos.append(request)
        return responder(request)

    return Ollama(
        httpx.Client(transport=httpx.MockTransport(transporte)), url="http://pi:11434/"
    ), pedidos


def test_ollama_pede_o_modelo_e_descarrega_da_ram_na_hora():
    cliente, pedidos = _ollama(
        lambda r: httpx.Response(200, json={"embeddings": [[0.6, 0.8], [1.0, 0.0]]})
    )

    vetores = cliente.calcular(["a", "b"])

    assert vetores == [(0.6, 0.8), (1.0, 0.0)]
    [pedido] = pedidos
    assert str(pedido.url) == "http://pi:11434/api/embed"
    corpo = json.loads(pedido.content)
    assert corpo == {"model": cliente.modelo, "input": ["a", "b"], "keep_alive": 0}


@pytest.mark.parametrize(
    ("resposta", "erro"),
    [
        (httpx.Response(500, text="model not found"), "HTTP 500: model not found"),
        (httpx.Response(200, json={"oi": 1}), "sem `embeddings`"),
        (httpx.Response(200, json={"embeddings": [[1.0]]}), "1 vetores para 2 textos"),
        (httpx.Response(200, json={"embeddings": [[1.0], [1.0, 2.0]]}), "dimensões diferentes"),
    ],
)
def test_resposta_ruim_do_ollama_vira_erro_claro(resposta, erro):
    cliente, _ = _ollama(lambda r: resposta)
    with pytest.raises(ErroDeEmbedding, match=erro):
        cliente.calcular(["a", "b"])


def test_ollama_fora_do_ar():
    def recusar(request):
        raise httpx.ConnectError("recusado")

    cliente, _ = _ollama(recusar)
    with pytest.raises(ErroDeEmbedding, match="inacessível"):
        cliente.calcular(["a"])


def test_lista_vazia_nem_chama_o_ollama():
    cliente, pedidos = _ollama(lambda r: httpx.Response(500))
    assert cliente.calcular([]) == []
    assert pedidos == []


# --- cache --------------------------------------------------------------------------------


def test_cada_texto_e_calculado_uma_vez_com_o_prefixo_de_tarefa(estado):
    falso = Falso()
    emb = Embeddings(falso, estado)

    primeiro = emb.vetores(["lua", "milhas", "lua"], AGORA)
    segundo = emb.vetores(["milhas", "marte"], AGORA + timedelta(hours=1))

    assert falso.chamadas == [[PREFIXO + "lua", PREFIXO + "milhas"], [PREFIXO + "marte"]]
    assert primeiro[0] == primeiro[2]  # mesma ordem dos textos, repetido incluso
    assert segundo[0] == primeiro[1]  # "milhas" veio do cache


def test_calcula_em_lotes(estado):
    falso = Falso()
    Embeddings(falso, estado, lote=2).vetores(["a", "b", "c", "d", "e"], AGORA)
    assert [len(c) for c in falso.chamadas] == [2, 2, 1]


def test_cache_e_por_modelo(estado):
    a, b = Falso(), Falso()
    b.modelo = "outro:2"
    Embeddings(a, estado).vetores(["lua"], AGORA)
    Embeddings(b, estado).vetores(["lua"], AGORA)
    assert len(b.chamadas) == 1


def test_vetor_do_cache_e_igual_ao_recem_calculado(estado):
    # O cache guarda float32; o recém-calculado passa pela mesma conversão, para a mesma
    # notícia não dar similaridade diferente dependendo de vir do cache ou não.
    class Quebrado(Falso):
        def calcular(self, textos):
            return [(0.1, 0.2, 0.3) for _ in textos]

    emb = Embeddings(Quebrado(), estado)
    novo = emb.vetores(["x"], AGORA)
    do_cache = emb.vetores(["x"], AGORA)
    assert novo == do_cache
    assert novo[0] != (0.1, 0.2, 0.3)  # 0.1 não existe em float32


def test_retencao_apaga_so_o_que_ficou_sem_uso(estado):
    falso = Falso()
    emb = Embeddings(falso, estado)
    emb.vetores(["velho", "usado"], AGORA - timedelta(days=40))
    emb.vetores(["usado"], AGORA)  # usar de novo renova

    assert estado.apagar_embeddings(AGORA - RETENCAO) == 1
    emb.vetores(["velho", "usado"], AGORA)
    assert falso.chamadas[-1] == [PREFIXO + "velho"]


# --- similaridade -------------------------------------------------------------------------


def test_similaridade():
    assert similaridade((1.0, 0.0), (2.0, 0.0)) == pytest.approx(1.0)
    assert similaridade((1.0, 0.0), (0.0, 3.0)) == pytest.approx(0.0)
    assert similaridade((1.0, 1.0), (1.0, 0.0)) == pytest.approx(math.sqrt(2) / 2)
    assert similaridade((0.0, 0.0), (1.0, 0.0)) == 0.0


# --- ao vivo (só onde há Ollama com o modelo: o Pi) ---------------------------------------


@pytest.mark.live
def test_ao_vivo_mesma_historia_e_mais_parecida_que_assunto_diferente():
    with httpx.Client() as http:
        ollama = Ollama.do_ambiente(http)
        try:
            lua1, lua2, milhas = ollama.calcular(
                [
                    PREFIXO + "NASA unveils $10 billion in moon base contracts",
                    PREFIXO + "NASA's Moon Base plan gains a PROMISE",
                    PREFIXO + "Smiles oferece até 375% de bônus na compra de milhas",
                ]
            )
        except ErroDeEmbedding as e:
            pytest.skip(f"sem Ollama com {ollama.modelo} em {os.environ.get('OLLAMA_URL')}: {e}")
    assert similaridade(lua1, lua2) > similaridade(lua1, milhas) + 0.2
