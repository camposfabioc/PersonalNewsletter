"""Formatação da Edição em HTML do Telegram (spec 5.4 e 5.5).

Uma mensagem por Assunto, na ordem de prioridade; Novidades numeradas por mensagem (os números
são os botões de Feedback do passo 3.2). Seção vazia some; Edição vazia vira uma linha.

Os eventos de clubs (Resident Advisor, `ra_club:`) saem numa mensagem à parte, depois da do
Assunto ("🎵 Música · Clubs"), cada um com o line-up embaixo. No sábado, os shows e os clubs
são uma agenda e levam o subtítulo "Agenda até dom 22/11" (`janela.fim_da_agenda`); os shows de
DJs Seguidos confirmados na semana para depois dessa data saem embaixo, em "Novos anúncios da
semana". Na Diária são anúncios novos, de qualquer data, com o subtítulo "Novos anúncios".
"""

from __future__ import annotations

import html
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from .config import Config
from .janela import FUSO, fim_da_agenda, tipo_da_edicao
from .novidade import Novidade, normalizar
from .telegram import escapar

EDICAO_VAZIA = "Nada novo hoje ✌️"
TIPOS_DE_LANCAMENTO = {"single": "single", "ep": "EP", "album": "álbum", "compile": "coletânea"}
DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
# Códigos do RA (quase ISO); fora daqui vale o nome em inglês que vem do RA.
PAISES = {
    "AR": "Argentina", "AT": "Áustria", "BE": "Bélgica", "BR": "Brasil", "CH": "Suíça",
    "CO": "Colômbia", "CZ": "Tchéquia", "DE": "Alemanha", "DK": "Dinamarca", "ES": "Espanha",
    "FR": "França", "HU": "Hungria", "IE": "Irlanda", "IT": "Itália", "LI": "Liechtenstein",
    "LU": "Luxemburgo", "MX": "México", "PL": "Polônia", "PT": "Portugal", "SI": "Eslovênia",
    "SK": "Eslováquia", "TK": "Turquia", "UK": "Reino Unido", "US": "EUA",
}  # fmt: skip
RECUO = "   "
LINEUP_MAXIMO = 5  # nomes do line-up de um club (na ordem de destaque do RA) + os Seguidos


@dataclass(frozen=True)
class Mensagem:
    assunto: str | None  # None na Edição vazia
    texto: str
    novidades: tuple[Novidade, ...]  # novidades[i] é o item número i + 1


def formatar_edicao(
    novidades: Iterable[Novidade],
    cfg: Config,
    agora: datetime,
    rodape: Sequence[str] = (),
) -> list[Mensagem]:
    """`rodape`: avisos já redigidos (ex.: Fontes falhando), na última mensagem."""
    por_assunto: dict[str, list[Novidade]] = {}
    for n in novidades:
        por_assunto.setdefault(n.assunto, []).append(n)

    agenda_ate = None
    if tipo_da_edicao(agora) == "sabado":
        agenda_ate = fim_da_agenda(agora)
        subtitulo_dos_shows = f"Agenda até {DIAS[agenda_ate.weekday()]} {agenda_ate:%d/%m}"
    else:
        subtitulo_dos_shows = "Novos anúncios"
    mensagens = []
    for assunto_id in cfg.prioridade:
        itens = por_assunto.get(assunto_id)
        if not itens:
            continue
        clubs = [n for n in itens if _de_club(n)]
        resto = [n for n in itens if not _de_club(n)]
        if resto:
            mensagens.append(
                _mensagem(assunto_id, resto, cfg, agora, subtitulo_dos_shows, agenda_ate=agenda_ate)
            )
        if clubs:
            mensagens.append(
                _mensagem(
                    assunto_id,
                    clubs,
                    cfg,
                    agora,
                    subtitulo_dos_shows,
                    sufixo=" · Clubs",
                    agenda_ate=agenda_ate,
                )
            )
    if not mensagens:
        mensagens = [Mensagem(assunto=None, texto=EDICAO_VAZIA, novidades=())]

    if rodape:
        ultima = mensagens[-1]
        linhas = "\n".join(f"<i>{escapar(aviso)}</i>" for aviso in rodape)
        mensagens[-1] = Mensagem(ultima.assunto, f"{ultima.texto}\n\n{linhas}", ultima.novidades)
    return mensagens


