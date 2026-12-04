from datetime import UTC, datetime

import pytest

from personalnewsletter.bot import Texto, Toque
from personalnewsletter.botoes import (
    SEM_BOTOES,
    SEM_SILENCIOS,
    SO_BOTOES,
    Botoes,
    teclado_numerado,
    teclado_submenu,
)
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.novidade import Noticia, Novidade
from personalnewsletter.telegram import ErroTelegram

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["esportes", "milhas"],
        "assuntos": {
            "esportes": {"nome": "Esportes", "edicoes": {"diaria": None}},
            "milhas": {"nome": "Milhas", "edicoes": {"diaria": None}},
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
        self.avisos = []  # (texto, teclado) de cada enviar()
        self.edicoes = []  # (mensagem_id, texto, teclado) de cada editar_texto()
        self.erro_ao_trocar = erro_ao_trocar

    def responder_toque(self, toque_id, texto=None):
        self.respostas.append((toque_id, texto))

    def trocar_teclado(self, mensagem_id, teclado):
        if self.erro_ao_trocar:
            raise self.erro_ao_trocar
        self.teclados.append((mensagem_id, teclado))

    def editar_texto(self, mensagem_id, texto, teclado=None):
        self.edicoes.append((mensagem_id, texto, teclado))

    def enviar(self, texto, *, teclado=None, **_):
        self.enviadas.append(texto)
        self.avisos.append((texto, teclado))
        return [1]


def _novidade(chave, titulo, seguido=None, veiculo=None):
    return Novidade(
        chave=chave,
        tipo="noticia" if veiculo else "jogo",
        assunto="milhas" if veiculo else "esportes",
        fonte="rss:x" if veiculo else "espn:soccer/eng.1/chelsea",
        quando=AGORA,
        titulo=titulo,
        seguido=seguido,
        noticia=Noticia(veiculo=veiculo, idioma="pt") if veiculo else None,
    )


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        e.guardar_itens(
            MENSAGEM,
            [
                _novidade("a", "Chelsea 2 × 0 Arsenal", "chelsea"),
                _novidade("b", "Trecho para Roma a partir de 68 mil milhas", veiculo="Passageiro"),
                _novidade("c", "Spurs 99 × 98"),  # sem Seguido nem veículo
            ],
            AGORA,
        )
        yield e


@pytest.fixture
def tg():
    return FalsoTelegram()


@pytest.fixture
def botoes(tg, estado):
    return Botoes(tg, estado, CFG, lambda: AGORA)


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
    [("f:2:u", "bom", "👍"), ("f:2:d", "ruim", "👎")],
)
def test_reagir_registra_e_volta_aos_numeros_com_a_marca(botoes, tg, estado, dados, reacao, emoji):
    botoes(_toque(dados))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {2: reacao}
    assert tg.respostas == [("cq1", f"{emoji} anotado")]
    assert tg.teclados == [(MENSAGEM, teclado_numerado(3, {2: reacao}))]


def test_mudar_de_ideia_vale_a_ultima_reacao(botoes, tg, estado):
    botoes(_toque("f:1:u"))
    botoes(_toque("f:1:d"))
    botoes(_toque("f:2:u"))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {1: "ruim", 2: "bom"}
    assert _textos(tg.teclados[-1][1]) == [["1👎", "2👍", "3"]]


def test_voltar_nao_registra_nada(botoes, tg, estado):
    botoes(_toque("n:1"))
    botoes(_toque("v"))

    assert estado.reacoes_da_mensagem(MENSAGEM) == {}
    assert tg.teclados[-1] == (MENSAGEM, teclado_numerado(3))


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
    Botoes(tg, estado, CFG, lambda: AGORA)(_toque("v"))

    assert tg.respostas == [("cq1", None)]


def test_outro_erro_ao_trocar_o_teclado_sobe(estado):
    tg = FalsoTelegram(
        erro_ao_trocar=ErroTelegram("editMessageReplyMarkup: 400: message to edit not found")
    )
    with pytest.raises(ErroTelegram):
        Botoes(tg, estado, CFG, lambda: AGORA)(_toque("v"))


def test_texto_livre_ainda_nao_e_tratado(botoes, tg):
    botoes(Texto(texto="silencia o Chelsea", mensagem_id=3))
    assert tg.enviadas == [SO_BOTOES]


# --- 🔇 e silêncios -----------------------------------------------------------------------


