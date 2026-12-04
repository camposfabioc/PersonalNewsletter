"""Configuração versionada: Assuntos, Seguidos, Fontes, Filtros, prioridade e mapa Assunto × Edição.

O arquivo é YAML (ver `config/assuntos.yaml`). `carregar()` lê e valida; qualquer problema vira
`ErroDeConfiguracao` com uma linha por erro, apontando onde ele está no arquivo.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    ValidationError,
    field_validator,
    model_validator,
)

Edicao = Literal["diaria", "sabado"]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")]

log = logging.getLogger(__name__)


class ErroDeConfiguracao(Exception):
    """A configuração não pôde ser lida ou não passou na validação."""


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Filtro(_Modelo):
    """Termos (regex, sem diferenciar maiúsculas nem acentos) que decidem se um conteúdo vira
    Novidade.

    Um conteúdo passa se não casar com nenhum termo de `excluir`, tiver alguma das `tags` (se
    houver) e casar com algum termo de `incluir` (se houver). Detalhes em `filtro.py`.
    """

    incluir: list[str] = []
    excluir: list[str] = []
    tags: list[str] = []  # categorias exatas do feed; se houver, o conteúdo precisa de uma delas
    # Só no Filtro do Assunto: o título precisa citar um Seguido cujos eventos vão para este
    # Assunto (nome ou apelido); a Novidade fica ligada a ele. Ex.: notícias do Podiuminfo em
    # Shows só de artistas, selos e festivais Seguidos (passo 2.9).
    cita_seguidos: bool = False

    @field_validator("incluir", "excluir")
    @classmethod
    def _regex_valida(cls, termos: list[str]) -> list[str]:
        for termo in termos:
            try:
                re.compile(termo)
            except re.error as e:
                raise ValueError(f"expressão inválida {termo!r}: {e}") from None
        return termos


# --- Fontes -------------------------------------------------------------------------------


class _FonteBase(_Modelo):
    # Só em Fontes de um Seguido: manda as Novidades dessa Fonte para outro Assunto
    # (ex.: o DJ é Seguido em Música, mas os shows dele vão para Shows).
    assunto: Slug | None = None


class FonteEspn(_FonteBase):
    tipo: Literal["espn"]
    esporte: Literal["basketball", "soccer"]
    liga: str  # "nba", ou "all" para todas as competições de futebol
    time: str  # id ou abreviação na ESPN (ex.: "sa", "363")
    # Feeds RSS com relato do jogo em português (ex.: Gazeta Esportiva do time). O título do
    # relato vira a frase do resultado e o link aponta para a matéria.
    relato_rss: list[Annotated[str, Field(pattern=r"^https?://")]] = []

    @property
    def chave(self) -> str:
        return f"espn:{self.esporte}/{self.liga}/{self.time}"


class FonteEspnRodada(_FonteBase):
    """Rodada da liga no fim de semana, só no sábado (passo 2.11)."""

    tipo: Literal["espn_rodada"]
    liga: str = "eng.1"

    @property
    def chave(self) -> str:
        return f"espn_rodada:{self.liga}"


class FonteGematsu(_FonteBase):
    """Datas de lançamento e adiamentos (passo 4.1). No Assunto: todos; num Seguido: só o jogo."""

    tipo: Literal["gematsu"]
    url: Annotated[str, Field(pattern=r"^https?://")] = (
        "https://www.gematsu.com/tag/release-dates/feed"
    )
    plataformas: list[str] = ["PS5", "Switch", "Switch 2"]
    jogo: str | None = None  # padrão: o nome (e os apelidos) do Seguido

    @property
    def chave(self) -> str:
        return f"gematsu:{self.jogo or 'todos'}"


class FonteGithubTrending(_FonteBase):
    """Repositórios em alta no GitHub (Projetos de AI, passo 4.4)."""

    tipo: Literal["github_trending"]
    periodo: Literal["daily", "weekly", "monthly"] = "weekly"

    @property
    def chave(self) -> str:
        return f"github_trending:{self.periodo}"


class FonteRss(_FonteBase):
    tipo: Literal["rss"]
    url: Annotated[str, Field(pattern=r"^https?://")]
    nome: str | None = None
    idioma: Literal["pt", "en", "nl"] = "en"
    filtro: Filtro | None = None  # além do Filtro do Assunto

    @property
    def chave(self) -> str:
        return f"rss:{self.url}"


class FonteDeezer(_FonteBase):
    tipo: Literal["deezer"]
    artista_id: PositiveInt

    @property
    def chave(self) -> str:
        return f"deezer:{self.artista_id}"


class FonteDeezerSelo(_FonteBase):
    tipo: Literal["deezer_selo"]
    selo: Annotated[str, Field(min_length=2)]  # como na Deezer; aceita sufixos ("Diynamic Music")

    @property
    def chave(self) -> str:
        return f"deezer_selo:{self.selo}"


class FonteMusicBrainz(_FonteBase):
    tipo: Literal["musicbrainz"]
    selo_mbid: Annotated[str, Field(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]

    @property
    def chave(self) -> str:
        return f"musicbrainz:{self.selo_mbid}"


class FonteRaArtista(_FonteBase):
    tipo: Literal["ra_artista"]
    artista_id: str

    @property
    def chave(self) -> str:
        return f"ra_artista:{self.artista_id}"


class FonteRaPromotor(_FonteBase):
    """Festival, festa ou selo que organiza eventos (no RA, "promoter")."""

    tipo: Literal["ra_promotor"]
    promotor_id: str

    @property
    def chave(self) -> str:
        return f"ra_promotor:{self.promotor_id}"


class FontePartyflock(_FonteBase):
    """Organização no Partyflock (festivais holandeses fora do RA)."""

    tipo: Literal["partyflock"]
    organizacao_id: Annotated[str, Field(pattern=r"^\d+$")]

    @property
    def chave(self) -> str:
        return f"partyflock:{self.organizacao_id}"


class FonteRaClub(_FonteBase):
    tipo: Literal["ra_club"]
    club_id: str

    @property
    def chave(self) -> str:
        return f"ra_club:{self.club_id}"


Fonte = Annotated[
    FonteEspn
    | FonteEspnRodada
    | FonteRss
    | FonteGematsu
    | FonteGithubTrending
    | FonteDeezer
    | FonteDeezerSelo
    | FonteMusicBrainz
    | FonteRaArtista
    | FonteRaPromotor
    | FontePartyflock
    | FonteRaClub,
    Field(discriminator="tipo"),
]
TIPOS_DE_FONTE = (
    "espn",
    "espn_rodada",
    "rss",
    "gematsu",
    "github_trending",
    "deezer",
    "deezer_selo",
    "musicbrainz",
    "ra_artista",
    "ra_promotor",
    "ra_club",
)


# --- Assuntos e Seguidos ------------------------------------------------------------------


class Participacao(_Modelo):
    """Como um Assunto entra numa Edição."""

    teto: PositiveInt | None = None  # máximo de Novidades do Assunto nessa Edição
    # Games: máximo de lançamentos de jogos (contam à parte do `teto`; sem isto, todos entram)
    teto_lancamentos: PositiveInt | None = None
    so_seguidos: bool = False  # só Novidades de Seguidos (ex.: Games na Diária)
    janela: Literal["desde_ultima", "semana"] = "desde_ultima"


class Assunto(_Modelo):
    nome: str
    emoji: str | None = None  # no cabeçalho da seção
    edicoes: Annotated[dict[Edicao, Participacao], Field(min_length=1)]
    filtro: Filtro = Filtro()
    fontes: list[Fonte] = []
    agrupar: bool = True  # juntar a mesma história de Fontes diferentes (passo 2.5)

    @field_validator("edicoes", mode="before")
    @classmethod
    def _participacao_vazia(cls, valor: Any) -> Any:
        # Permite `diaria:` (nulo) no YAML para "entra com os padrões".
        if isinstance(valor, dict):
            return {k: ({} if v is None or v is True else v) for k, v in valor.items()}
        return valor


Pais = Annotated[str, Field(pattern=r"^([A-Z]{2}|\*)$")]  # ISO 3166-1 alfa-2, ou "*" = todos


class Seguido(_Modelo):
    id: Slug
    nome: str
    assunto: Slug
    instagram: str | None = None  # @ de origem na triagem, sem o "@"
    apelidos: list[str] = []  # outras grafias do nome em notícias ("Mano Le Tough", "ADE")
    paises: Annotated[list[Pais], Field(min_length=1)] = ["NL"]  # onde os shows/eventos valem
    fontes: list[Fonte] = []

    def acompanha_pais(self, pais: str) -> bool:
        return "*" in self.paises or pais.upper() in self.paises

    def assunto_da(self, fonte: _FonteBase) -> str:
        return fonte.assunto or self.assunto


class Config(_Modelo):
    orcamento_minutos: dict[Edicao, PositiveInt]
    prioridade: list[Slug]  # ordem inicial dos Assuntos, do mais para o menos importante
    assuntos: dict[Slug, Assunto]
    seguidos: list[Seguido] = []

    @field_validator("orcamento_minutos")
    @classmethod
    def _orcamento_completo(cls, valor: dict[str, int]) -> dict[str, int]:
        faltando = [e for e in ("diaria", "sabado") if e not in valor]
        if faltando:
            raise ValueError(f"falta o orçamento de: {', '.join(faltando)}")
        return valor

    @model_validator(mode="after")
    def _referencias(self) -> Config:
        problemas: list[str] = []

        vistos: set[str] = set()
        for a in self.prioridade:
            if a in vistos:
                problemas.append(f"prioridade: Assunto '{a}' aparece mais de uma vez")
            vistos.add(a)
            if a not in self.assuntos:
                problemas.append(f"prioridade: Assunto '{a}' não existe em `assuntos`")
        for a in self.assuntos:
            if a not in vistos:
                problemas.append(f"prioridade: falta o Assunto '{a}'")

        for a_id, assunto in self.assuntos.items():
            for i, fonte in enumerate(assunto.fontes):
                if fonte.assunto is not None:
                    problemas.append(
                        f"assuntos.{a_id}.fontes[{i}]: `assunto` só vale em Fontes de Seguidos"
                    )
                filtro = getattr(fonte, "filtro", None)
                if filtro is not None and filtro.cita_seguidos:
                    problemas.append(
                        f"assuntos.{a_id}.fontes[{i}]: `cita_seguidos` só vale no Filtro do Assunto"
                    )

        ids: set[str] = set()
        for s in self.seguidos:
            if s.id in ids:
                problemas.append(f"seguidos: id '{s.id}' repetido")
            ids.add(s.id)
            if s.assunto not in self.assuntos:
                problemas.append(f"Seguido '{s.id}': Assunto '{s.assunto}' não existe")
            for i, fonte in enumerate(s.fontes):
                if fonte.assunto is not None and fonte.assunto not in self.assuntos:
                    problemas.append(
                        f"Seguido '{s.id}', fontes[{i}]: Assunto '{fonte.assunto}' não existe"
                    )

        if problemas:
            raise ValueError("\n".join(problemas))
        return self

    def seguidos_do(self, assunto_id: str) -> list[Seguido]:
        return [s for s in self.seguidos if s.assunto == assunto_id]

    def seguidos_com_eventos_em(self, assunto_id: str) -> list[Seguido]:
        """Seguidos do Assunto e os que mandam alguma Fonte para ele (o DJ de Música cujos
        shows vão para Shows)."""
        return [
            s
            for s in self.seguidos
            if s.assunto == assunto_id or any(f.assunto == assunto_id for f in s.fontes)
        ]


# --- Carregamento -------------------------------------------------------------------------


class _LoaderSemChaveRepetida(yaml.SafeLoader):
    """SafeLoader que recusa chaves repetidas (o padrão do PyYAML fica com a última, calado)."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        vistas: set[Any] = set()
        for chave_node, _ in node.value:
            chave = self.construct_object(chave_node, deep=deep)
            if chave in vistas:
                raise yaml.constructor.ConstructorError(
                    None, None, f"chave repetida {chave!r}", chave_node.start_mark
                )
            vistas.add(chave)
        return super().construct_mapping(node, deep=deep)


