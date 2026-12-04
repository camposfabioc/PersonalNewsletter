import math
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.afinidade import LIMIAR, calcular
from personalnewsletter.config import Config
from personalnewsletter.embeddings import Embeddings, ErroDeEmbedding
from personalnewsletter.estado import Estado, ReacaoAoItem
from personalnewsletter.janela import FUSO
from personalnewsletter.novidade import Noticia, Novidade
from personalnewsletter.orcamento import cortar
from personalnewsletter.preferencias import Preferencias

AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=UTC)


def _angulo(graus):
    return (math.cos(math.radians(graus)), math.sin(math.radians(graus)))


# Vetores de 2 dimensões: a similaridade é o cosseno do ângulo entre eles.
VETORES = {
    "curtido": _angulo(0),
    "igual": _angulo(0),  # similaridade 1,0
    "parecido": _angulo(25),  # 0,906
    "meio": _angulo(40),  # 0,766
    "no_limiar": _angulo(math.degrees(math.acos(LIMIAR))),  # = LIMIAR
    "vizinho": _angulo(60),  # 0,5: abaixo do limiar
    "estranho": _angulo(90),  # 0
}


def _nov(chave, titulo, assunto="ai", tipo="noticia", minutos=0, veiculo="V"):
    return Novidade(
        chave=chave,
        tipo=tipo,
        assunto=assunto,
        fonte="rss:x",
        quando=AGORA - timedelta(minutes=minutos),
        titulo=titulo,
        noticia=Noticia(veiculo=veiculo, idioma="en") if tipo == "noticia" else None,
    )


def _reacao(titulo, sinal, assunto="ai"):
    return ReacaoAoItem(assunto, titulo, sinal)


# --- cálculo ------------------------------------------------------------------------------


def test_parecido_com_um_curtido_sobe_e_com_um_nao_curtido_desce():
    novas = [_nov("a", "parecido")]

    mais = calcular(novas, [_reacao("curtido", +1)], VETORES)
    menos = calcular(novas, [_reacao("curtido", -1)], VETORES)

    assert mais["a"] == pytest.approx((math.cos(math.radians(25)) - LIMIAR) / (1 - LIMIAR))
    assert menos["a"] == -mais["a"]


def test_so_vale_acima_do_limiar_e_cresce_com_a_similaridade():
    novas = [_nov("igual", "igual"), _nov("lim", "no_limiar"), _nov("viz", "vizinho")]
    a = calcular(novas, [_reacao("curtido", +1)], VETORES)

    assert a["igual"] == pytest.approx(1.0)
    assert "lim" not in a  # exatamente no limiar: zero
    assert "viz" not in a  # abaixo dele: zero


def test_reacoes_parecidas_se_acumulam_ate_o_limite():
    novas = [_nov("a", "meio")]
    uma = calcular(novas, [_reacao("curtido", -1)], VETORES)["a"]
    tres = calcular(novas, [_reacao("curtido", -1)] * 3, VETORES)["a"]
    muitas = calcular(novas, [_reacao("curtido", -1)] * 10, VETORES)["a"]

    assert -0.3 < uma < 0  # uma reação parecida só empurra um pouco
    assert tres == pytest.approx(3 * uma)
    assert muitas == -1.0  # o limite


def test_curtida_e_nao_curtida_igualmente_parecidas_se_anulam_e_a_mais_forte_ganha():
    novas = [_nov("a", "igual")]  # idêntica ao "curtido", mais longe do "meio"

    assert calcular(novas, [_reacao("curtido", +1), _reacao("igual", -1)], VETORES) == {}
    liquido = calcular(novas, [_reacao("curtido", +1), _reacao("meio", -1)], VETORES)["a"]
    assert 0 < liquido < 1


def test_so_conta_reacao_do_mesmo_assunto():
    novas = [_nov("a", "parecido", assunto="espaco")]
    assert calcular(novas, [_reacao("curtido", -1, assunto="ai")], VETORES) == {}


def test_assunto_sem_agrupamento_e_outros_tipos_ficam_de_fora():
    novas = [
        _nov("milhas", "parecido", assunto="milhas"),
        _nov("jogo", "parecido", tipo="jogo"),
    ]
    reacoes = [_reacao("curtido", -1, assunto="milhas"), _reacao("curtido", -1)]

    assert calcular(novas, reacoes, VETORES, sem=frozenset({"milhas"})) == {}


# --- no ranking ---------------------------------------------------------------------------

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["ai"],
        "assuntos": {"ai": {"nome": "AI", "edicoes": {"diaria": {"teto": 1}}}},
        "seguidos": [],
    }
)


def test_parecida_com_um_nao_curtido_cai_no_ranking():
    parecida = _nov("p", "parecido", minutos=0)  # a mais recente: ganharia no empate
    outra = _nov("o", "estranho", minutos=60)
    afinidades = calcular([parecida, outra], [_reacao("curtido", -1)], VETORES)

    sem = cortar([parecida, outra], CFG, "diaria")
    com = cortar([parecida, outra], CFG, "diaria", Preferencias(afinidades=afinidades))

    assert [n.chave for n in sem.escolhidas] == ["p"]
    assert [n.chave for n in com.escolhidas] == ["o"]
    assert [n.chave for n in com.omitidas] == ["p"]


def test_parecida_com_um_curtido_sobe_no_ranking():
    parecida = _nov("p", "parecido", minutos=60)
    outra = _nov("o", "estranho", minutos=0)
    afinidades = calcular([parecida, outra], [_reacao("curtido", +1)], VETORES)

    com = cortar([parecida, outra], CFG, "diaria", Preferencias(afinidades=afinidades))
    assert [n.chave for n in com.escolhidas] == ["p"]