def test_silenciar_item_com_seguido_age_direto(botoes, tg, estado):
    botoes(_toque("f:1:m"))

    [silencio] = estado.silencios_ativos()
    assert (silencio.assunto, silencio.tipo, silencio.alvo) == ("esportes", "seguido", "chelsea")
    assert silencio.descricao == "Chelsea (Esportes)"
    assert estado.reacoes_da_mensagem(MENSAGEM) == {1: "silenciar"}
    assert tg.teclados == [(MENSAGEM, teclado_numerado(3, {1: "silenciar"}))]
    [(texto, teclado)] = tg.avisos
    assert "Chelsea (Esportes)" in texto
    assert _dados(teclado) == [[f"d:{silencio.id}"]]


def test_silenciar_item_sem_seguido_pergunta_antes_de_agir(botoes, tg, estado):
    botoes(_toque("f:2:m"))

    assert estado.silencios_ativos() == []
    assert estado.reacoes_da_mensagem(MENSAGEM) == {}
    assert tg.respostas == [("cq1", "Silenciar o quê?")]
    [(_, teclado)] = tg.teclados
    assert _textos(teclado) == [
        ["🔇 Passageiro"],
        ["🔇 Assunto Milhas (tudo)"],
        ["Cancelar"],
    ]
    assert _dados(teclado) == [["s:2:v"], ["s:2:a"], ["v"]]


def test_item_sem_veiculo_so_oferece_o_assunto(botoes, tg):
    botoes(_toque("f:3:m"))

    [(_, teclado)] = tg.teclados
    assert _dados(teclado) == [["s:3:a"], ["v"]]


def test_silenciar_o_veiculo(botoes, tg, estado):
    botoes(_toque("s:2:v"))

    [silencio] = estado.silencios_ativos()
    assert (silencio.assunto, silencio.tipo, silencio.alvo) == ("milhas", "veiculo", "Passageiro")
    assert silencio.descricao == "Passageiro (Milhas)"
    assert estado.reacoes_da_mensagem(MENSAGEM) == {2: "silenciar"}


def test_silenciar_o_assunto(botoes, estado):
    botoes(_toque("s:2:a"))

    [silencio] = estado.silencios_ativos()
    assert (silencio.assunto, silencio.tipo, silencio.alvo) == ("milhas", "assunto", "milhas")
    assert silencio.descricao == "Assunto Milhas"


def test_cancelar_nao_silencia_nada(botoes, tg, estado):
    botoes(_toque("f:2:m"))
    botoes(_toque("v"))

    assert estado.silencios_ativos() == []
    assert estado.reacoes_da_mensagem(MENSAGEM) == {}
    assert tg.teclados[-1] == (MENSAGEM, teclado_numerado(3))


def test_silenciar_de_novo_nao_duplica(botoes, tg, estado):
    botoes(_toque("f:1:m"))
    botoes(_toque("f:1:m"))

    assert len(estado.silencios_ativos()) == 1
    assert tg.respostas[-1][1] == "🔇 já estava silenciado"


def test_veiculo_inexistente_no_item_e_recusado(botoes, tg, estado):
    botoes(_toque("s:3:v"))  # o item 3 não tem veículo

    assert estado.silencios_ativos() == []
    assert tg.respostas == [("cq1", SEM_BOTOES)]


def test_desfazer_pelo_aviso(botoes, tg, estado):
    botoes(_toque("f:1:m"))
    [silencio] = estado.silencios_ativos()

    botoes(_toque(f"d:{silencio.id}", mensagem_id=900))

    assert estado.silencios_ativos() == []
    assert tg.respostas[-1][1] == "↩ desfeito"
    assert tg.edicoes == [(900, "↩ Silêncio desfeito: <b>Chelsea (Esportes)</b>.", None)]


def test_desfazer_duas_vezes_avisa(botoes, tg, estado):
    botoes(_toque("f:1:m"))
    [silencio] = estado.silencios_ativos()
    botoes(_toque(f"d:{silencio.id}", mensagem_id=900))
    botoes(_toque(f"d:{silencio.id}", mensagem_id=900))

    assert tg.respostas[-1][1] == "Já estava desfeito"
    assert tg.edicoes[-1] == (900, "↩ Silêncio já desfeito.", None)


def test_silencios_lista_os_ativos_com_botao_de_desfazer(botoes, tg, estado):
    botoes(_toque("f:1:m"))
    botoes(_toque("s:2:v"))
    tg.avisos.clear()

    botoes(Texto(texto="/silencios", mensagem_id=5))

    [(texto, teclado)] = tg.avisos
    assert "1. Chelsea (Esportes)" in texto and "2. Passageiro (Milhas)" in texto
    ids = [s.id for s in estado.silencios_ativos()]
    assert _dados(teclado) == [[f"u:{ids[0]}", f"u:{ids[1]}"]]
    assert _textos(teclado) == [["↩ 1", "↩ 2"]]


