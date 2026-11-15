"""Hype de lançamentos de jogos: quem aparece mais na imprensa (spec 5.4).

O Gematsu traz ~65 lançamentos por semana, a maioria indie. Para o sábado escolher os 5 mais
famosos, o "hype" de um jogo é em **quantos veículos diferentes** os feeds de Games o citaram
no título durante a semana (o acervo guarda tudo, inclusive o que o Filtro de Games descarta).
Sinal barato, determinístico e que só depende do que já se coleta: God of War e Nintendo
vendem manchete em todo lugar; um indie de nicho fica no Gematsu.

O nome casa inteiro ou, se tem subtítulo, só a parte antes de ":" ou " – " ("God of War: Sons of
Sparta" também conta as notícias que dizem "God of War"). Nomes com menos de `MINIMO_DE_LETRAS`
não são procurados (casariam com qualquer coisa).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

from .novidade import Novidade, normalizar

MINIMO_DE_LETRAS = 5


def aplicar(novidades: Sequence[Novidade], noticias: Iterable[Novidade]) -> list[Novidade]:
    """Preenche `lancamento_jogo.hype` dos lançamentos com o nº de veículos que citam o jogo.
    `noticias`: os candidatos de notícia da semana (antes do Filtro)."""
    lancamentos = [n for n in novidades if n.lancamento_jogo]
    if not lancamentos:
        return list(novidades)
    titulos = [
        (f"-{normalizar(n.titulo)}-", n.noticia.veiculo)
        for n in noticias
        if n.tipo == "noticia" and n.noticia
    ]
    saida = []
    for n in novidades:
        if n.lancamento_jogo:
            hype = _veiculos_que_citam(n.lancamento_jogo.jogo, n.assunto, titulos)
            n = replace(n, lancamento_jogo=replace(n.lancamento_jogo, hype=hype))
        saida.append(n)
    return saida


def _veiculos_que_citam(jogo: str, assunto: str, titulos: list[tuple[str, str]]) -> int:
    nomes = {normalizar(jogo), normalizar(re.split(r"\s*(?::|–|—)\s*", jogo)[0])}
    nomes = {f"-{nome}-" for nome in nomes if len(nome.replace("-", "")) >= MINIMO_DE_LETRAS}
    return len({veiculo for texto, veiculo in titulos if any(nome in texto for nome in nomes)})