def _ler_yaml(caminho: Path) -> Any:
    try:
        return yaml.load(caminho.read_text(encoding="utf-8"), Loader=_LoaderSemChaveRepetida)
    except OSError as e:
        raise ErroDeConfiguracao(f"{caminho}: não consegui ler o arquivo: {e}") from None
    except yaml.YAMLError as e:
        raise ErroDeConfiguracao(f"{caminho}: YAML inválido: {e}") from None


def carregar(caminho: Path | str, seguidos: Path | str | None = None) -> Config:
    """Lê e valida a configuração.

    Os Assuntos e Filtros ficam em `caminho`. Os Seguidos (pessoais, fora do git) vêm de
    `seguidos` ou, se omitido, de um `seguidos.yaml` ao lado de `caminho`, quando existir.
    """
    caminho = Path(caminho)
    dados = _ler_yaml(caminho)
    if not isinstance(dados, dict):
        raise ErroDeConfiguracao(f"{caminho}: o arquivo deve ser um mapa YAML no nível de cima")
    arquivo_seguidos = Path(seguidos) if seguidos else caminho.with_name("seguidos.yaml")
    if "seguidos" not in dados and (seguidos or arquivo_seguidos.exists()):
        extra = _ler_yaml(arquivo_seguidos)
        if not isinstance(extra, dict) or set(extra) - {"seguidos"}:
            raise ErroDeConfiguracao(f"{arquivo_seguidos}: deve ter só a chave `seguidos`")
        dados["seguidos"] = extra.get("seguidos") or []
    try:
        cfg = Config.model_validate(dados)
    except ValidationError as e:
        linhas = "\n".join(f"  - {linha}" for linha in _descrever_erros(e, dados))
        raise ErroDeConfiguracao(f"{caminho}: configuração inválida:\n{linhas}") from None
    if not cfg.seguidos:
        log.warning("nenhum Seguido: copie config/seguidos.example.yaml para config/seguidos.yaml")
    return cfg


