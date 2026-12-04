import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from personalnewsletter import acervo, edicao
from personalnewsletter.agrupamento import (
    LIMIAR,
    Entregue,
    Raridade,
    agrupar,
    mesma_historia,
)
from personalnewsletter.config import Config
from personalnewsletter.embeddings import PREFIXO, Embeddings, ErroDeEmbedding
from personalnewsletter.estado import Estado
from personalnewsletter.janela import FUSO
from personalnewsletter.novidade import Noticia, Novidade

CALIBRACAO = json.loads(
    (Path(__file__).parent / "fixtures" / "agrupamento" / "pares.json").read_text()
)


# --- calibração com 40 pares reais rotulados ----------------------------------------------


def test_calibracao_usa_o_prompt_atual():
    # Vetores calculados com outro prompt não servem para julgar o limiar.
    assert CALIBRACAO["prefixo"] == PREFIXO


def test_nenhum_par_de_historias_diferentes_e_agrupado_e_a_maioria_das_iguais_e():
    raridade = Raridade(CALIBRACAO["corpus"])
    v = {t: tuple(x) for t, x in CALIBRACAO["vetores"].items()}
    juntou = {
        (p["a"], p["b"]): mesma_historia(p["a"], p["b"], v[p["a"]], v[p["b"]], raridade)
        for p in CALIBRACAO["pares"]
    }
    rotulo = {(p["a"], p["b"]): p["rotulo"] for p in CALIBRACAO["pares"]}

    falsos = [par for par, j in juntou.items() if j and rotulo[par] == "D"]
    perdidos = [par for par, j in juntou.items() if not j and rotulo[par] == "S"]
    assert not falsos, f"histórias diferentes agrupadas: {falsos}"
    # Precisão antes de cobertura: 6 dos 22 pares iguais ficam separados (repetem, não somem).
    assert len(perdidos) <= 6, "\n".join(f"{a}  ×  {b}" for a, b in perdidos)


def test_raridade_pesa_nomes_proprios_e_nao_palavras_comuns():
    corpus = [f"Nintendo Switch 2 item {i}" for i in range(20)] + ["Romancing SaGa 3 remake"]
    r = Raridade(corpus)
    assert r.peso("romancing") > r.peso("nintendo")
    # mesma estrutura; muda só a raridade do que é comum aos dois títulos
    assert r.em_comum("Romancing SaGa 3 news", "Romancing SaGa 3 update") > r.em_comum(
        "Nintendo Switch 2 news", "Nintendo Switch 2 update"
    )


# --- agrupar --------------------------------------------------------------------------------

AGORA = datetime(2026, 11, 14, 7, 0, tzinfo=UTC)


def _n(titulo, fonte, veiculo, assunto="games", tipo="noticia"):
    return Novidade(
        chave=f"noticia:{veiculo}/{titulo}",
        tipo=tipo,
        assunto=assunto,
        fonte=fonte,
        quando=AGORA - timedelta(hours=len(titulo) % 7),
        titulo=titulo,
        url=f"https://{veiculo}/{len(titulo)}",
        noticia=Noticia(veiculo=veiculo, idioma="en") if tipo == "noticia" else None,
    )


# Vetores feitos à mão: mesmo eixo = mesma história.
EIXO = {"bf": (1.0, 0.0, 0.0), "ps5": (0.0, 1.0, 0.0), "outro": (0.0, 0.0, 1.0)}
BF_GEMATSU = _n("Nintendo announces Black Friday deals", "rss:gematsu", "Gematsu")
BF_NL = _n("Nintendo Reveals Switch 2 Black Friday Deals", "rss:nl", "Nintendo Life")
BF_VGC = _n("Nintendo's Black Friday deals include Switch 2", "rss:vgc", "VGC")
PS5 = _n("PS5 crosses 100 million", "rss:nl", "Push Square")
AI_BF = _n("Nintendo announces Black Friday deals", "rss:ai", "Ars", assunto="ai")
VETORES = {
    BF_GEMATSU.titulo: EIXO["bf"],
    BF_NL.titulo: EIXO["bf"],
    BF_VGC.titulo: EIXO["bf"],
    PS5.titulo: EIXO["ps5"],
    "Uma notícia já entregue sobre o PS5": EIXO["ps5"],
}
ORDEM = {"rss:gematsu": 2, "rss:nl": 1, "rss:vgc": 0, "rss:ai": 3}


def _agrupar(novidades, **kw):
    kw.setdefault("ordem_das_fontes", ORDEM)
    return agrupar(novidades, VETORES, Raridade([]), **kw)


def test_mesma_historia_vira_uma_linha_com_o_link_da_fonte_que_vem_primeiro():
    [bf, ps5] = _agrupar([BF_GEMATSU, PS5, BF_NL, BF_VGC])

    assert bf.fonte == "rss:vgc"  # VGC vem primeiro no YAML
    assert bf.noticia.importancia == 3
    assert {c.veiculo for c in bf.noticia.cobertura} == {"Gematsu", "Nintendo Life"}
    assert ps5 is PS5  # sozinha, intacta


def test_grupo_sai_na_posicao_do_primeiro_membro_e_o_resto_passa_intacto():
    jogo = _n("Chelsea 2 × 0 Arsenal", "espn:x", "ESPN", assunto="esportes", tipo="jogo")
    saida = _agrupar([jogo, PS5, BF_NL, BF_GEMATSU])
    assert [n.titulo for n in saida] == [jogo.titulo, PS5.titulo, BF_NL.titulo]


