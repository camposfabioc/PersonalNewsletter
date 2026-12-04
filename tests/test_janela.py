from datetime import UTC, datetime, timedelta

import pytest

from personalnewsletter.janela import FUSO, janela_da_edicao, tipo_da_edicao


def ams(*args, **kwargs):
    return datetime(*args, tzinfo=FUSO, **kwargs)


QUI = ams(2026, 11, 12, 8, 0)  # quinta-feira, horário de inverno (CET, UTC+1)


def test_sem_edicao_anterior_cobre_desde_ontem_no_mesmo_horario():
    j = janela_da_edicao(QUI, None)
    assert j.inicio == ams(2026, 11, 11, 8, 0)
    assert j.fim == QUI


def test_edicao_de_ontem():
    ontem = ams(2026, 11, 11, 8, 0, 42)  # a anterior terminou de coletar 42 s depois das 08:00
    j = janela_da_edicao(QUI, ontem)
    assert j.inicio == ontem
    assert j.fim == QUI


def test_ultima_ha_5_dias_e_cortada_em_3():
    j = janela_da_edicao(QUI, ams(2026, 11, 7, 8, 0))
    assert j.inicio == ams(2026, 11, 9, 8, 0)


def test_ultima_entregue_em_utc_e_comparada_pelo_instante():
    ontem_utc = datetime(2026, 11, 11, 7, 0, tzinfo=UTC)  # = 08:00 em Amsterdam
    assert janela_da_edicao(QUI, ontem_utc).inicio == ams(2026, 11, 11, 8, 0)


def test_teto_na_virada_para_o_horario_de_verao():
    # Horário de verão começou no domingo 2026-03-29 (02:00 → 03:00).
    segunda = ams(2026, 3, 30, 8, 0)  # CEST, UTC+2
    j = janela_da_edicao(segunda, ams(2026, 3, 20, 8, 0))

    assert j.inicio == ams(2026, 3, 27, 8, 0)  # 08:00 local, não 07:00
    assert j.inicio.astimezone(FUSO).utcoffset() == timedelta(hours=1)  # ainda CET
    assert j.fim - j.inicio == timedelta(hours=71)


def test_sem_historico_na_virada_para_o_horario_de_inverno():
    # Horário de inverno começou no domingo 2026-10-25 (03:00 → 02:00).
    domingo = ams(2026, 10, 25, 8, 0)  # CET
    j = janela_da_edicao(domingo, None)

    assert j.inicio == ams(2026, 10, 24, 8, 0)  # sábado 08:00 CEST
    assert j.fim - j.inicio == timedelta(hours=25)


def test_ultima_no_futuro_nao_gera_janela_negativa():
    j = janela_da_edicao(QUI, QUI + timedelta(hours=1))  # relógio adiantado em algum momento
    assert j.inicio == j.fim == QUI


def test_contem_e_aberto_no_inicio_e_fechado_no_fim():
    j = janela_da_edicao(QUI, ams(2026, 11, 11, 8, 0))
    assert not j.contem(ams(2026, 11, 11, 8, 0))  # já foi da Edição anterior
    assert j.contem(ams(2026, 11, 11, 8, 0, 1))
    assert j.contem(QUI)
    assert not j.contem(QUI + timedelta(seconds=1))


def test_janela_da_semana_para_o_sabado():
    sabado = ams(2026, 11, 14, 8, 0)
    j = janela_da_edicao(sabado, ams(2026, 11, 13, 8, 0))

    assert j.inicio_semana == ams(2026, 11, 7, 8, 0)
    assert j.contem(ams(2026, 11, 10, 12, 0), semana=True)
    assert not j.contem(ams(2026, 11, 10, 12, 0))


def test_tipo_da_edicao_pelo_dia_em_amsterdam():
    assert tipo_da_edicao(ams(2026, 11, 14, 8, 0)) == "sabado"
    assert tipo_da_edicao(QUI) == "diaria"
    # Sexta 23:30 UTC já é sábado 00:30 em Amsterdam.
    assert tipo_da_edicao(datetime(2026, 11, 13, 23, 30, tzinfo=UTC)) == "sabado"


def test_contem_na_hora_repetida_da_virada_de_outubro():
    # 2026-10-25: 02:00–03:00 acontece duas vezes; fold=1 é a segunda (CET).
    j = janela_da_edicao(ams(2026, 10, 25, 2, 30, fold=1), ams(2026, 10, 25, 2, 15))
    primeira_0230 = ams(2026, 10, 25, 2, 30)  # CEST, 45 min depois do início
    assert j.contem(primeira_0230)
    assert j.fim - j.inicio == timedelta(hours=1, minutes=15)


def test_datetime_sem_fuso_e_recusado():
    with pytest.raises(ValueError, match="sem fuso"):
        janela_da_edicao(datetime(2026, 11, 12, 8, 0), None)
