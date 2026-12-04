from datetime import UTC, datetime, timedelta

import pytest

from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.novidade import Noticia, Novidade
from personalnewsletter.orcamento import cortar
from personalnewsletter.preferencias import VOTOS_POR_POSICAO, Preferencias

AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=UTC)

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["esportes", "ai", "milhas", "games"],
        "assuntos": {
            "esportes": {"nome": "Esportes", "edicoes": {"diaria": {"teto": 1}}},
            "ai": {"nome": "AI", "edicoes": {"diaria": None}},
            "milhas": {"nome": "Milhas", "edicoes": {"diaria": None}},
            "games": {"nome": "Games", "edicoes": {"diaria": None}},
        },
        "seguidos": [
            {
                "id": "chelsea",
                "nome": "Chelsea",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "soccer", "liga": "all", "time": "363"}],
            },
            {
                "id": "spurs",
                "nome": "Spurs",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "basketball", "liga": "nba", "time": "sa"}],
            },
        ],
    }
)


def _nov(chave, assunto="esportes", seguido=None, veiculo=None, minutos=0):
    return Novidade(
        chave=chave,
        tipo="noticia" if veiculo else "jogo",
        assunto=assunto,
        fonte="x",
        quando=AGORA - timedelta(minutes=minutos),
        titulo=f"t {chave}",
        seguido=seguido,
        noticia=Noticia(veiculo=veiculo, idioma="pt") if veiculo else None,
    )


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


def _votar(estado, mensagem_id, itens, reacoes):
    """itens: Novidades da mensagem; reacoes: {número: 'bom'|'ruim'}."""
    estado.guardar_itens(mensagem_id, itens, AGORA)
    for numero, reacao in reacoes.items():
        estado.registrar_feedback(mensagem_id, numero, reacao, AGORA)


# --- silêncios ----------------------------------------------------------------------------


def test_silenciar_seguido_so_vale_no_assunto_dele(estado):
    estado.silenciar("esportes", "seguido", "chelsea", "Chelsea (Esportes)", AGORA)
    pref = Preferencias.do_estado(estado)

    assert pref.silencia(_nov("a", "esportes", seguido="chelsea"))
    assert not pref.silencia(_nov("b", "esportes", seguido="spurs"))
    assert not pref.silencia(_nov("c", "games", seguido="chelsea"))


def test_silenciar_veiculo_so_vale_no_assunto_dele(estado):
    estado.silenciar("milhas", "veiculo", "Passageiro", "Passageiro (Milhas)", AGORA)
    pref = Preferencias.do_estado(estado)

    assert pref.silencia(_nov("a", "milhas", veiculo="Passageiro"))
    assert not pref.silencia(_nov("b", "milhas", veiculo="Pontos pra Voar"))
    assert not pref.silencia(_nov("c", "ai", veiculo="Passageiro"))


def test_silenciar_assunto_cala_tudo_dele(estado):
    estado.silenciar("milhas", "assunto", "milhas", "Assunto Milhas", AGORA)
    pref = Preferencias.do_estado(estado)

    assert pref.silencia(_nov("a", "milhas", veiculo="X"))
    assert pref.silencia(_nov("b", "milhas"))
    assert not pref.silencia(_nov("c", "ai"))


def test_desfazer_traz_de_volta(estado):
    silencio_id, _ = estado.silenciar("esportes", "seguido", "chelsea", "Chelsea", AGORA)
    estado.desfazer_silencio(silencio_id, AGORA)

    assert not Preferencias.do_estado(estado).silencia(_nov("a", seguido="chelsea"))


def test_silencio_repetido_devolve_o_mesmo_id_e_depois_de_desfeito_cria_outro(estado):
    a, novo_a = estado.silenciar("esportes", "seguido", "chelsea", "Chelsea", AGORA)
    b, novo_b = estado.silenciar("esportes", "seguido", "chelsea", "Chelsea", AGORA)
    assert (a, novo_a, b, novo_b) == (a, True, a, False)

    estado.desfazer_silencio(a, AGORA)
    c, novo_c = estado.silenciar("esportes", "seguido", "chelsea", "Chelsea", AGORA)
    assert c != a and novo_c