def test_assuntos_diferentes_nunca_se_juntam():
    VETORES[AI_BF.titulo] = EIXO["bf"]
    saida = _agrupar([BF_GEMATSU, AI_BF])
    assert len(saida) == 2


def test_assunto_sem_agrupamento_fica_como_esta():
    saida = _agrupar([BF_GEMATSU, BF_NL], sem_agrupamento=frozenset({"games"}))
    assert saida == [BF_GEMATSU, BF_NL]


def test_historia_ja_entregue_na_semana_nao_volta_por_outro_link():
    entregue = Entregue("games", "Uma notícia já entregue sobre o PS5")
    assert _agrupar([PS5, BF_NL], entregues=[entregue]) == [BF_NL]
    # em outro Assunto, a entrega não conta
    assert _agrupar([PS5], entregues=[Entregue("ai", entregue.titulo)]) == [PS5]


def test_limiar_documentado():
    assert 0.79 < LIMIAR <= 0.85


# --- na Edição ----------------------------------------------------------------------------

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["games"],
        "assuntos": {
            "games": {
                "nome": "Games",
                "edicoes": {"diaria": None},
                "fontes": [
                    {"tipo": "rss", "url": "https://vgc/feed", "nome": "VGC"},
                    {"tipo": "rss", "url": "https://nl/feed", "nome": "Nintendo Life"},
                ],
            }
        },
        "seguidos": [],
    }
)
QUI = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)


class CalculadorFalso:
    modelo = "falso:1"

    def __init__(self, falhar=False):
        self.falhar, self.chamadas = falhar, 0

    def calcular(self, textos):
        self.chamadas += 1
        if self.falhar:
            raise ErroDeEmbedding("Ollama fora do ar")
        return [(1.0, 0.0) if "Black Friday" in t else (0.0, 1.0) for t in textos]


def _feeds():
    titulos = {
        "https://vgc/feed": "Nintendo's Black Friday deals include Switch 2",
        "https://nl/feed": "Nintendo Reveals Switch 2 Black Friday Deals",
    }

    def coletar(fonte, seguido, janela, http):
        return [
            Novidade(
                chave=f"noticia:{fonte.url}",
                tipo="noticia",
                assunto=fonte.assunto,
                fonte=fonte.chave,
                quando=QUI - timedelta(hours=2),
                titulo=titulos[fonte.url],
                url=fonte.url,
                noticia=Noticia(veiculo=fonte.nome, idioma="en"),
            )
        ]

    return {"rss": coletar}


class FalsoTelegram:
    def __init__(self):
        self.enviadas = []

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        self.enviadas.append(texto)
        return [1]


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "e.sqlite") as e:
        yield e


def _executar(estado, calculador, **kw):
    with httpx.Client() as http:
        return edicao.executar(
            CFG,
            estado,
            http,
            kw.pop("agora", QUI),
            coletores=_feeds(),
            embeddings=Embeddings(calculador, estado, somente_leitura=kw.get("dry_run", False)),
            **kw,
        )


def test_edicao_agrupa_e_registra_todos_os_links_como_entregues(estado):
    _executar(estado, CalculadorFalso(), mensageiro=FalsoTelegram())

    assert estado.ja_entregues(["noticia:https://vgc/feed", "noticia:https://nl/feed"]) == {
        "noticia:https://vgc/feed",
        "noticia:https://nl/feed",
    }


def test_edicao_sem_ollama_sai_sem_agrupamento(estado):
    tg = FalsoTelegram()
    r = _executar(estado, CalculadorFalso(falhar=True), mensageiro=tg)

    assert r.enviada
    assert r.falhas["embeddings"] == "Ollama fora do ar"
    [msg] = r.mensagens
    assert len(msg.novidades) == 2  # repetida, mas nada se perde


def test_dry_run_nao_grava_o_cache_de_embeddings(estado):
    calc = CalculadorFalso()
    r = _executar(estado, calc, dry_run=True)

    [msg] = r.mensagens
    assert len(msg.novidades) == 1  # agrupou
    _executar(estado, calc, dry_run=True)
    assert calc.chamadas == 2  # nada foi para o cache
    assert estado.candidatas(QUI - acervo.RETENCAO, QUI) == []


def test_mesmo_veiculo_nao_se_junta_mesmo_com_titulo_de_molde():
    a = _n("Dome Keeper coming to PS5 on December 14", "rss:gematsu", "Gematsu")
    b = _n("Station to Station coming to PS5 on November 26", "rss:gematsu", "Gematsu")
    VETORES[a.titulo] = VETORES[b.titulo] = EIXO["outro"]
    assert _agrupar([a, b]) == [a, b]


def test_mesmo_link_de_duas_fontes_conta_na_importancia():
    from personalnewsletter.dedup import deduplicar

    anthropic = _n("Introducing Claude Fable 5.2", "rss:anthropic", "Anthropic", assunto="ai")
    hn = _n("Claude Fable 5.2 and Mythos 5.2", "rss:hn", "Hacker News", assunto="ai")
    hn = hn.__class__(**{**hn.__dict__, "chave": anthropic.chave})  # o HN aponta para o post

    [n] = deduplicar([anthropic, hn, hn], lambda chaves: set())
    assert n.titulo == anthropic.titulo
    assert n.noticia.importancia == 2
    assert [c.veiculo for c in n.noticia.cobertura] == ["Hacker News"]