def formatar_resto(omitidas: Sequence[Novidade], cfg: Config, quando: datetime) -> str:
    """O "ver o resto" (spec 5.4): as omitidas de uma Edição, compactas: uma linha por título
    (com link), agrupadas por Assunto na ordem da Edição, sem numeração nem botões."""
    por_assunto: dict[str, list[Novidade]] = {}
    for n in omitidas:
        por_assunto.setdefault(n.assunto, []).append(n)
    dia = quando.astimezone(FUSO)
    partes = [f"<b>O resto da Edição de {DIAS[dia.weekday()]} {dia:%d/%m}</b> ({len(omitidas)})"]
    for assunto_id, itens in por_assunto.items():
        assunto = cfg.assuntos.get(assunto_id)
        nome = assunto.nome if assunto else assunto_id
        titulo = f"{assunto.emoji} {nome}" if assunto and assunto.emoji else nome
        linhas = [f"<i>{escapar(titulo)}</i>"] + [f"• {_link(n.titulo, n.url)}" for n in itens]
        partes.append("\n".join(linhas))
    return "\n\n".join(partes)


def _de_club(n: Novidade) -> bool:
    return n.show is not None and n.fonte.startswith("ra_club:")


def _mensagem(
    assunto_id: str,
    itens: list[Novidade],
    cfg: Config,
    agora: datetime,
    subtitulo_dos_shows: str | None = None,
    sufixo: str = "",
    agenda_ate: date | None = None,
) -> Mensagem:
    assunto = cfg.assuntos[assunto_id]
    titulo = (f"{assunto.emoji} {assunto.nome}" if assunto.emoji else assunto.nome) + sufixo
    partes = [f"<b>{escapar(titulo)}</b>"]
    ordem: list[Novidade] = []

    resultados = sorted((n for n in itens if n.tipo == "jogo"), key=lambda n: n.quando)
    agenda = sorted((n for n in itens if n.tipo == "jogo_hoje"), key=lambda n: n.quando)
    rodada = sorted((n for n in itens if n.tipo == "jogo_rodada"), key=lambda n: n.quando)
    # Lançamentos de games: Seguidos primeiro, depois pela data de lançamento.
    lancamentos = sorted(
        (n for n in itens if n.tipo == "lancamento_jogo"),
        key=lambda n: (n.seguido is None, n.lancamento_jogo.data or date.max, n.quando),
    )
    jogos = ("jogo", "jogo_hoje", "jogo_rodada", "lancamento_jogo")
    outras = [n for n in itens if n.tipo not in jogos and n.show is None]
    # Shows por data, com os que têm Seguido no line-up do club primeiro.
    shows = sorted(
        (n for n in itens if n.show is not None),
        key=lambda n: (not _seguidos_no_lineup(n, cfg), n.show.data),
    )

    # No sábado, o que cai depois da agenda são anúncios da semana (DJs Seguidos).
    depois = [n for n in shows if agenda_ate and n.show.data > agenda_ate]
    shows = [n for n in shows if n not in depois]
    blocos = [
        (None, resultados),
        ("Hoje", agenda),
        (_titulo_da_rodada(rodada), rodada),
        ("Lançamentos" if lancamentos and len(lancamentos) < len(itens) else None, lancamentos),
        (None, outras),
        (subtitulo_dos_shows, shows),
        ("Novos anúncios da semana", sorted(depois, key=lambda n: n.show.data)),
    ]
    for subtitulo, grupo in blocos:
        if not grupo:
            continue
        linhas = [f"<i>{subtitulo}</i>"] if subtitulo else []
        for n in grupo:
            ordem.append(n)
            linhas.append(_item(len(ordem), n, agora, cfg))
        partes.append("\n".join(linhas))
    return Mensagem(assunto=assunto_id, texto="\n\n".join(partes), novidades=tuple(ordem))


