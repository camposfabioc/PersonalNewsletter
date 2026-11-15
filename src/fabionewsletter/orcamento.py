"""Pontuação, tetos e Orçamento de Leitura (passo 2.6; spec 5.3, 5.4 e 7.5–7.6).

1. **Pontuar** dentro de cada Assunto: primeiro Novidades de Seguidos (os de mais 👍 antes),
   depois importância (em quantos veículos a história saiu, mais a afinidade com o que o leitor
   curtiu, ±1 no máximo) e, no empate, a mais recente. É a ordem de exibição.
2. **Teto** por Assunto na Edição (`teto` no YAML: AI 5/dia, Games 5 no sábado…): o que passa
   do teto fica omitido. Os lançamentos de games (`FORA_DO_TETO`) não disputam o teto das
   notícias: vêm além delas (passo 4.1) e têm teto próprio, `teto_lancamentos` (sem ele, todos
   entram). Entre lançamentos vale o hype (`hype.py`): os mais citados na imprensa; no empate,
   o que sai primeiro.
3. **Orçamento**: percorre os Assuntos na ordem de prioridade e inclui enquanto cabe; o que não
   cabe é omitido (um item longo não impede que um curto depois dele entre). A primeira
   Novidade sempre entra.

Tempo de leitura estimado: palavras a `PALAVRAS_POR_MINUTO` + `SEGUNDOS_POR_ITEM` por Novidade
(bater o olho e decidir se clica). Só palavras deixaria caber ~70 títulos em 5 minutos.
Constantes a ajustar na semana de observação (2.12).

Omitidas não contam como entregues: o resumo de AI do sábado ("o que ficou de fora") pode
trazê-las, e o botão "ver o resto" (3.5) as envia.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from .config import Config
from .novidade import Novidade
from .preferencias import Preferencias

FORA_DO_TETO = frozenset({"lancamento_jogo"})
PALAVRAS_POR_MINUTO = 200
SEGUNDOS_POR_ITEM = 4.0


@dataclass
class Corte:
    escolhidas: list[Novidade] = field(default_factory=list)  # na ordem de exibição
    omitidas: list[Novidade] = field(default_factory=list)  # na ordem de prioridade
    segundos: float = 0.0  # tempo estimado das escolhidas


def cortar(
    novidades: Sequence[Novidade],
    cfg: Config,
    tipo: str,
    preferencias: Preferencias | None = None,
) -> Corte:
    """`cfg.prioridade` já vem reordenada pelas Preferências (`Preferencias.aplicar`)."""
    preferencias = preferencias or Preferencias()
    corte = Corte()
    limite = cfg.orcamento_minutos[tipo] * 60
    for assunto_id in _ordem_dos_assuntos(novidades, cfg):
        itens = sorted(
            (n for n in novidades if n.assunto == assunto_id),
            key=lambda n: _pontuacao(n, preferencias),
        )
        participacao = cfg.assuntos[assunto_id].edicoes.get(tipo)
        teto = participacao.teto if participacao and participacao.teto else len(itens)
        teto_lanc = participacao.teto_lancamentos if participacao else None
        no_teto = lancamentos = 0
        for n in itens:
            custo = segundos_de_leitura(n)
            cabe = corte.segundos + custo <= limite or not corte.escolhidas
            if n.tipo in FORA_DO_TETO:
                dentro_do_teto = teto_lanc is None or lancamentos < teto_lanc
                lancamentos += 1
            else:
                dentro_do_teto = no_teto < teto
                no_teto += 1
            if dentro_do_teto and cabe:
                corte.escolhidas.append(n)
                corte.segundos += custo
            else:
                corte.omitidas.append(n)
    return corte


def segundos_de_leitura(n: Novidade) -> float:
    textos = [n.titulo]
    if n.jogo:
        textos += [n.jogo.frase or "", n.jogo.destaques or ""]
    palavras = sum(len(t.split()) for t in textos)
    return palavras * 60 / PALAVRAS_POR_MINUTO + SEGUNDOS_POR_ITEM


def _pontuacao(n: Novidade, preferencias: Preferencias) -> tuple:
    if n.projeto:  # Projetos de AI: estrelas ganhas na semana
        importancia = n.projeto.estrelas_periodo
    elif n.lancamento_jogo:  # lançamentos de games: veículos que citaram o jogo
        importancia = n.lancamento_jogo.hype
    else:
        importancia = n.noticia.importancia if n.noticia else 1
    # sorted() é crescente: negativos põem o maior primeiro
    # Desempate: a mais recente; lançamento de jogo: o que sai primeiro (sem data, por último).
    if n.lancamento_jogo:
        desempate = float((n.lancamento_jogo.data or date.max).toordinal())
    else:
        desempate = -n.quando.timestamp()
    return (
        n.seguido is None,
        -preferencias.peso_do_seguido(n),
        -(importancia + preferencias.afinidade(n)),
        desempate,
    )


def _ordem_dos_assuntos(novidades: Sequence[Novidade], cfg: Config) -> list[str]:
    presentes = {n.assunto for n in novidades}
    return [a for a in cfg.prioridade if a in presentes]


def aviso_de_omitidas(n: int) -> str:
    return f"+{n} novidade omitida" if n == 1 else f"+{n} novidades omitidas"
