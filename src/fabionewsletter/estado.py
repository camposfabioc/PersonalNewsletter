"""Estado persistente no SQLite do Pi: Edições, Novidades entregues e saúde das Fontes.

Migrações versionadas por `PRAGMA user_version`: abrir o banco aplica só as que faltam, então
pode rodar quantas vezes quiser. Datas são guardadas em ISO 8601 UTC; a API só aceita
`datetime` com fuso.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

CAMINHO_PADRAO = Path("data/estado.sqlite")

MIGRACOES: list[str] = [
    # 1 — esquema inicial
    """
    CREATE TABLE edicoes (
        id            INTEGER PRIMARY KEY,
        tipo          TEXT NOT NULL CHECK (tipo IN ('diaria', 'sabado')),
        janela_inicio TEXT NOT NULL,
        janela_fim    TEXT NOT NULL,   -- a próxima Edição começa daqui
        registrada_em TEXT NOT NULL,
        status        TEXT NOT NULL CHECK (status IN ('entregue', 'falhou')),
        erro          TEXT
    );
    CREATE INDEX edicoes_entregues ON edicoes (status, janela_fim);

    CREATE TABLE novidades_entregues (
        chave     TEXT PRIMARY KEY,    -- chave de deduplicação (ex.: jogo = data + times)
        edicao_id INTEGER NOT NULL REFERENCES edicoes (id),
        assunto   TEXT NOT NULL,
        tipo      TEXT NOT NULL,
        seguido   TEXT,
        titulo    TEXT NOT NULL,
        url       TEXT
    );

    CREATE TABLE saude_fontes (
        fonte           TEXT PRIMARY KEY,  -- Fonte.chave
        ultima_execucao TEXT NOT NULL,
        ultimo_sucesso  TEXT,
        falhas_seguidas INTEGER NOT NULL DEFAULT 0,
        ultimo_erro     TEXT
    );
    """,
]


@dataclass(frozen=True)
class NovidadeEntregue:
    chave: str
    assunto: str
    tipo: str
    titulo: str
    url: str | None = None
    seguido: str | None = None


@dataclass(frozen=True)
class Edicao:
    id: int
    tipo: Literal["diaria", "sabado"]
    janela_inicio: datetime
    janela_fim: datetime
    registrada_em: datetime
    status: Literal["entregue", "falhou"]
    erro: str | None


@dataclass(frozen=True)
class SaudeFonte:
    fonte: str
    ultima_execucao: datetime
    ultimo_sucesso: datetime | None
    falhas_seguidas: int
    ultimo_erro: str | None


class Estado:
    def __init__(self, caminho: Path | str = CAMINHO_PADRAO) -> None:
        caminho = Path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: transações explícitas em `_transacao()`.
        self._db = sqlite3.connect(caminho, isolation_level=None, timeout=30)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self.migrar()

    def fechar(self) -> None:
        self._db.close()

    def __enter__(self) -> Estado:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    @property
    def versao(self) -> int:
        return self._db.execute("PRAGMA user_version").fetchone()[0]

    def migrar(self) -> None:
        for versao, sql in enumerate(MIGRACOES, start=1):
            if versao <= self.versao:
                continue
            with self._transacao():
                for comando in _comandos(sql):
                    self._db.execute(comando)
                self._db.execute(f"PRAGMA user_version = {versao}")

    @contextmanager
    def _transacao(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    # --- Edições ------------------------------------------------------------------------

    def registrar_entrega(
        self,
        tipo: Literal["diaria", "sabado"],
        janela_inicio: datetime,
        janela_fim: datetime,
        novidades: Iterable[NovidadeEntregue],
        agora: datetime,
    ) -> int:
        """Grava a Edição entregue e as Novidades dela numa transação só.
        Uma Novidade já entregue antes continua associada à primeira Edição."""
        with self._transacao():
            edicao_id = self._inserir_edicao(tipo, janela_inicio, janela_fim, agora, "entregue")
            self._inserir_novidades(edicao_id, novidades)
        return edicao_id

    def registrar_falha(
        self,
        tipo: Literal["diaria", "sabado"],
        janela_inicio: datetime,
        janela_fim: datetime,
        erro: str,
        agora: datetime,
        novidades: Iterable[NovidadeEntregue] = (),
    ) -> int:
        """Grava uma Edição que falhou. Ela não move a janela da próxima, mas as `novidades`
        que chegaram a ser enviadas antes da falha contam como entregues (não se repetem)."""
        with self._transacao():
            edicao_id = self._inserir_edicao(tipo, janela_inicio, janela_fim, agora, "falhou", erro)
            self._inserir_novidades(edicao_id, novidades)
        return edicao_id

    def _inserir_novidades(self, edicao_id: int, novidades: Iterable[NovidadeEntregue]) -> None:
        self._db.executemany(
            """INSERT INTO novidades_entregues
               (chave, edicao_id, assunto, tipo, seguido, titulo, url)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (chave) DO NOTHING""",
            [
                (n.chave, edicao_id, n.assunto, n.tipo, n.seguido, n.titulo, n.url)
                for n in novidades
            ],
        )

    def _inserir_edicao(self, tipo, inicio, fim, agora, status, erro=None) -> int:
        cursor = self._db.execute(
            """INSERT INTO edicoes (tipo, janela_inicio, janela_fim, registrada_em, status, erro)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (tipo, _iso(inicio), _iso(fim), _iso(agora), status, erro),
        )
        return cursor.lastrowid

    def ultima_entregue(self) -> Edicao | None:
        linha = self._db.execute(
            "SELECT * FROM edicoes WHERE status = 'entregue' ORDER BY janela_fim DESC, id DESC"
        ).fetchone()
        return _edicao(linha) if linha else None

    def ultima_edicao(self) -> Edicao | None:
        linha = self._db.execute("SELECT * FROM edicoes ORDER BY id DESC").fetchone()
        return _edicao(linha) if linha else None

    def ja_entregues(self, chaves: Iterable[str]) -> set[str]:
        chaves = list(dict.fromkeys(chaves))
        encontradas: set[str] = set()
        for i in range(0, len(chaves), 500):  # abaixo do limite de parâmetros do SQLite
            lote = chaves[i : i + 500]
            marcas = ",".join("?" * len(lote))
            encontradas.update(
                r[0]
                for r in self._db.execute(
                    f"SELECT chave FROM novidades_entregues WHERE chave IN ({marcas})", lote
                )
            )
        return encontradas

    # --- Saúde das Fontes ---------------------------------------------------------------

    def registrar_coleta(self, fonte: str, agora: datetime, erro: str | None = None) -> None:
        """Sucesso zera as falhas seguidas; erro soma uma."""
        quando = _iso(agora)
        with self._transacao():
            if erro is None:
                self._db.execute(
                    """INSERT INTO saude_fontes (fonte, ultima_execucao, ultimo_sucesso)
                       VALUES (?, ?, ?)
                       ON CONFLICT (fonte) DO UPDATE SET
                         ultima_execucao = excluded.ultima_execucao,
                         ultimo_sucesso = excluded.ultimo_sucesso,
                         falhas_seguidas = 0,
                         ultimo_erro = NULL""",
                    (fonte, quando, quando),
                )
            else:
                self._db.execute(
                    """INSERT INTO saude_fontes
                         (fonte, ultima_execucao, falhas_seguidas, ultimo_erro)
                       VALUES (?, ?, 1, ?)
                       ON CONFLICT (fonte) DO UPDATE SET
                         ultima_execucao = excluded.ultima_execucao,
                         falhas_seguidas = falhas_seguidas + 1,
                         ultimo_erro = excluded.ultimo_erro""",
                    (fonte, quando, erro),
                )

    def saude(self, fonte: str) -> SaudeFonte | None:
        linha = self._db.execute("SELECT * FROM saude_fontes WHERE fonte = ?", (fonte,)).fetchone()
        return _saude(linha) if linha else None

    def fontes_falhando(self, minimo: int = 2) -> list[SaudeFonte]:
        linhas = self._db.execute(
            "SELECT * FROM saude_fontes WHERE falhas_seguidas >= ? ORDER BY fonte", (minimo,)
        )
        return [_saude(linha) for linha in linhas]


