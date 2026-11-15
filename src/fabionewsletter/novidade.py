"""Novidade: um fato novo sobre um Seguido ou Assunto, já normalizado a partir de uma Fonte."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

TipoNovidade = Literal[
    "jogo",
    "jogo_hoje",
    "jogo_rodada",
    "noticia",
    "lancamento",
    "lancamento_jogo",
    "show",
    "projeto",
]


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
    titulo_traduzido: str | None = None  # holandês → inglês, só para exibir (passo 4.3)

    @property
    def importancia(self) -> int:
        """Em quantos veículos diferentes a história saiu."""
        return len({self.veiculo, *(c.veiculo for c in self.cobertura)})


@dataclass(frozen=True)
class Lancamento:
    """Lançamento musical (Deezer, passos 2.7 e 2.7c; MusicBrainz, 2.7b)."""

    album_id: str  # id do álbum na Deezer ou do release no MusicBrainz
    titulo: str
    tipo: str  # nos nomes da Deezer (record_type): single, ep, album, compile
    artistas: tuple[str, ...]  # créditos principais
    data: date
    selo: str | None = None


@dataclass(frozen=True)
class LancamentoJogo:
    """Data de lançamento ou adiamento de um jogo (Gematsu, passo 4.1)."""

    jogo: str
    situacao: str  # "lanca", "adiado", "antecipado", "disponivel"
    data: date | None  # None quando o anúncio não traz um dia ("later in 2027")
    data_texto: str  # como veio no título ("December 10", "January 18, 2027")
    plataformas: tuple[str, ...] = ()
    hype: int = 0  # veículos que citaram o jogo na semana; preenchido na Edição (hype.py)


@dataclass(frozen=True)
class Projeto:
    """Repositório em alta no GitHub (passo 4.4)."""

    repo: str  # "dono/nome"
    descricao: str
    estrelas_periodo: int  # ganhas no período do Trending (semana)
    estrelas: int = 0
    linguagem: str | None = None


@dataclass(frozen=True)
class Show:
    """Evento do Resident Advisor (passo 2.8): show de artista, festival, festa ou noite de club."""

    evento_id: str
    titulo: str  # título do evento no RA
    data: date  # dia de início, na hora local do evento
    fim: date
    local: str  # venue ("TBA" quando não divulgado)
    cidade: str  # área do RA ("Amsterdam", "All" = país inteiro)
    pais: str  # código do RA ("NL", "ES"; quase sempre ISO, "UK" e "TK" não)
    pais_nome: str  # nome em inglês, como vem do RA
    artistas: tuple[tuple[str, str], ...] = ()  # line-up: (id no RA, nome)
    festival: bool = False


def normalizar(texto: str) -> str:
    """Sem acento nem maiúsculas; qualquer outro caractere vira "-" (o MusicBrainz grafa "TB‐203"
    com hífen Unicode, a Deezer com "-")."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


def chave_de_lancamento(titulo: str, dia: date) -> str:
    """Título normalizado + data, sem o artista: o mesmo lançamento visto em vários Seguidos (e na
    Deezer e no MusicBrainz) tem a mesma chave."""
    return f"lancamento:{normalizar(titulo)}:{dia.isoformat()}"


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
    lancamento: Lancamento | None = None
    show: Show | None = None
    lancamento_jogo: LancamentoJogo | None = None
    projeto: Projeto | None = None

    @property
    def expira(self) -> datetime | None:
        """Até quando a candidata fica no acervo mesmo velha: o show, até acontecer (ver
        `acervo.py`)."""
        if self.show is None:
            return None
        return datetime.combine(
            self.show.fim + timedelta(days=1), time(0), tzinfo=self.quando.tzinfo
        )


# --- JSON (acervo) ------------------------------------------------------------------------


def para_dict(n: Novidade) -> dict[str, Any]:
    """Novidade → dict só com tipos de JSON (datas em ISO 8601)."""
    d = asdict(n)
    d["quando"] = n.quando.isoformat()
    if n.jogo:
        d["jogo"]["inicio"] = n.jogo.inicio.isoformat()
    if n.lancamento:
        d["lancamento"]["data"] = n.lancamento.data.isoformat()
    if n.lancamento_jogo and n.lancamento_jogo.data:
        d["lancamento_jogo"]["data"] = n.lancamento_jogo.data.isoformat()
    if n.show:
        d["show"]["data"] = n.show.data.isoformat()
        d["show"]["fim"] = n.show.fim.isoformat()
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
    if d.get("lancamento"):
        lan = d["lancamento"]
        d["lancamento"] = Lancamento(
            **{**lan, "artistas": tuple(lan["artistas"]), "data": date.fromisoformat(lan["data"])}
        )
    if d.get("projeto"):
        d["projeto"] = Projeto(**d["projeto"])
    if d.get("lancamento_jogo"):
        lj = d["lancamento_jogo"]
        d["lancamento_jogo"] = LancamentoJogo(
            **{
                **lj,
                "data": date.fromisoformat(lj["data"]) if lj.get("data") else None,
                "plataformas": tuple(lj["plataformas"]),
            }
        )
    if d.get("show"):
        sh = d["show"]
        d["show"] = Show(
            **{
                **sh,
                "data": date.fromisoformat(sh["data"]),
                "fim": date.fromisoformat(sh["fim"]),
                "artistas": tuple(tuple(a) for a in sh["artistas"]),
            }
        )
    return Novidade(**d)
