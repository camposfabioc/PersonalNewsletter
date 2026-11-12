"""Filtro de Assunto (spec 7, passo 3): termos de inclusão e exclusão sobre o conteúdo.

Os termos são regex comparados sem diferenciar maiúsculas **nem acentos** (o texto e os termos
perdem os acentos antes), então `bonus` casa com "bônus" e `transferencia` com "Transferência".

- `incluir` olha a manchete (título + tags) **e o resumo**: mais contexto ajuda a dizer se o
  conteúdo é do Assunto ("desconto em passagens" só vira "no resgate com pontos" no resumo).
- `excluir` olha **só a manchete**: o resumo de um alerta de voo internacional cita trechos
  nacionais de passagem, e isso não pode derrubar o item.

O Filtro do Assunto vale para o que vem das Fontes do próprio Assunto. Novidade de um Seguido
não passa por ele: o leitor já escolheu acompanhar aquele Seguido. O Filtro de uma Fonte
(`FonteRss.filtro`) vale sempre.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache

from .config import Config, Filtro
from .novidade import Novidade


def passa(filtro: Filtro | None, manchete: str, resumo: str = "") -> bool:
    return filtro is None or motivo(filtro, manchete, resumo).startswith(("incluído", "passa"))


def motivo(filtro: Filtro, manchete: str, resumo: str = "") -> str:
    """A decisão e o termo que a causou (para depurar termos no YAML)."""
    manchete = sem_acento(manchete)
    tudo = f"{manchete}\n{sem_acento(resumo)}"
    for termo, regex in zip(filtro.excluir, _compilado(tuple(filtro.excluir)), strict=True):
        if regex.search(manchete):
            return f"excluído por {termo!r}"
    if not filtro.incluir:
        return "passa (sem termos de inclusão)"
    for termo, regex in zip(filtro.incluir, _compilado(tuple(filtro.incluir)), strict=True):
        if regex.search(tudo):
            return f"incluído por {termo!r}"
    return "descartado: nenhum termo de inclusão casou"


def manchete_e_resumo(n: Novidade) -> tuple[str, str]:
    if n.noticia is None:
        return n.titulo, ""
    return "\n".join([n.titulo, " · ".join(n.noticia.tags)]), n.noticia.resumo


def filtrar(novidades: Iterable[Novidade], cfg: Config) -> list[Novidade]:
    """Aplica o Filtro do Assunto às Novidades que não são de Seguidos."""
    return [
        n
        for n in novidades
        if n.seguido is not None or passa(cfg.assuntos[n.assunto].filtro, *manchete_e_resumo(n))
    ]


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


@lru_cache(maxsize=256)
def _compilado(termos: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(sem_acento(t), re.IGNORECASE) for t in termos)