# --- conversões ---------------------------------------------------------------------------


def _iso(quando: datetime) -> str:
    if quando.tzinfo is None:
        raise ValueError(f"datetime sem fuso: {quando!r}")
    return quando.astimezone(UTC).isoformat()


def _data(texto: str | None) -> datetime | None:
    return datetime.fromisoformat(texto) if texto else None


def _edicao(r: sqlite3.Row) -> Edicao:
    return Edicao(
        id=r["id"],
        tipo=r["tipo"],
        janela_inicio=_data(r["janela_inicio"]),
        janela_fim=_data(r["janela_fim"]),
        registrada_em=_data(r["registrada_em"]),
        status=r["status"],
        erro=r["erro"],
    )


def _saude(r: sqlite3.Row) -> SaudeFonte:
    return SaudeFonte(
        fonte=r["fonte"],
        ultima_execucao=_data(r["ultima_execucao"]),
        ultimo_sucesso=_data(r["ultimo_sucesso"]),
        falhas_seguidas=r["falhas_seguidas"],
        ultimo_erro=r["ultimo_erro"],
    )


def _comandos(sql: str) -> list[str]:
    """Separa um script em comandos (o `executescript` faria COMMIT por conta própria)."""
    comandos, atual = [], ""
    for linha in sql.splitlines(keepends=True):
        atual += linha
        if sqlite3.complete_statement(atual):
            comandos.append(atual.strip())
            atual = ""
    if atual.strip():
        comandos.append(atual.strip())
    return comandos