def _item(numero: int, n: Novidade, agora: datetime, cfg: Config) -> str:
    if n.tipo == "show" and n.show:
        linha = f"{numero}. {_show(n, agora, cfg)}"
        lineup = _lineup(n, cfg)
        return f"{linha}\n{RECUO}{lineup}" if lineup else linha
    if n.tipo == "jogo_rodada" and n.jogo:
        return f"{numero}. {_jogo_da_rodada(n, cfg)}"
    if n.tipo == "lancamento_jogo" and n.lancamento_jogo:
        return f"{numero}. {_lancamento_de_jogo(n, agora)}"
    if n.tipo == "projeto" and n.projeto:
        p = n.projeto
        estrelas = f"+{p.estrelas_periodo:,} ★ na semana".replace(",", ".")
        descricao = f" — {p.descricao}" if p.descricao else ""
        return f"{numero}. {_link(p.repo, n.url)}{escapar(descricao)} <i>({estrelas})</i>"
    if n.tipo == "jogo" and n.jogo:
        linhas = [f"{numero}. {_link(n.jogo.placar, n.url, negrito=True)}"]
        linhas += [RECUO + escapar(x) for x in (n.jogo.frase, n.jogo.destaques) if x]
        return "\n".join(linhas)
    if n.tipo == "jogo_hoje" and n.jogo:
        quando = _horario(n.jogo.inicio, n.jogo.horario_definido, agora)
        confronto = f"{n.jogo.mandante} × {n.jogo.visitante}"
        return f"{numero}. {quando} {_link(confronto, n.url)}"
    if n.tipo == "lancamento" and n.lancamento:
        detalhe = TIPOS_DE_LANCAMENTO.get(n.lancamento.tipo, n.lancamento.tipo)
        if n.lancamento.selo:
            detalhe += f" · {n.lancamento.selo}"
        return f"{numero}. {_link(n.titulo, n.url)} <i>({escapar(detalhe)})</i>"
    titulo = (n.noticia.titulo_traduzido if n.noticia else None) or n.titulo
    linha = f"{numero}. {_link(titulo, n.url)}"
    if n.noticia and n.noticia.importancia > 1:
        linha += f" <i>({n.noticia.importancia} fontes)</i>"
    return linha


def _show(n: Novidade, agora: datetime, cfg: Config) -> str:
    """Artista: "⭐ Dixon — título (local, cidade, país · dia)"; festival/festa: "⭐ título (…)";
    club (Música): "Club: título (dia · com ⭐ Seguidos do line-up)". País só fora da NL."""
    s = n.show
    dia = f"{DIAS[s.data.weekday()]} {s.data:%d/%m}"
    if s.data.year != agora.astimezone(FUSO).year:
        dia += f"/{s.data.year}"
    seguido = next((x for x in cfg.seguidos if x.id == n.seguido), None)
    nome = seguido.nome if seguido else ""
    if n.fonte.startswith("ra_club:"):
        detalhe = dia
        if destaques := _seguidos_no_lineup(n, cfg):
            detalhe += " · com " + ", ".join(f"⭐ {d}" for d in destaques)
        # "Thuishaven with Gaskin" já diz o club: sem o prefixo repetido.
        texto = s.titulo if normalizar(nome) in normalizar(s.titulo) else f"{nome}: {s.titulo}"
        return f"{_link(texto, n.url)} <i>({escapar(detalhe)})</i>"
    lugar = [s.local]
    if s.cidade and s.cidade != "All":
        lugar.append(s.cidade)
    if s.pais and s.pais != "NL":
        lugar.append(PAISES.get(s.pais) or s.pais_nome or s.pais)
    texto = f"⭐ {nome} — {s.titulo}" if n.fonte.startswith("ra_artista:") else f"⭐ {s.titulo}"
    return f"{_link(texto, n.url)} <i>({escapar(', '.join(lugar))} · {dia})</i>"


def _lancamento_de_jogo(n: Novidade, agora: datetime) -> str:
    """Ex.: "⭐ Dome Keeper (14/12 · PS5, Switch)", "X (adiado para 19/02/2027 · …)"."""
    lj = n.lancamento_jogo
    if lj.data:
        dia = f"{lj.data:%d/%m}"
        if lj.data.year != agora.astimezone(FUSO).year:
            dia += f"/{lj.data.year}"
    else:
        dia = lj.data_texto
    quando = {
        "adiado": f"adiado para {dia}",
        "antecipado": f"antecipado para {dia}",
        "disponivel": "já disponível",
    }.get(lj.situacao, dia)
    detalhe = " · ".join(x for x in (quando, ", ".join(lj.plataformas)) if x)
    estrela = "⭐ " if n.seguido else ""
    return f"{_link(estrela + lj.jogo, n.url)} <i>({escapar(detalhe)})</i>"


