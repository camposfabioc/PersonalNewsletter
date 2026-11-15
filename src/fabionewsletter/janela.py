"""Janela de novidade de uma Edição (spec 5.1).

A janela vai do fim da última Edição entregue até agora, com teto de 3 dias. Os dias são
contados no relógio de Amsterdam: "3 dias antes das 08:00" é 08:00, mesmo na semana em que
o horário de verão muda (71 ou 73 horas reais).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("Europe/Amsterdam")
TETO_DIAS = 3
SEM_HISTORICO_DIAS = 1  # primeira Edição: como se a anterior tivesse saído ontem, no mesmo horário
SEMANA_DIAS = 7


@dataclass(frozen=True)
class Janela:
    """Intervalo (inicio, fim]: o que saiu exatamente em `inicio` pertence à Edição anterior.

    Os instantes ficam em UTC: o Python compara e subtrai `datetime`s de mesmo tzinfo pelo
    relógio de parede, o que erra na hora repetida da virada de outubro.
    """

    inicio: datetime
    fim: datetime
    inicio_semana: datetime  # para Assuntos com `janela: semana` na Edição de Sábado

    def contem(self, quando: datetime, *, semana: bool = False) -> bool:
        quando = _utc(quando)
        return (self.inicio_semana if semana else self.inicio) < quando <= self.fim


def dias_antes(agora: datetime, dias: int) -> datetime:
    """`dias` dias de calendário antes de `agora`, no mesmo horário de Amsterdam."""
    local = _exigir_fuso(agora).astimezone(FUSO)
    # Aritmética de datetime com fuso é de relógio de parede; o offset é recalculado depois.
    return (local.replace(tzinfo=None) - timedelta(days=dias)).replace(tzinfo=FUSO)


def janela_da_edicao(agora: datetime, fim_da_ultima: datetime | None) -> Janela:
    """Janela da Edição gerada `agora`, dado o `janela_fim` da última Edição entregue."""
    fim = _utc(agora)
    teto = _utc(dias_antes(agora, TETO_DIAS))
    if fim_da_ultima is None:
        inicio = _utc(dias_antes(agora, SEM_HISTORICO_DIAS))
    else:
        inicio = min(max(_utc(fim_da_ultima), teto), fim)
    return Janela(inicio=inicio, fim=fim, inicio_semana=_utc(dias_antes(agora, SEMANA_DIAS)))


def fim_da_agenda(agora: datetime) -> date:
    """Último dia da agenda de shows do sábado: o domingo da semana que vem (sábado + 8 dias).
    A agenda vai de hoje até aí; a do sábado seguinte já começa dentro dela, e o que saiu numa
    agenda não volta na outra (`Estado.ja_na_agenda`)."""
    hoje = agora.astimezone(FUSO).date()
    return hoje + timedelta(days=(6 - hoje.weekday()) % 7 + 7)


def fim_dos_shows(agora: datetime, tipo: str) -> date:
    """Até quando os shows valem na Edição `tipo`: no sábado, a agenda (`fim_da_agenda`); na
    Diária, os próximos `SEMANA_DIAS` dias. Mais longe que isso, o show espera chegar perto."""
    if tipo == "sabado":
        return fim_da_agenda(agora)
    return agora.astimezone(FUSO).date() + timedelta(days=SEMANA_DIAS)


def tipo_da_edicao(agora: datetime) -> Literal["diaria", "sabado"]:
    return "sabado" if _exigir_fuso(agora).astimezone(FUSO).weekday() == 5 else "diaria"


def _exigir_fuso(quando: datetime) -> datetime:
    if quando.tzinfo is None:
        raise ValueError(f"datetime sem fuso: {quando!r}")
    return quando


def _utc(quando: datetime) -> datetime:
    return _exigir_fuso(quando).astimezone(UTC)