def _descrever_erros(erro: ValidationError, dados: Any) -> list[str]:
    linhas: list[str] = []
    for e in erro.errors():
        mensagem = _mensagem(e)
        if not e["loc"]:  # erro do validador de referências: já vem com a localização
            linhas.extend(mensagem.splitlines())
        else:
            linhas.append(f"{_onde(e['loc'], dados)}: {mensagem}")
    return linhas


def _mensagem(e: dict[str, Any]) -> str:
    match e["type"]:
        case "missing":
            return "campo obrigatório"
        case "extra_forbidden":
            return "campo desconhecido"
        case "union_tag_not_found":
            return f"Fonte sem `tipo` (válidos: {', '.join(TIPOS_DE_FONTE)})"
        case "union_tag_invalid":
            return (
                f"tipo de Fonte desconhecido {e['input'].get('tipo')!r} "
                f"(válidos: {', '.join(TIPOS_DE_FONTE)})"
            )
        case "value_error":
            return e["msg"].removeprefix("Value error, ")
        case _:
            return e["msg"]


def _onde(loc: tuple[Any, ...], dados: Any) -> str:
    """Caminho legível até o erro, com o nome dos itens de lista (ex.: `seguidos[2] (Chelsea)`)."""
    partes: list[str] = []
    atual = dados
    for parte in loc:
        if isinstance(parte, int):
            texto = f"[{parte}]"
            atual = atual[parte] if isinstance(atual, list) and parte < len(atual) else None
            if isinstance(atual, dict) and (rotulo := atual.get("nome") or atual.get("id")):
                texto += f" ({rotulo})"
            partes.append(texto)
            continue
        if isinstance(atual, dict) and parte not in atual and parte == atual.get("tipo"):
            continue  # pydantic põe a tag da união discriminada no caminho
        partes.append(f".{parte}" if partes else str(parte))
        atual = atual.get(parte) if isinstance(atual, dict) else None
    return "".join(partes)