def test_desfazer_pela_lista_redesenha_a_lista(botoes, tg, estado):
    botoes(_toque("f:1:m"))
    botoes(_toque("s:2:v"))
    primeiro, segundo = estado.silencios_ativos()

    botoes(_toque(f"u:{primeiro.id}", mensagem_id=901))

    assert [s.id for s in estado.silencios_ativos()] == [segundo.id]
    [(mensagem_id, texto, teclado)] = tg.edicoes
    assert mensagem_id == 901
    assert "1. Passageiro (Milhas)" in texto and "Chelsea" not in texto
    assert _dados(teclado) == [[f"u:{segundo.id}"]]


def test_silencios_sem_nenhum(botoes, tg):
    botoes(Texto(texto="/silencios@MeuBot", mensagem_id=5))
    assert tg.enviadas == [SEM_SILENCIOS]


# --- ver o resto (passo 3.5) --------------------------------------------------------------


def _omitida(chave, titulo, assunto="milhas", url=None):
    n = _novidade(chave, titulo, veiculo="Passageiro")
    return Novidade(**{**n.__dict__, "assunto": assunto, "url": url})


@pytest.fixture
def com_resto(estado):
    """A Edição que levou a MENSAGEM tem 2 omitidas (Milhas e Esportes)."""
    omitidas = [
        _omitida("o1", "Bônus <35%> da Livelo", url="https://x.com/1"),
        _omitida("o2", "Outra promoção"),
        _omitida("o3", "Gol do Spurs", assunto="esportes"),
    ]
    janela = datetime(2026, 11, 12, 8, 0, tzinfo=UTC)
    return estado.registrar_entrega(
        "diaria", janela, AGORA, [], AGORA, omitidas=omitidas, mensagens=[MENSAGEM]
    )


def test_teclado_numerado_com_resto_ganha_uma_linha_no_fim():
    teclado = teclado_numerado(2, resto=7)
    assert _textos(teclado) == [["1", "2"], ["Ver o resto (+7)"]]
    assert _dados(teclado)[-1] == ["r"]
    assert teclado_numerado(2, resto=0) == teclado_numerado(2)


def test_ver_o_resto_envia_compacto_marca_entregue_e_tira_o_botao(botoes, tg, estado, com_resto):
    botoes(_toque("r"))

    [(texto, teclado)] = tg.avisos
    assert teclado is None
    assert texto.startswith("<b>O resto da Edição de sex 13/11</b> (3)")
    assert '• <a href="https://x.com/1">Bônus &lt;35%&gt; da Livelo</a>' in texto
    assert "• Outra promoção" in texto and "• Gol do Spurs" in texto
    assert tg.respostas == [("cq1", "Enviando 3…")]
    assert tg.teclados == [(MENSAGEM, teclado_numerado(3))]  # sem a linha do resto
    assert estado.ja_entregues(["o1", "o2", "o3"]) == {"o1", "o2", "o3"}


def test_ver_o_resto_de_novo_nao_reenvia(botoes, tg, com_resto):
    botoes(_toque("r"))
    botoes(_toque("r"))

    assert len(tg.avisos) == 1
    assert tg.respostas[-1][1] == "Já enviei o resto"


def test_botao_do_resto_sobrevive_ao_feedback_ate_ser_usado(botoes, tg, com_resto):
    botoes(_toque("f:1:u"))
    assert _textos(tg.teclados[-1][1]) == [["1👍", "2", "3"], ["Ver o resto (+3)"]]

    botoes(_toque("r"))
    botoes(_toque("f:2:d"))
    assert _textos(tg.teclados[-1][1]) == [["1👍", "2👎", "3"]]


def test_resto_so_na_ultima_mensagem_da_edicao(botoes, tg, estado, com_resto):
    estado.guardar_itens(MENSAGEM - 1, [_novidade("z", "Spurs 1 × 0")], AGORA)
    estado._db.execute(
        "UPDATE itens_enviados SET edicao_id = ? WHERE mensagem_id = ?", (com_resto, MENSAGEM - 1)
    )

    botoes(_toque("r", mensagem_id=MENSAGEM - 1))
    botoes(_toque("f:1:u", mensagem_id=MENSAGEM - 1))

    assert tg.avisos == []
    assert tg.respostas[0][1] == SEM_BOTOES
    assert _textos(tg.teclados[-1][1]) == [["1👍"]]


def test_edicao_sem_omitidas_nao_tem_botao_de_resto(botoes, tg, estado):
    estado.registrar_entrega("diaria", AGORA, AGORA, [], AGORA, mensagens=[MENSAGEM])

    botoes(_toque("f:1:u"))
    botoes(_toque("r"))

    assert _textos(tg.teclados[-1][1]) == [["1👍", "2", "3"]]
    assert tg.respostas[-1][1] == SEM_BOTOES