def test_desfazer_silencio_inexistente_ou_repetido(estado):
    assert estado.desfazer_silencio(99, AGORA) is None
    silencio_id, _ = estado.silenciar("ai", "assunto", "ai", "Assunto AI", AGORA)
    assert estado.desfazer_silencio(silencio_id, AGORA).descricao == "Assunto AI"
    assert estado.desfazer_silencio(silencio_id, AGORA) is None


# --- votos: Assunto -----------------------------------------------------------------------


def test_sem_votos_a_ordem_do_yaml_nao_muda():
    assert Preferencias().aplicar(CFG).prioridade == ["esportes", "ai", "milhas", "games"]


def test_votos_de_item_sem_seguido_contam_para_o_assunto(estado):
    itens = [_nov(f"m{i}", "milhas", veiculo="X") for i in range(1, 7)]
    _votar(estado, 10, itens, {i: "ruim" for i in range(1, 7)})

    assert estado.saldos_de_feedback() == {("milhas", None): -6}


def test_assunto_desce_uma_posicao_a_cada_tres_votos_liquidos_e_so_passa_ao_ultrapassar():
    assert VOTOS_POR_POSICAO == 3
    ordem = lambda saldo: Preferencias(saldos={("ai", None): saldo}).aplicar(CFG).prioridade  # noqa: E731

    assert ordem(-1)[1] == "ai" and ordem(-2)[1] == "ai"
    assert ordem(-3)[1] == "ai"  # empate com Milhas: fica onde o YAML pôs
    assert ordem(-4) == ["esportes", "milhas", "ai", "games"]
    assert ordem(-9) == ["esportes", "milhas", "games", "ai"]


def test_votos_positivos_sobem_o_assunto():
    pref = Preferencias(saldos={("games", None): 7})
    assert pref.aplicar(CFG).prioridade == ["esportes", "games", "ai", "milhas"]


def test_aplicar_nao_mexe_na_config_original():
    Preferencias(saldos={("ai", None): -9}).aplicar(CFG)
    assert CFG.prioridade == ["esportes", "ai", "milhas", "games"]


def test_mudar_de_ideia_conta_so_a_ultima_reacao(estado):
    itens = [_nov("a", "milhas", veiculo="X")]
    _votar(estado, 10, itens, {})
    for reacao in ("ruim", "ruim", "bom"):
        estado.registrar_feedback(10, 1, reacao, AGORA)

    assert estado.saldos_de_feedback() == {("milhas", None): 1}


def test_silenciar_nao_entra_no_saldo(estado):
    _votar(estado, 10, [_nov("a", "milhas", veiculo="X")], {1: "silenciar"})
    assert estado.saldos_de_feedback() == {("milhas", None): 0}


# --- votos: Seguido -----------------------------------------------------------------------


def test_votos_de_item_com_seguido_contam_para_o_seguido_e_nao_para_o_assunto(estado):
    _votar(
        estado,
        10,
        [_nov("a", seguido="chelsea"), _nov("b", seguido="spurs")],
        {1: "bom", 2: "ruim"},
    )

    assert estado.saldos_de_feedback() == {("esportes", "chelsea"): 1, ("esportes", "spurs"): -1}
    assert Preferencias.do_estado(estado).aplicar(CFG).prioridade == CFG.prioridade


def test_seguido_com_mais_votos_vence_o_corte_do_teto():
    chelsea = _nov("c", seguido="chelsea", minutos=60)
    spurs = _nov("s", seguido="spurs", minutos=0)  # mais recente: ganharia no empate

    sem = cortar([chelsea, spurs], CFG, "diaria")
    com = cortar([chelsea, spurs], CFG, "diaria", Preferencias(saldos={("esportes", "chelsea"): 2}))

    assert [n.chave for n in sem.escolhidas] == ["s"]  # teto 1
    assert [n.chave for n in com.escolhidas] == ["c"]
    assert [n.chave for n in com.omitidas] == ["s"]


def test_seguido_com_saldo_negativo_perde_para_o_outro():
    chelsea = _nov("c", seguido="chelsea", minutos=0)
    spurs = _nov("s", seguido="spurs", minutos=60)

    corte = cortar(
        [chelsea, spurs], CFG, "diaria", Preferencias(saldos={("esportes", "chelsea"): -1})
    )

    assert [n.chave for n in corte.escolhidas] == ["s"]
