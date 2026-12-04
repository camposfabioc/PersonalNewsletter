from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado, Resto
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO
from personalnewsletter.novidade import Cobertura, Jogo, Noticia, Novidade
from personalnewsletter.orcamento import (
    PALAVRAS_POR_MINUTO,
    SEGUNDOS_POR_ITEM,
    aviso_de_omitidas,
    cortar,
    segundos_de_leitura,
)

AGORA = datetime(2026, 11, 12, 7, 0, tzinfo=UTC)


def _cfg(diaria_min=5, teto_ai=5):
    return Config.model_validate(
        {
            "orcamento_minutos": {"diaria": diaria_min, "sabado": 15},
            "prioridade": ["esportes", "ai", "espaco"],
            "assuntos": {
                "esportes": {"nome": "Esportes", "edicoes": {"diaria": None}},
                "ai": {"nome": "AI", "edicoes": {"diaria": {"teto": teto_ai}}},
                "espaco": {"nome": "Espaço", "edicoes": {"diaria": None}},
            },
            "seguidos": [],
        }
    )


def _n(titulo, assunto="ai", veiculos=1, horas=1, seguido=None):
    cobertura = tuple(
        Cobertura(f"c{i}:{titulo}", f"rss:{i}", f"Veículo {i}", titulo) for i in range(1, veiculos)
    )
    return Novidade(
        chave=f"noticia:{titulo}",
        tipo="noticia",
        assunto=assunto,
        fonte="rss:0",
        quando=AGORA - timedelta(hours=horas),
        titulo=titulo,
        seguido=seguido,
        noticia=Noticia(veiculo="Veículo 0", idioma="en", cobertura=cobertura),
    )


# --- pontuação e teto ---------------------------------------------------------------------


def test_teto_fica_com_as_mais_importantes_na_ordem_de_exibicao():
    itens = [_n(f"AI {i}", veiculos=i % 3 + 1, horas=i) for i in range(7)]
    corte = cortar(itens, _cfg(teto_ai=3), "diaria")

    assert [n.titulo for n in corte.escolhidas] == ["AI 2", "AI 5", "AI 1"]  # 3, 3, 2 veículos
    assert len(corte.omitidas) == 4


def test_seguido_vem_antes_e_recencia_desempata():
    velha, nova = _n("velha", horas=5), _n("nova", horas=1)
    do_seguido = _n("do seguido", horas=9, seguido="alguem")
    corte = cortar([velha, nova, do_seguido], _cfg(), "diaria")
    assert [n.titulo for n in corte.escolhidas] == ["do seguido", "nova", "velha"]


def test_assunto_sem_teto_na_edicao_nao_corta_por_teto():
    corte = cortar([_n(f"E {i}", assunto="espaco") for i in range(12)], _cfg(10), "diaria")
    assert len(corte.escolhidas) == 12


# --- orçamento ----------------------------------------------------------------------------


def test_orcamento_corta_primeiro_os_assuntos_de_menor_prioridade():
    esportes = [_n(f"Jogo {i}", assunto="esportes") for i in range(10)]
    espaco = [_n(f"Lua {i}", assunto="espaco") for i in range(30)]
    corte = cortar(espaco + esportes, _cfg(diaria_min=2), "diaria")

    assert all(n in corte.escolhidas for n in esportes)
    assert corte.omitidas and all(n.assunto == "espaco" for n in corte.omitidas)
    assert corte.segundos <= 120


def test_item_longo_nao_impede_que_um_curto_depois_entre():
    curto = _n("curto", assunto="espaco")
    longo = _n(" ".join(["palavra"] * 300), assunto="ai")  # ~94 s sozinho
    enche = [_n(f"enche {i}", assunto="esportes") for i in range(5)]  # ~5,3 s cada
    corte = cortar([*enche, longo, curto], _cfg(diaria_min=1), "diaria")

    assert longo in corte.omitidas
    assert curto in corte.escolhidas


def test_a_primeira_novidade_sempre_entra():
    enorme = _n(" ".join(["palavra"] * 5000), assunto="esportes")
    corte = cortar([enorme], _cfg(diaria_min=1), "diaria")
    assert corte.escolhidas == [enorme]


def test_tempo_de_leitura_conta_palavras_e_o_custo_fixo_de_cada_item():
    jogo = Jogo(
        evento_id="1",
        liga="x",
        competicao="x",
        inicio=AGORA,
        horario_definido=True,
        mandante="A",
        visitante="B",
        mandante_id="1",
        visitante_id="2",
        encerrado=True,
        placar_mandante=1,
        placar_visitante=0,
        frase="quatro palavras de recap",
        destaques="Gols: X 10'",
    )
    n = replace(_n("um dois três"), noticia=None, jogo=jogo, tipo="jogo")
    palavras = 3 + 4 + 3
    assert segundos_de_leitura(n) == pytest.approx(
        palavras * 60 / PALAVRAS_POR_MINUTO + SEGUNDOS_POR_ITEM
    )


def test_aviso_de_omitidas():
    assert aviso_de_omitidas(1) == "+1 novidade omitida"
    assert aviso_de_omitidas(7) == "+7 novidades omitidas"


# --- formato ------------------------------------------------------------------------------


def test_noticia_coberta_por_varios_veiculos_mostra_quantos():
    [msg] = formatar_edicao([_n("Tudo <novo>", veiculos=3), _n("Sozinha")], _cfg(), AGORA)
    assert "Tudo &lt;novo&gt; <i>(3 fontes)</i>" in msg.texto
    assert "Sozinha <i>" not in msg.texto


# --- na Edição ----------------------------------------------------------------------------


class FalsoTelegram:
    def __init__(self):
        self.enviadas = []
        self.teclados = []

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        self.enviadas.append(texto)
        self.teclados.append(teclado)
        return [1]


def test_edicao_avisa_omitidas_guarda_para_ver_o_resto_e_nao_as_marca_entregues(tmp_path):
    quinta = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["ai"],
            "assuntos": {
                "ai": {
                    "nome": "AI",
                    "edicoes": {"diaria": {"teto": 5}},
                    "fontes": [{"tipo": "rss", "url": "https://ai.com/feed"}],
                }
            },
            "seguidos": [],
        }
    )

    def feed(fonte, seguido, janela, http):
        return [
            replace(
                _n(f"AI {i}", horas=2 + i),
                fonte=fonte.chave,
                quando=quinta - timedelta(hours=2 + i),
            )
            for i in range(7)
        ]

    tg = FalsoTelegram()
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(cfg, estado, http, quinta, mensageiro=tg, coletores={"rss": feed})

        [texto] = tg.enviadas
        assert texto.endswith("<i>+2 novidades omitidas</i>")
        assert [n.titulo for n in r.omitidas] == ["AI 5", "AI 6"]  # as mais antigas
        edicao_id = estado.ultima_entregue().id
        assert [n.titulo for n in estado.omitidas_da(edicao_id)] == ["AI 5", "AI 6"]
        assert estado.ja_entregues([n.chave for n in r.omitidas]) == set()
        assert len(estado.ja_entregues([f"noticia:AI {i}" for i in range(5)])) == 5

        # O botão "ver o resto" vai na última mensagem e aponta para esta Edição.
        assert [b.texto for b in tg.teclados[0][-1]] == ["Ver o resto (+2)"]
        assert [b.dados for b in tg.teclados[0][-1]] == ["r"]
        assert estado.resto_da_mensagem(1) == Resto(edicao_id, 2, False)