def test_afinidade_nao_vence_uma_historia_com_mais_veiculos():
    de_dois = _nov("d", "estranho")
    cobertura = Noticia(veiculo="A", idioma="en", cobertura=_cobertura("B"))
    de_dois = Novidade(**{**de_dois.__dict__, "noticia": cobertura})
    parecida_curtida = _nov("p", "parecido")
    afinidades = {"p": 0.5}  # uma curtida parecida típica

    corte = cortar([parecida_curtida, de_dois], CFG, "diaria", Preferencias(afinidades=afinidades))
    assert [n.chave for n in corte.escolhidas] == ["d"]


def _cobertura(veiculo):
    from personalnewsletter.novidade import Cobertura

    return (Cobertura(chave="c", fonte="rss:y", veiculo=veiculo, titulo="t"),)


# --- Estado -------------------------------------------------------------------------------


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


def test_reacoes_a_noticias_so_as_ultimas_de_noticias_dentro_da_janela(estado):
    estado.guardar_itens(
        5,
        [_nov("a", "t a"), _nov("b", "t b"), _nov("c", "t c", tipo="jogo"), _nov("d", "t d")],
        AGORA,
    )
    estado.registrar_feedback(5, 1, "ruim", AGORA)
    estado.registrar_feedback(5, 1, "bom", AGORA)  # mudou de ideia
    estado.registrar_feedback(5, 2, "silenciar", AGORA)  # não é voto
    estado.registrar_feedback(5, 3, "bom", AGORA)  # jogo, não notícia
    estado.registrar_feedback(5, 4, "ruim", AGORA - timedelta(days=90))  # velha

    r = estado.reacoes_a_noticias(AGORA - timedelta(days=60))

    assert r == [ReacaoAoItem("ai", "t a", +1)]


# --- na Edição ----------------------------------------------------------------------------

QUI = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)


class CalculadorFalso:
    modelo = "falso:2"

    def __init__(self, falhar=False):
        self.falhar, self.pedidos = falhar, []

    def calcular(self, textos):
        self.pedidos.append(list(textos))
        if self.falhar:
            raise ErroDeEmbedding("Ollama fora do ar")
        return [VETORES["curtido"] if "parecido" in t else VETORES["estranho"] for t in textos]


class FalsoTelegram:
    def __init__(self):
        self.enviadas = []

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        self.enviadas.append(texto)
        return [1]


def _coletores():
    titulos = {"https://a": "estranho: história qualquer", "https://b": "parecido: outra história"}

    def coletar(fonte, seguido, janela, http):
        return [
            Novidade(
                chave=f"noticia:{url}",
                tipo="noticia",
                assunto="ai",
                fonte=fonte.chave,
                # a "parecido" é mais recente: sem Feedback, ela venceria o teto de 1
                quando=QUI - timedelta(hours=1 if "b" in url else 2),
                titulo=titulo,
                url=url,
                noticia=Noticia(veiculo=url[-1].upper(), idioma="en"),
            )
            for url, titulo in titulos.items()
        ]

    return {"rss": coletar}


CFG_EDICAO = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["ai"],
        "assuntos": {
            "ai": {
                "nome": "AI",
                "edicoes": {"diaria": {"teto": 1}},
                "fontes": [{"tipo": "rss", "url": "https://feed", "nome": "Feed"}],
            }
        },
    }
)


def _executar(estado, calculador, **kw):
    with httpx.Client() as http:
        return edicao.executar(
            CFG_EDICAO,
            estado,
            http,
            QUI,
            coletores=_coletores(),
            embeddings=Embeddings(calculador, estado),
            **kw,
        )


def _curtir_antes(estado, reacao):
    estado.guardar_itens(50, [_nov("velha", "parecido: uma que já veio")], QUI - timedelta(days=1))
    estado.registrar_feedback(50, 1, reacao, QUI - timedelta(days=1))


def test_edicao_sem_feedback_nao_chama_o_ollama_por_causa_da_afinidade(estado):
    calc = CalculadorFalso()
    r = _executar(estado, calc, dry_run=True)

    assert r.mensagens[0].novidades[0].titulo.startswith("parecido")  # a mais recente
    # com só uma notícia candidata por veículo, o agrupamento já pede os vetores; nenhum pedido
    # a mais por afinidade (a dos títulos do Feedback)
    assert all("uma que já veio" not in t for pedido in calc.pedidos for t in pedido)


def test_edicao_rebaixa_o_parecido_com_um_nao_curtido(estado):
    _curtir_antes(estado, "ruim")

    r = _executar(estado, CalculadorFalso(), dry_run=True)

    [msg] = r.mensagens
    assert [n.titulo.split(":")[0] for n in msg.novidades] == ["estranho"]
    assert [n.titulo.split(":")[0] for n in r.omitidas] == ["parecido"]


def test_edicao_sobe_o_parecido_com_um_curtido(estado):
    _curtir_antes(estado, "bom")

    r = _executar(estado, CalculadorFalso(), dry_run=True)

    assert r.mensagens[0].novidades[0].titulo.startswith("parecido")


def test_ollama_fora_do_ar_sai_sem_afinidade_e_registra_a_falha(estado):
    _curtir_antes(estado, "ruim")

    r = _executar(estado, CalculadorFalso(falhar=True), mensageiro=FalsoTelegram())

    assert r.enviada
    assert r.falhas["embeddings"] == "Ollama fora do ar"
