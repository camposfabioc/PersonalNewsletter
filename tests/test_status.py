from datetime import UTC, datetime, timedelta

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.bot import Texto
from personalnewsletter.botoes import Botoes
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.janela import FUSO
from personalnewsletter.status import avisos_de_fontes, montar_status, nomes_das_fontes

AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=FUSO)
PORTAL = "rss:https://portaldobitcoin.uol.com.br/feed/"
PASSAGEIRO_1 = "rss:https://passageirodeprimeira.com/categorias/promocoes/compra-de-pontos/feed/"
PASSAGEIRO_2 = "rss:https://passageirodeprimeira.com/categorias/promocoes/passagens-aereas/feed/"

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["cripto", "milhas", "esportes"],
        "assuntos": {
            "cripto": {
                "nome": "Cripto",
                "edicoes": {"diaria": None},
                "fontes": [
                    {"tipo": "rss", "nome": "Portal do Bitcoin", "url": PORTAL[4:], "idioma": "pt"}
                ],
            },
            "milhas": {
                "nome": "Milhas",
                "edicoes": {"diaria": None},
                "fontes": [
                    {"tipo": "rss", "nome": "Passageiro de Primeira", "url": PASSAGEIRO_1[4:]},
                    {"tipo": "rss", "nome": "Passageiro de Primeira", "url": PASSAGEIRO_2[4:]},
                    {"tipo": "rss", "url": "https://pontospravoar.com/feed/"},
                ],
            },
            "esportes": {
                "nome": "Esportes",
                "edicoes": {"diaria": None},
                "fontes": [{"tipo": "gematsu"}],
            },
        },
        "seguidos": [
            {
                "id": "chelsea",
                "nome": "Chelsea",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "soccer", "liga": "all", "time": "363"}],
            }
        ],
    }
)
CHELSEA = "espn:soccer/all/363"


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


def _falhar(estado, fonte, vezes, quando=AGORA):
    for _ in range(vezes):
        estado.registrar_coleta(fonte, quando, erro="ErroDeFonte: HTTP 403")


# --- nomes --------------------------------------------------------------------------------


def test_nomes_legiveis_e_feeds_do_mesmo_veiculo_se_distinguem():
    nomes = nomes_das_fontes(CFG)

    assert nomes[PORTAL] == "Portal do Bitcoin"
    assert nomes[CHELSEA] == "ESPN · Chelsea"
    assert nomes["rss:https://pontospravoar.com/feed/"] == "pontospravoar.com"  # sem `nome`
    assert nomes["gematsu:todos"] == "Gematsu · todos"
    assert nomes[PASSAGEIRO_1] == "Passageiro de Primeira (compra-de-pontos)"
    assert nomes[PASSAGEIRO_2] == "Passageiro de Primeira (passagens-aereas)"


# --- rodapé -------------------------------------------------------------------------------


def test_uma_falha_nao_aparece_duas_aparecem_e_sucesso_zera(estado):
    _falhar(estado, PORTAL, 1)
    assert avisos_de_fontes(estado, CFG, AGORA) == []

    _falhar(estado, PORTAL, 1)
    assert avisos_de_fontes(estado, CFG, AGORA) == ["⚠️ Portal do Bitcoin nunca respondeu"]

    estado.registrar_coleta(PORTAL, AGORA)  # voltou
    assert avisos_de_fontes(estado, CFG, AGORA) == []
    _falhar(estado, PORTAL, 1)  # uma falha depois do sucesso: de novo abaixo do mínimo
    assert avisos_de_fontes(estado, CFG, AGORA) == []


def test_aviso_diz_ha_quanto_tempo_sem_dados(estado):
    estado.registrar_coleta(PORTAL, AGORA - timedelta(days=3, hours=2))
    _falhar(estado, PORTAL, 2)
    estado.registrar_coleta(CHELSEA, AGORA - timedelta(hours=7))
    _falhar(estado, CHELSEA, 2)
    estado.registrar_coleta("gematsu:todos", AGORA - timedelta(days=1, hours=1))
    _falhar(estado, "gematsu:todos", 2)

    assert avisos_de_fontes(estado, CFG, AGORA) == [
        "⚠️ ESPN · Chelsea sem dados há 7 h",
        "⚠️ Gematsu · todos sem dados há 1 dia",
        "⚠️ Portal do Bitcoin sem dados há 3 dias",
    ]


def test_fonte_que_saiu_do_yaml_nao_aparece(estado):
    _falhar(estado, "rss:https://velha.example/feed", 5)
    assert avisos_de_fontes(estado, CFG, AGORA) == []


def test_muitas_fontes_falhando_viram_mais_n(estado):
    chaves = [
        PORTAL,
        CHELSEA,
        PASSAGEIRO_1,
        PASSAGEIRO_2,
        "gematsu:todos",
        "rss:https://pontospravoar.com/feed/",
    ]
    for chave in chaves:
        _falhar(estado, chave, 2)

    avisos = avisos_de_fontes(estado, CFG, AGORA)

    assert len(avisos) == 6
    assert avisos[-1] == "⚠️ +1 Fontes sem dados (/status)"


# --- na Edição ----------------------------------------------------------------------------


