"""Formatação da Edição em HTML do Telegram (spec 5.4 e 5.5).

Uma mensagem por Assunto, na ordem de prioridade; Novidades numeradas por mensagem (os números
são os botões de Feedback do passo 3.2). Seção vazia some; Edição vazia vira uma linha.
"""

from __future__ import annotations

import html
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from .config import Config
from .janela import FUSO
from .novidade import Novidade
from .telegram import escapar

EDICAO_VAZIA = "Nada novo hoje ✌️"
TIPOS_DE_LANCAMENTO = {"single": "single", "ep": "EP", "album": "álbum", "compile": "coletânea"}
RECUO = "   "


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

    mensagens = []
    for assunto_id in cfg.prioridade:
        itens = por_assunto.get(assunto_id)
        if itens:
            mensagens.append(_mensagem(assunto_id, itens, cfg, agora))
    if not mensagens:
        mensagens = [Mensagem(assunto=None, texto=EDICAO_VAZIA, novidades=())]

    if rodape:
        ultima = mensagens[-1]
        linhas = "\n".join(f"<i>{escapar(aviso)}</i>" for aviso in rodape)
        mensagens[-1] = Mensagem(ultima.assunto, f"{ultima.texto}\n\n{linhas}", ultima.novidades)
    return mensagens


def _mensagem(assunto_id: str, itens: list[Novidade], cfg: Config, agora: datetime) -> Mensagem:
    assunto = cfg.assuntos[assunto_id]
    titulo = f"{assunto.emoji} {assunto.nome}" if assunto.emoji else assunto.nome
    partes = [f"<b>{escapar(titulo)}</b>"]
    ordem: list[Novidade] = []

    resultados = sorted((n for n in itens if n.tipo == "jogo"), key=lambda n: n.quando)
    agenda = sorted((n for n in itens if n.tipo == "jogo_hoje"), key=lambda n: n.quando)
    outras = [n for n in itens if n.tipo not in ("jogo", "jogo_hoje")]

    blocos = [(None, resultados), ("Hoje", agenda), (None, outras)]
    for subtitulo, grupo in blocos:
        if not grupo:
            continue
        linhas = [f"<i>{subtitulo}</i>"] if subtitulo else []
        for n in grupo:
            ordem.append(n)
            linhas.append(_item(len(ordem), n, agora))
        partes.append("\n".join(linhas))
    return Mensagem(assunto=assunto_id, texto="\n\n".join(partes), novidades=tuple(ordem))


def _item(numero: int, n: Novidade, agora: datetime) -> str:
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
    linha = f"{numero}. {_link(n.titulo, n.url)}"
    if n.noticia and n.noticia.importancia > 1:
        linha += f" <i>({n.noticia.importancia} fontes)</i>"
    return linha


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
