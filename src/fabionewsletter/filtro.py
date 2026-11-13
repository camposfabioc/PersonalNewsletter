"""Filtro de Assunto (spec 7, passo 3): termos de inclusão e exclusão sobre o conteúdo.

Os termos são regex comparados sem diferenciar maiúsculas **nem acentos** (o texto e os termos
perdem os acentos antes), então `bonus` casa com "bônus" e `transferencia` com "Transferência".

- `excluir` olha **só a manchete** (título + tags): o resumo de um alerta de voo internacional
  cita trechos nacionais de passagem, e isso não pode derrubar o item.
- `tags` exige uma das categorias do feed, comparada inteira ("Research" não casa com a palavra
  "research" num resumo). Serve a feeds com categorias boas (OpenAI, Simon Willison).
- `incluir` olha a manchete **e o resumo**: mais contexto ajuda a dizer se o conteúdo é do
  Assunto ("desconto em passagens" só vira "no resgate com pontos" no resumo).

O Filtro do Assunto vale para o que vem das Fontes do próprio Assunto. Novidade de um Seguido
não passa por ele: o leitor já escolheu acompanhar aquele Seguido. O Filtro de uma Fonte
(`FonteRss.filtro`) vale sempre.

`cita_seguidos` (só no Filtro do Assunto) exige que o **título** cite, como palavra inteira, o
nome ou um apelido de um Seguido com eventos no Assunto; o nome mais longo ganha ("Amsterdam
Dance Event" antes de "ADE"). A Novidade sai ligada a esse Seguido. Só o título: o resumo de um
anúncio cita casas e outros artistas de passagem.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import replace
from functools import lru_cache

from .config import Config, Filtro
from .novidade import Novidade


def passa(filtro: Filtro | None, titulo: str, resumo: str = "", tags: Sequence[str] = ()) -> bool:
    return filtro is None or not motivo(filtro, titulo, resumo, tags).startswith(
        ("excluído", "descartado")
    )


def motivo(filtro: Filtro, titulo: str, resumo: str = "", tags: Sequence[str] = ()) -> str:
    """A decisão e o que a causou (para depurar termos no YAML)."""
    manchete = sem_acento("\n".join([titulo, " · ".join(tags)]))
    for termo, regex in zip(filtro.excluir, _compilado(tuple(filtro.excluir)), strict=True):
        if regex.search(manchete):
            return f"excluído por {termo!r}"
    if filtro.tags:
        exigidas = {_tag(t) for t in filtro.tags}
        if not exigidas & {_tag(t) for t in tags}:
            return "descartado: sem nenhuma das tags exigidas"
    if not filtro.incluir:
        return "passa (sem termos de inclusão)"
    tudo = f"{manchete}\n{sem_acento(resumo)}"
    for termo, regex in zip(filtro.incluir, _compilado(tuple(filtro.incluir)), strict=True):
        if regex.search(tudo):
            return f"incluído por {termo!r}"
    return "descartado: nenhum termo de inclusão casou"


def partes(n: Novidade) -> tuple[str, str, tuple[str, ...]]:
    """(título, resumo, tags) de uma Novidade, na ordem que `passa` recebe."""
    if n.noticia is None:
        return n.titulo, "", ()
    return n.titulo, n.noticia.resumo, n.noticia.tags


def filtrar(novidades: Iterable[Novidade], cfg: Config) -> list[Novidade]:
    """Aplica o Filtro do Assunto às Novidades que não são de Seguidos."""
    saida = []
    for n in novidades:
        if n.seguido is not None:
            saida.append(n)
            continue
        filtro = cfg.assuntos[n.assunto].filtro
        if not passa(filtro, *partes(n)):
            continue
        if filtro.cita_seguidos:
            citado = seguido_citado(n.titulo, cfg, n.assunto)
            if citado is None:
                continue
            n = replace(n, seguido=citado)
        saida.append(n)
    return saida


def seguido_citado(titulo: str, cfg: Config, assunto_id: str) -> str | None:
    """Id do Seguido com eventos no Assunto cujo nome (ou apelido) aparece no título."""
    texto = sem_acento(titulo)
    for nome, seguido_id in _nomes(cfg, assunto_id):
        if re.search(rf"(?<!\w){re.escape(nome)}(?!\w)", texto, re.IGNORECASE):
            return seguido_id
    return None


def _nomes(cfg: Config, assunto_id: str) -> list[tuple[str, str]]:
    nomes = [
        (sem_acento(nome), s.id)
        for s in cfg.seguidos_com_eventos_em(assunto_id)
        for nome in (s.nome, *s.apelidos)
    ]
    return sorted(nomes, key=lambda par: -len(par[0]))


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _tag(tag: str) -> str:
    return sem_acento(tag).strip().casefold()


@lru_cache(maxsize=256)
def _compilado(termos: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(sem_acento(t), re.IGNORECASE) for t in termos)
