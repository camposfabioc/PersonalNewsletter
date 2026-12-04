"""Linha de comando: `personalnewsletter edition [--dry-run] [--agora ISO] [--forcar]`,
`personalnewsletter collect` (coleta periódica para o acervo, rodada pelo cron) e
`personalnewsletter replies [--escutar]` (toques e mensagens do leitor; o serviço do systemd
roda com `--escutar`)."""

from __future__ import annotations

import argparse
import html
import logging
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from . import botoes, edicao, traducao
from .bot import Bot
from .config import ErroDeConfiguracao, carregar
from .embeddings import Embeddings, Ollama
from .estado import CAMINHO_PADRAO, Estado
from .fontes import cliente_http
from .janela import FUSO
from .telegram import ErroTelegram, Telegram

CONFIG_PADRAO = Path("config/assuntos.yaml")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verboso else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    # O httpx loga cada URL em INFO, e a URL do Telegram leva o token do bot.
    for ruidoso in ("httpx", "httpcore"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)
    load_dotenv(args.env)
    return args.comando(args)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="personalnewsletter")
    p.add_argument("--config", type=Path, default=CONFIG_PADRAO)
    p.add_argument("--banco", type=Path, default=CAMINHO_PADRAO, help="SQLite de estado")
    p.add_argument("--env", type=Path, default=Path(".env"))
    p.add_argument("-v", "--verboso", action="store_true")
    sub = p.add_subparsers(required=True)

    e = sub.add_parser("edition", help="gera e envia a Edição")
    e.add_argument("--dry-run", action="store_true", help="imprime a Edição; não envia nem grava")
    e.add_argument("--agora", type=_data, help="ISO 8601 (padrão: agora em Amsterdam)")
    e.add_argument("--forcar", action="store_true", help="envia mesmo se já houve Edição hoje")
    e.set_defaults(comando=_edition)

    c = sub.add_parser("collect", help="coleta as Fontes acumuláveis para o acervo")
    c.add_argument("--agora", type=_data, help="ISO 8601 (padrão: agora em Amsterdam)")
    c.set_defaults(comando=_collect)

    r = sub.add_parser("replies", help="lê os toques nos botões e as mensagens do leitor")
    r.add_argument("--escutar", action="store_true", help="fica em laço (long polling)")
    r.set_defaults(comando=_replies)
    return p


def _replies(args: argparse.Namespace) -> int:
    try:
        cfg = carregar(args.config)
        telegram = Telegram.do_ambiente()
    except (ErroDeConfiguracao, ErroTelegram) as e:
        print(e, file=sys.stderr)
        return 2
    with Estado(args.banco) as estado:
        bot = Bot(telegram, estado, botoes.tratador(telegram, estado, cfg))
        if args.escutar:
            bot.escutar()
            return 0
        try:
            n = bot.passada()
        except ErroTelegram as e:
            print(f"Leitura falhou: {e}", file=sys.stderr)
            return 1
    print(f"{n} resposta(s) do leitor tratada(s).", file=sys.stderr)
    return 0


def _collect(args: argparse.Namespace) -> int:
    try:
        cfg = carregar(args.config)
    except ErroDeConfiguracao as e:
        print(e, file=sys.stderr)
        return 2
    agora = args.agora or datetime.now(FUSO)
    with Estado(args.banco) as estado, cliente_http() as http:
        r = edicao.coletar(cfg, estado, http, agora)
    for fonte, erro in r.falhas.items():
        print(f"⚠️ Fonte {fonte} falhou: {erro}", file=sys.stderr)
    print(
        f"Coleta: {len(r.novidades)} candidata(s), {r.novas} nova(s) no acervo, "
        f"{r.apagadas} apagada(s) pela retenção, {len(r.falhas)} Fonte(s) com falha.",
        file=sys.stderr,
    )
    return 0


def _edition(args: argparse.Namespace) -> int:
    try:
        cfg = carregar(args.config)
    except ErroDeConfiguracao as e:
        print(e, file=sys.stderr)
        return 2
    agora = args.agora or datetime.now(FUSO)

    mensageiro = None
    if not args.dry_run:
        try:
            mensageiro = Telegram.do_ambiente()
        except ErroTelegram as e:
            print(e, file=sys.stderr)
            return 2

    with Estado(args.banco) as estado, cliente_http() as http:
        try:
            r = edicao.executar(
                cfg,
                estado,
                http,
                agora,
                mensageiro=mensageiro,
                dry_run=args.dry_run,
                forcar=args.forcar,
                embeddings=Embeddings(
                    Ollama.do_ambiente(http), estado, somente_leitura=args.dry_run
                ),
                tradutor=traducao.Ollama.do_ambiente(http),
            )
        except edicao.ErroDaEdicao as e:
            print(f"Edição falhou: {e}", file=sys.stderr)
            return 1

    j = r.janela
    print(
        f"Edição {r.tipo} · janela {j.inicio.astimezone(FUSO):%d/%m %H:%M} → "
        f"{j.fim.astimezone(FUSO):%d/%m %H:%M}",
        file=sys.stderr,
    )
    if r.pulada:
        print(f"Nada enviado: {r.pulada}", file=sys.stderr)
        return 0
    for fonte, erro in r.falhas.items():
        print(f"⚠️ Fonte {fonte} falhou: {erro}", file=sys.stderr)
    if args.dry_run:
        for m in r.mensagens:
            print(f"\n{'─' * 60}\n{_texto_puro(m.texto)}")
        print(
            f"{'─' * 60}\n~{r.segundos / 60:.1f} min de leitura, {len(r.omitidas)} omitida(s)"
            "\n(dry-run: nada enviado, nada gravado)"
        )
    else:
        n = sum(len(m.novidades) for m in r.mensagens)
        print(
            f"Enviada: {len(r.mensagens)} mensagem(ns), {n} Novidade(s), "
            f"~{r.segundos / 60:.1f} min, {len(r.omitidas)} omitida(s).",
            file=sys.stderr,
        )
    return 0


def _texto_puro(texto_html: str) -> str:
    """HTML do Telegram → texto de terminal (links viram 'texto <url>')."""
    texto = re.sub(r'<a href="([^"]*)">(.*?)</a>', r"\2 <\1>", texto_html)
    return html.unescape(re.sub(r"</?(b|i)>", "", texto))


def _data(texto: str) -> datetime:
    quando = datetime.fromisoformat(texto)
    return quando if quando.tzinfo else quando.replace(tzinfo=FUSO)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
