"""Novidade: um fato novo sobre um Seguido ou Assunto, já normalizado a partir de uma Fonte."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

TipoNovidade = Literal["jogo", "jogo_hoje", "noticia"]


@dataclass(frozen=True)
class Jogo:
    evento_id: str  # id da ESPN (para o recap em `summary?event=`)
    liga: str  # slug da ESPN: "nba", "eng.1", "bra.1", "uefa.champions"…
    competicao: str  # nome legível: "NBA", "English Premier League"…
    inicio: datetime  # UTC
    horario_definido: bool  # False quando a ESPN ainda não confirmou o horário
    mandante: str
    visitante: str
    mandante_id: str
    visitante_id: str
    encerrado: bool
    placar_mandante: int | None = None
    placar_visitante: int | None = None
    penaltis: tuple[int, int] | None = None  # (mandante, visitante)
    status: str = ""  # descrição da ESPN: "Full Time", "Final Score - After Penalties"…
    nota: str | None = None  # ex.: "NBA Cup - Group Play", "Liverpool win 6-5 on penalties"
    local: str | None = None
    mandante_curto: str | None = None  # "Spurs", "Bulls"
    visitante_curto: str | None = None
    frase: str | None = None  # headline do recap da ESPN (inglês), quando existe
    destaques: str | None = None  # gols por time (futebol) ou cestinhas (NBA)

    @property
    def placar(self) -> str:
        texto = f"{self.mandante} {self.placar_mandante} × {self.placar_visitante} {self.visitante}"
        if self.penaltis:
            texto += f" (pên. {self.penaltis[0]}–{self.penaltis[1]})"
        return texto


@dataclass(frozen=True)
class Cobertura:
    """A mesma história em outra Fonte (passo 2.5)."""

    chave: str
    fonte: str
    veiculo: str
    titulo: str
    url: str | None = None


@dataclass(frozen=True)
class Noticia:
    veiculo: str  # nome da Fonte ("Ars Technica") ou o host do feed
    idioma: str  # "pt", "en", "nl": holandês é traduzido na formatação (spec 5.5)
    resumo: str = ""  # texto puro, cortado; para o Filtro e os embeddings
    tags: tuple[str, ...] = ()  # categorias do feed (o Filtro também olha aqui)
    cobertura: tuple[Cobertura, ...] = ()  # outras Fontes com a mesma história

    @property
    def importancia(self) -> int:
        """Em quantos veículos diferentes a história saiu."""
        return len({self.veiculo, *(c.veiculo for c in self.cobertura)})


@dataclass(frozen=True)
class Novidade:
    chave: str  # deduplicação: a mesma chave nunca é entregue duas vezes
    tipo: TipoNovidade
    assunto: str
    fonte: str  # Fonte.chave
    quando: datetime
    titulo: str  # resumo em texto puro (registro, embeddings); a formatação usa os dados
    url: str | None = None
    seguido: str | None = None
    jogo: Jogo | None = None
    noticia: Noticia | None = None


# --- JSON (acervo) ------------------------------------------------------------------------


def para_dict(n: Novidade) -> dict[str, Any]:
    """Novidade → dict só com tipos de JSON (datas em ISO 8601)."""
    d = asdict(n)
    d["quando"] = n.quando.isoformat()
    if n.jogo:
        d["jogo"]["inicio"] = n.jogo.inicio.isoformat()
    return d


def de_dict(d: dict[str, Any]) -> Novidade:
    d = dict(d)
    d["quando"] = datetime.fromisoformat(d["quando"])
    if d.get("jogo"):
        j = dict(d["jogo"])
        j["inicio"] = datetime.fromisoformat(j["inicio"])
        if j.get("penaltis") is not None:
            j["penaltis"] = tuple(j["penaltis"])
        d["jogo"] = Jogo(**j)
    if d.get("noticia"):
        n = d["noticia"]
        d["noticia"] = Noticia(
            **{
                **n,
                "tags": tuple(n["tags"]),
                "cobertura": tuple(Cobertura(**c) for c in n.get("cobertura", ())),
            }
        )
    return Novidade(**d)