SITUACOES = {"Postponed": "adiado", "Canceled": "cancelado", "Abandoned": "interrompido"}


def _titulo_da_rodada(rodada: list[Novidade]) -> str | None:
    if not rodada:
        return None
    ligas = {n.jogo.competicao for n in rodada if n.jogo}
    return f"Rodada: {ligas.pop()}" if len(ligas) == 1 else "Rodada"


def _jogo_da_rodada(n: Novidade, cfg: Config) -> str:
    """Ex.: "sáb 13:30 Manchester City × Fulham". ⭐ no jogo de time Seguido; jogo adiado ou
    cancelado mostra isso no lugar da hora."""
    j = n.jogo
    local = j.inicio.astimezone(FUSO)
    if j.status in SITUACOES:
        quando = f"{DIAS[local.weekday()]} {SITUACOES[j.status]}"
    elif not j.horario_definido:
        quando = f"{DIAS[local.weekday()]} horário a definir"
    else:
        quando = f"{DIAS[local.weekday()]} {local:%H:%M}"
    times = {
        f.time for s in cfg.seguidos for f in s.fontes if f.tipo == "espn" and f.esporte == "soccer"
    }
    estrela = "⭐ " if {j.mandante_id, j.visitante_id} & times else ""
    return f"{quando} {_link(f'{estrela}{j.mandante} × {j.visitante}', n.url)}"


def _ids_seguidos(cfg: Config) -> dict[str, str]:
    """id no RA → nome, dos artistas Seguidos."""
    return {f.artista_id: s.nome for s in cfg.seguidos for f in s.fontes if f.tipo == "ra_artista"}


def _seguidos_no_lineup(n: Novidade, cfg: Config) -> list[str]:
    """Artistas Seguidos (pelo id no RA) no line-up de um evento de club."""
    if not _de_club(n):
        return []
    ids = _ids_seguidos(cfg)
    return list(dict.fromkeys(ids[i] for i, _ in n.show.artistas if i in ids))


def _lineup(n: Novidade, cfg: Config) -> str:
    """Line-up de um evento de club, na ordem de destaque do RA: os `LINEUP_MAXIMO` primeiros
    (mais os Seguidos que ficariam de fora, com ⭐) e "+N" para o resto. Vazio se o evento não
    tem line-up ou se o título já cita todos os nomes ("Thuishaven with Enzo Siragusa")."""
    if not _de_club(n) or not n.show.artistas:
        return ""
    artistas = list(n.show.artistas)
    seguidos = _ids_seguidos(cfg)
    mostrados = artistas[:LINEUP_MAXIMO] + [a for a in artistas[LINEUP_MAXIMO:] if a[0] in seguidos]
    resto = len(artistas) - len(mostrados)
    titulo = normalizar(n.show.titulo)
    if not resto and all(normalizar(nome) in titulo for _, nome in mostrados):
        return ""
    nomes = ", ".join(("⭐ " if i in seguidos else "") + escapar(nome) for i, nome in mostrados)
    return f"{nomes} +{resto}" if resto else nomes


def _horario(inicio: datetime, definido: bool, agora: datetime) -> str:
    local = inicio.astimezone(FUSO)
    dia = local.date()
    hoje = agora.astimezone(FUSO).date()
    sufixo = "" if dia == hoje else " (amanhã)" if (dia - hoje).days == 1 else f" ({dia:%d/%m})"
    hora = local.strftime("%H:%M") if definido else "horário a definir"
    return f"{hora}{sufixo}"


def _link(texto: str, url: str | None, *, negrito: bool = False) -> str:
    conteudo = escapar(texto)
    if url:
        conteudo = f'<a href="{html.escape(url, quote=True)}">{conteudo}</a>'
    return f"<b>{conteudo}</b>" if negrito else conteudo