class FalsoTelegram:
    def __init__(self):
        self.enviadas = []

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        self.enviadas.append(texto)
        return [len(self.enviadas)]


def _executar(estado, **kw):
    def coletar(fonte, seguido, janela, http):
        return []

    with httpx.Client() as http:
        return edicao.executar(CFG, estado, http, AGORA, coletores={"rss": coletar}, **kw)


def test_rodape_da_edicao_traz_a_fonte_com_duas_falhas(estado):
    from personalnewsletter.novidade import Noticia, Novidade

    def coletar(fonte, seguido, janela, http):
        if fonte.chave == PORTAL:
            raise RuntimeError("HTTP 403")
        if fonte.chave != PASSAGEIRO_1:
            return []
        return [
            Novidade(
                chave="n1",
                tipo="noticia",
                assunto="milhas",
                fonte=fonte.chave,
                quando=AGORA - timedelta(hours=2),
                titulo="Bônus de 100%",
                noticia=Noticia(veiculo="Passageiro de Primeira", idioma="pt"),
            )
        ]

    # Duas rodadas de coleta antes da Edição (o cron `collect` das 3 h).
    for _ in range(2):
        with httpx.Client() as http:
            edicao.coletar(
                CFG, estado, http, AGORA - timedelta(hours=1), coletores={"rss": coletar}
            )

    tg = FalsoTelegram()
    with httpx.Client() as http:
        edicao.executar(CFG, estado, http, AGORA, mensageiro=tg, coletores={"rss": coletar})

    assert tg.enviadas[-1].endswith("<i>⚠️ Portal do Bitcoin nunca respondeu</i>")


def test_edicao_sem_falhas_antigas_nao_tem_rodape_de_fontes(estado):
    tg = FalsoTelegram()
    _executar(estado, mensageiro=tg)
    assert all("⚠️" not in t for t in tg.enviadas)


# --- /status ------------------------------------------------------------------------------


def test_status_de_banco_vazio(estado):
    texto = montar_status(estado, CFG, AGORA)

    assert "<b>Última Edição</b>: nenhuma ainda" in texto
    assert "<b>Última coleta</b>: —" in texto
    assert "<b>Fontes</b>: 0 ok · 6 ainda não rodaram" in texto
    assert "Silenciado" not in texto


def test_status_com_edicao_fontes_falhando_e_silencios(estado):
    estado.registrar_entrega("diaria", AGORA - timedelta(days=1), AGORA, [], AGORA)
    estado.registrar_coleta(CHELSEA, AGORA)
    estado.registrar_coleta(PASSAGEIRO_1, AGORA)
    estado.registrar_coleta(PORTAL, AGORA - timedelta(days=2))
    _falhar(estado, PORTAL, 1, AGORA - timedelta(days=1))
    estado.registrar_coleta(PASSAGEIRO_2, AGORA)
    estado.registrar_coleta(PASSAGEIRO_2, AGORA, erro="Erro <x> & y")
    estado.silenciar("esportes", "seguido", "chelsea", "Chelsea (Esportes)", AGORA)
    estado.silenciar("milhas", "veiculo", "Passageiro", "Passageiro (Milhas)", AGORA)

    texto = montar_status(estado, CFG, AGORA)

    assert "<b>Última Edição</b>: sex 13/11 08:00, diária, entregue" in texto
    assert "<b>Última coleta</b>: sex 13/11 08:00" in texto
    assert "<b>Fontes</b>: 2 ok · 2 falhando · 2 ainda não rodaram" in texto
    assert "⚠️ Portal do Bitcoin: 1 falha, sem dados há 2 dias" in texto
    assert (
        "⚠️ Passageiro de Primeira (passagens-aereas): 1 falha, sem dados há menos de 1 h" in texto
    )
    assert "<i>Erro &lt;x&gt; &amp; y</i>" in texto
    assert "<b>Silenciado</b> (2): Chelsea (Esportes), Passageiro (Milhas)" in texto
    assert texto.endswith("Para desfazer: /silencios")


def test_status_mostra_edicao_que_falhou_e_a_ultima_entregue(estado):
    estado.registrar_entrega(
        "diaria",
        AGORA - timedelta(days=2),
        AGORA - timedelta(days=1),
        [],
        AGORA - timedelta(days=1),
    )
    estado.registrar_falha("sabado", AGORA - timedelta(days=1), AGORA, "RuntimeError: boom", AGORA)

    texto = montar_status(estado, CFG, AGORA)

    assert "sex 13/11 08:00, de sábado, falhou (RuntimeError: boom)" in texto
    assert "a última entregue foi qui 12/11 08:00" in texto


def test_comando_status_responde_com_o_status(estado):
    enviadas = []

    class Tg:
        def enviar(self, texto, *, silenciosa=False, teclado=None):
            enviadas.append((texto, silenciosa))
            return [1]

    Botoes(Tg(), estado, CFG, lambda: AGORA.astimezone(UTC))(
        Texto(texto="/status@MeuBot", mensagem_id=1)
    )

    [(texto, silenciosa)] = enviadas
    assert texto.startswith("<b>Status</b>") and silenciosa
