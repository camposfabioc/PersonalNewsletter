"""Fonte Gematsu: anúncios de data de lançamento e adiamentos de jogos (passo 4.1).

Feed `gematsu.com/tag/release-dates/feed` (~10/dia). Os títulos são quase padronizados:
"Dome Keeper coming to PS5, Switch on December 14", "The Road of Dust and Sorrow delayed to
February 19, 2027", "Romancing SaGa 3 release date moved up to February 4, 2027", "Herdling –
Nintendo Switch 2 Edition now available". As tags trazem as plataformas e o nome do jogo.

- Fica o que sai em alguma das `plataformas` da Fonte (padrão: PS5, Switch, Switch 2) e não é
  só no Japão. DLC e atualizações caem no Filtro de Games (já no YAML).
- Fonte do Assunto: todos os lançamentos. Fonte de um Seguido (`jogo` ou o nome do Seguido):
  só os desse jogo. A chave é a mesma da notícia do Gematsu geral (o mesmo artigo), então o
  artigo chega uma vez, como lançamento, e ligado ao Seguido quando é de um.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

import httpx

from ..config import FonteGematsu, Seguido
from ..janela import Janela
from ..novidade import LancamentoJogo, Novidade
from .rss import Entrada, buscar_entradas, identidade_da_url, url_limpa

URL = "https://www.gematsu.com/tag/release-dates/feed"
PLATAFORMAS = ("PS5", "Switch 2", "Switch", "Xbox Series", "PC", "PS4", "Xbox One")
_NOMES_DOS_MESES = (
    "january february march april may june july august september october november december"
)
MESES = {m: i for i, m in enumerate(_NOMES_DOS_MESES.split(), start=1)}
_DATA = re.compile(r"\b(" + "|".join(MESES) + r")\s+(\d{1,2})(?:,\s*(\d{4}))?", re.IGNORECASE)
# (regex, situação); a primeira que casar vale.
_SITUACOES = [
    (re.compile(r"\bdelayed (?:to|until) (?P<d>.+)", re.I), "adiado"),
    (re.compile(r"\brelease date moved up to (?P<d>.+)", re.I), "antecipado"),
    (re.compile(r"\b(?:now available|out now|is out)\b", re.I), "disponivel"),
    (re.compile(r"\blaunches (?:in early access )?(?:on )?(?P<d>.+)", re.I), "lanca"),
    (re.compile(r"\bcoming to .+? (?:on|in) (?P<d>.+)", re.I), "lanca"),
    (re.compile(r"\brelease date (?:set for|announced:?) (?P<d>.+)", re.I), "lanca"),
]


def coletar(
    fonte: FonteGematsu,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    ler: Callable[..., list[Entrada]] = buscar_entradas,
) -> list[Novidade]:
    assunto = seguido.assunto_da(fonte) if seguido else fonte.assunto
    if assunto is None:
        raise ValueError(f"{fonte.chave}: Fonte sem Assunto")
    nomes = _nomes(fonte, seguido)
    novidades = []
    for e in ler(http, fonte.url):
        if not janela.contem(e.publicado):
            continue
        lancamento = interpretar(e.titulo, e.tags, e.publicado.date())
        if lancamento is None or not set(lancamento.plataformas) & set(fonte.plataformas):
            continue
        if nomes and not any(_cita(nome, lancamento.jogo) for nome in nomes):
            continue
        url = url_limpa(e.url)
        novidades.append(
            Novidade(
                chave=f"noticia:{identidade_da_url(url)}",
                tipo="lancamento_jogo",
                assunto=assunto,
                fonte=fonte.chave,
                quando=e.publicado,
                titulo=e.titulo,
                url=url,
                seguido=seguido.id if seguido else None,
                lancamento_jogo=lancamento,
            )
        )
    return novidades


def interpretar(titulo: str, tags: tuple[str, ...], publicado: date) -> LancamentoJogo | None:
    """Jogo, situação, data e plataformas a partir do título e das tags. None se o título não
    é de data de lançamento ou se o lançamento é só no Japão."""
    titulo = _aspas(titulo)
    if re.search(r"\bin japan\b", titulo, re.I):
        return None
    achado = next(((m, sit) for regex, sit in _SITUACOES if (m := regex.search(titulo))), None)
    if achado is None:
        return None
    m, situacao = achado
    texto = (m.groupdict().get("d") or "").strip()
    data = _data(texto, publicado) if texto else (publicado if situacao == "disponivel" else None)
    return LancamentoJogo(
        jogo=_jogo(titulo, tags, m.start()),
        situacao=situacao,
        data=data,
        data_texto=re.split(r"\s+(?:for|alongside|with)\s+|;", texto)[0].strip(" .,"),
        plataformas=tuple(p for p in PLATAFORMAS if p in tags),
    )


def _jogo(titulo: str, tags: tuple[str, ...], fim: int) -> str:
    """A tag que abre o título é o nome do jogo; senão, o começo do título até a situação."""
    candidatos = [t for t in tags if titulo.lower().startswith(_aspas(t).lower())]
    if candidatos:
        return max(candidatos, key=len)
    inicio = re.split(r"\s+(?:for|–|-)\s+", titulo[:fim])[0]
    return inicio.strip(" ,")


def _data(texto: str, publicado: date) -> date | None:
    m = _DATA.search(texto)
    if not m:
        return None
    mes, dia = MESES[m.group(1).lower()], int(m.group(2))
    ano = int(m.group(3)) if m.group(3) else publicado.year
    try:
        data = date(ano, mes, dia)
    except ValueError:
        return None
    if not m.group(3) and data < publicado:  # "January 18" anunciado em novembro
        data = data.replace(year=ano + 1)
    return data


def _nomes(fonte: FonteGematsu, seguido: Seguido | None) -> list[str]:
    if fonte.jogo:
        return [fonte.jogo]
    if seguido:
        return [seguido.nome, *seguido.apelidos]
    return []


def _cita(nome: str, jogo: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(_aspas(nome))}(?!\w)", _aspas(jogo), re.I))


def _aspas(texto: str) -> str:
    return texto.replace("’", "'").replace("‘", "'")
