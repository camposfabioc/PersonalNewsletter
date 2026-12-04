from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from personalnewsletter.dedup import deduplicar
from personalnewsletter.estado import Estado, NovidadeEntregue
from personalnewsletter.novidade import Jogo, Novidade

AMS = ZoneInfo("Europe/Amsterdam")

# PSV x Chelsea na Champions: as Fontes dos dois times trazem o mesmo jogo.
JOGO = Jogo(
    evento_id="1",
    liga="uefa.champions",
    competicao="UEFA Champions League",
    inicio=datetime(2026, 11, 25, 20, tzinfo=UTC),
    horario_definido=True,
    mandante="PSV Eindhoven",
    visitante="Chelsea",
    mandante_id="148",
    visitante_id="363",
    encerrado=True,
    placar_mandante=2,
    placar_visitante=2,
)


def _nov(seguido, jogo=JOGO, tipo="jogo", fonte=None):
    return Novidade(
        chave=f"{tipo}:2026-11-25:148-363",
        tipo=tipo,
        assunto="esportes",
        fonte=fonte or f"espn:{seguido}",
        quando=jogo.inicio,
        titulo=jogo.placar,
        seguido=seguido,
        jogo=jogo,
    )


def _nada_entregue(chaves):
    return set()


def test_mesmo_jogo_de_duas_fontes_vira_uma_novidade():
    [n] = deduplicar([_nov("psv"), _nov("chelsea")], _nada_entregue)
    assert n.seguido == "psv"  # empate: fica a primeira, na ordem dos Seguidos


def test_entre_duplicatas_fica_a_mais_completa():
    com_recap = replace(JOGO, frase="PSV and Chelsea share the points", destaques="PSV: …")
    [n] = deduplicar([_nov("psv"), _nov("chelsea", com_recap)], _nada_entregue)
    assert n.seguido == "chelsea"
    assert n.jogo.frase == "PSV and Chelsea share the points"


def test_ordem_de_chegada_e_preservada():
    a = replace(_nov("psv"), chave="jogo:a")
    b = replace(_nov("psv"), chave="jogo:b")
    c = replace(_nov("psv"), chave="jogo:c")
    assert [n.chave for n in deduplicar([b, a, b, c, a], _nada_entregue)] == [
        "jogo:b",
        "jogo:a",
        "jogo:c",
    ]


def test_agenda_de_ontem_e_resultado_de_hoje_sao_novidades_diferentes():
    agenda = _nov("psv", tipo="jogo_hoje")
    resultado = _nov("psv", tipo="jogo")
    assert len(deduplicar([agenda, resultado], _nada_entregue)) == 2


def test_jogo_entregue_ontem_nao_volta(tmp_path):
    ontem = datetime(2026, 11, 25, 8, tzinfo=AMS)
    with Estado(tmp_path / "estado.sqlite") as estado:
        n = _nov("psv")
        estado.registrar_entrega(
            "diaria",
            ontem - timedelta(days=1),
            ontem,
            [NovidadeEntregue(n.chave, n.assunto, n.tipo, n.titulo)],
            agora=ontem,
        )
        outro = replace(_nov("psv"), chave="jogo:2026-11-26:148-1")

        assert deduplicar([n, outro], estado.ja_entregues) == [outro]


def test_lista_vazia_nao_consulta_o_estado():
    def proibido(chaves):
        raise AssertionError("não devia consultar")

    assert deduplicar([], proibido) == []
