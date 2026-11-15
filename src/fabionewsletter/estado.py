"""Estado persistente no SQLite do Pi: Edições, Novidades entregues, saúde das Fontes, o
acervo de candidatas coletadas, o offset do bot, o Feedback por botão e os silêncios.

Migrações versionadas por `PRAGMA user_version`: abrir o banco aplica só as que faltam, então
pode rodar quantas vezes quiser. Datas são guardadas em ISO 8601 UTC; a API só aceita
`datetime` com fuso.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from .novidade import Novidade, de_dict, para_dict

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
    # 2 — acervo de candidatas (passo 2.3c): o que a coleta periódica viu, para a Edição ler
    """
    CREATE TABLE candidatas (
        chave       TEXT NOT NULL,
        fonte       TEXT NOT NULL,   -- Fonte.chave (a mesma notícia pode vir de duas Fontes)
        assunto     TEXT NOT NULL,
        quando      TEXT NOT NULL,   -- publicação
        visto_em    TEXT NOT NULL,   -- primeira coleta
        momento     TEXT NOT NULL,   -- o que conta para a janela (ver acervo.momento)
        novidade    TEXT NOT NULL,   -- JSON (novidade.para_dict)
        PRIMARY KEY (chave, fonte)
    );
    CREATE INDEX candidatas_momento ON candidatas (momento);
    """,
    # 3 — cache de embeddings (passo 2.4)
    """
    CREATE TABLE embeddings (
        modelo     TEXT NOT NULL,
        texto_hash TEXT NOT NULL,   -- sha256 do prompt (prefixo de tarefa + texto)
        vetor      BLOB NOT NULL,   -- float32
        usado_em   TEXT NOT NULL,
        PRIMARY KEY (modelo, texto_hash)
    );
    CREATE INDEX embeddings_usado ON embeddings (usado_em);
    """,
    # 4 — Novidades omitidas pelo Orçamento, para o botão "ver o resto" (passos 2.6 e 3.5)
    """
    CREATE TABLE omitidas (
        edicao_id INTEGER NOT NULL REFERENCES edicoes (id),
        posicao   INTEGER NOT NULL,   -- ordem de prioridade
        novidade  TEXT NOT NULL,      -- JSON (novidade.para_dict)
        PRIMARY KEY (edicao_id, posicao)
    );
    """,
    # 5 — shows ficam no acervo até acontecer, para o "já visto" valer (passo 2.8)
    """
    ALTER TABLE candidatas ADD COLUMN expira TEXT;
    """,
    # 6 — cache de traduções de títulos (passo 4.3)
    """
    CREATE TABLE traducoes (
        modelo    TEXT NOT NULL,
        original  TEXT NOT NULL,
        traducao  TEXT NOT NULL,
        criada_em TEXT NOT NULL,
        PRIMARY KEY (modelo, original)
    );
    """,
    # 7 — marcadores do bot: offset do getUpdates (passo 3.1)
    """
    CREATE TABLE bot (
        chave TEXT PRIMARY KEY,
        valor TEXT NOT NULL
    );
    """,
    # 8 — itens numerados de cada mensagem enviada e Feedback por botão (passo 3.2)
    """
    CREATE TABLE itens_enviados (
        mensagem_id INTEGER NOT NULL,   -- message_id do Telegram (o do teclado)
        numero      INTEGER NOT NULL,   -- o número do botão
        chave       TEXT NOT NULL,
        assunto     TEXT NOT NULL,
        tipo        TEXT NOT NULL,
        seguido     TEXT,
        fonte       TEXT NOT NULL,
        titulo      TEXT NOT NULL,
        enviado_em  TEXT NOT NULL,
        PRIMARY KEY (mensagem_id, numero)
    );
    CREATE TABLE feedback (
        id          INTEGER PRIMARY KEY,
        mensagem_id INTEGER NOT NULL,
        numero      INTEGER NOT NULL,
        reacao      TEXT NOT NULL CHECK (reacao IN ('bom', 'ruim', 'silenciar')),
        criado_em   TEXT NOT NULL,
        FOREIGN KEY (mensagem_id, numero) REFERENCES itens_enviados (mensagem_id, numero)
    );
    CREATE INDEX feedback_item ON feedback (mensagem_id, numero, id);
    """,
    # 9 — silêncios (passo 3.3); o veículo do item, para silenciar por veículo
    """
    ALTER TABLE itens_enviados ADD COLUMN veiculo TEXT;
    CREATE TABLE silencios (
        id         INTEGER PRIMARY KEY,
        assunto    TEXT NOT NULL,
        tipo       TEXT NOT NULL CHECK (tipo IN ('seguido', 'veiculo', 'assunto')),
        alvo       TEXT NOT NULL,   -- id do Seguido, nome do veículo ou id do Assunto
        descricao  TEXT NOT NULL,   -- como o leitor vê ("Chelsea (Esportes)")
        criado_em  TEXT NOT NULL,
        desfeito_em TEXT            -- NULL = ativo
    );
    """,
    # 10 — "ver o resto" (passo 3.5): a Edição de cada mensagem e quando o resto foi enviado
    """
    ALTER TABLE itens_enviados ADD COLUMN edicao_id INTEGER REFERENCES edicoes (id);
    ALTER TABLE edicoes ADD COLUMN resto_enviado_em TEXT;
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
class ItemEnviado:
    mensagem_id: int
    numero: int
    chave: str
    assunto: str
    tipo: str
    seguido: str | None
    fonte: str
    titulo: str
    veiculo: str | None = None


@dataclass(frozen=True)
class Resto:
    """As omitidas de uma Edição, vistas da mensagem que leva o botão "ver o resto"."""

    edicao_id: int
    total: int
    enviado: bool


@dataclass(frozen=True)
class ReacaoAoItem:
    """👍 (+1) ou 👎 (−1) a uma notícia entregue (a última reação a cada item)."""

    assunto: str
    titulo: str
    sinal: int


TipoDeSilencio = Literal["seguido", "veiculo", "assunto"]


@dataclass(frozen=True)
class Silencio:
    id: int
    assunto: str
    tipo: TipoDeSilencio
    alvo: str
    descricao: str
    criado_em: datetime
    desfeito_em: datetime | None = None


Reacao = Literal["bom", "ruim", "silenciar"]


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
        omitidas: Iterable[Novidade] = (),
        mensagens: Iterable[int] = (),
    ) -> int:
        """Grava a Edição entregue, as Novidades dela e as omitidas numa transação só.
        Uma Novidade já entregue antes continua associada à primeira Edição. `mensagens`: os
        message_id enviados, para ligar os itens numerados a esta Edição."""
        with self._transacao():
            edicao_id = self._inserir_edicao(tipo, janela_inicio, janela_fim, agora, "entregue")
            self._inserir_novidades(edicao_id, novidades)
            self._db.executemany(
                "UPDATE itens_enviados SET edicao_id = ? WHERE mensagem_id = ?",
                [(edicao_id, m) for m in mensagens],
            )
            self._db.executemany(
                "INSERT INTO omitidas (edicao_id, posicao, novidade) VALUES (?, ?, ?)",
                [
                    (edicao_id, i, json.dumps(para_dict(n), ensure_ascii=False))
                    for i, n in enumerate(omitidas)
                ],
            )
        return edicao_id

    def edicao(self, edicao_id: int) -> Edicao | None:
        linha = self._db.execute("SELECT * FROM edicoes WHERE id = ?", (edicao_id,)).fetchone()
        return _edicao(linha) if linha else None

    def resto_da_mensagem(self, mensagem_id: int) -> Resto | None:
        """O resto da Edição, se `mensagem_id` é a última dela (a que leva o botão) e a Edição
        teve omitidas; None caso contrário (inclusive mensagens de antes do botão)."""
        linha = self._db.execute(
            """SELECT i.edicao_id, e.resto_enviado_em,
                      (SELECT MAX(mensagem_id) FROM itens_enviados WHERE edicao_id = i.edicao_id),
                      (SELECT COUNT(*) FROM omitidas WHERE edicao_id = i.edicao_id)
               FROM itens_enviados i JOIN edicoes e ON e.id = i.edicao_id
               WHERE i.mensagem_id = ? LIMIT 1""",
            (mensagem_id,),
        ).fetchone()
        if not linha or linha[2] != mensagem_id or not linha[3]:
            return None
        return Resto(edicao_id=linha[0], total=linha[3], enviado=linha[1] is not None)

    def marcar_resto_enviado(self, edicao_id: int, agora: datetime) -> bool:
        """O leitor viu as omitidas: passam a contar como entregues (não voltam, nem na semana
        de AI do sábado). False se já estava marcado."""
        with self._transacao():
            marcou = self._db.execute(
                "UPDATE edicoes SET resto_enviado_em = ? WHERE id = ? AND resto_enviado_em IS NULL",
                (_iso(agora), edicao_id),
            ).rowcount
            if marcou:
                self._inserir_novidades(edicao_id, entregues_de(self.omitidas_da(edicao_id)))
        return bool(marcou)

    def omitidas_da(self, edicao_id: int) -> list[Novidade]:
        linhas = self._db.execute(
            "SELECT novidade FROM omitidas WHERE edicao_id = ? ORDER BY posicao", (edicao_id,)
        )
        return [de_dict(json.loads(r[0])) for r in linhas]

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

    def noticias_entregues_desde(self, desde: datetime) -> list[NovidadeEntregue]:
        """Notícias entregues em Edições registradas depois de `desde` (para o agrupamento
        não deixar a mesma história voltar por outro link)."""
        linhas = self._db.execute(
            """SELECT n.chave, n.assunto, n.tipo, n.titulo, n.url, n.seguido
               FROM novidades_entregues n JOIN edicoes e ON e.id = n.edicao_id
               WHERE n.tipo = 'noticia' AND e.registrada_em > ?
               ORDER BY e.registrada_em""",
            (_iso(desde),),
        )
        return [NovidadeEntregue(**dict(r)) for r in linhas]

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

    def saudes(self) -> list[SaudeFonte]:
        return [_saude(r) for r in self._db.execute("SELECT * FROM saude_fontes")]

    def fontes_falhando(self, minimo: int = 2) -> list[SaudeFonte]:
        linhas = self._db.execute(
            "SELECT * FROM saude_fontes WHERE falhas_seguidas >= ? ORDER BY fonte", (minimo,)
        )
        return [_saude(linha) for linha in linhas]

    # --- Bot ---------------------------------------------------------------------------

    def offset_do_bot(self) -> int:
        """Próximo `update_id` a pedir ao Telegram (0 = tudo o que estiver pendente)."""
        linha = self._db.execute("SELECT valor FROM bot WHERE chave = 'offset'").fetchone()
        return int(linha[0]) if linha else 0

    def guardar_offset_do_bot(self, offset: int) -> None:
        with self._transacao():
            self._db.execute(
                """INSERT INTO bot (chave, valor) VALUES ('offset', ?)
                   ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor""",
                (str(offset),),
            )

    # --- Itens enviados e Feedback ------------------------------------------------------

    def guardar_itens(
        self, mensagem_id: int, novidades: Iterable[Novidade], agora: datetime
    ) -> None:
        """Registra que `novidades[i]` é o item número i + 1 da mensagem `mensagem_id`."""
        with self._transacao():
            self._db.executemany(
                """INSERT OR REPLACE INTO itens_enviados
                   (mensagem_id, numero, chave, assunto, tipo, seguido, fonte, titulo, veiculo,
                    enviado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        mensagem_id,
                        i,
                        n.chave,
                        n.assunto,
                        n.tipo,
                        n.seguido,
                        n.fonte,
                        n.titulo,
                        n.noticia.veiculo if n.noticia else None,
                        _iso(agora),
                    )
                    for i, n in enumerate(novidades, start=1)
                ],
            )

    def item(self, mensagem_id: int, numero: int) -> ItemEnviado | None:
        linha = self._db.execute(
            """SELECT mensagem_id, numero, chave, assunto, tipo, seguido, fonte, titulo, veiculo
               FROM itens_enviados WHERE mensagem_id = ? AND numero = ?""",
            (mensagem_id, numero),
        ).fetchone()
        return ItemEnviado(**dict(linha)) if linha else None

    def total_de_itens(self, mensagem_id: int) -> int:
        return self._db.execute(
            "SELECT COUNT(*) FROM itens_enviados WHERE mensagem_id = ?", (mensagem_id,)
        ).fetchone()[0]

    def registrar_feedback(
        self, mensagem_id: int, numero: int, reacao: Reacao, agora: datetime
    ) -> None:
        with self._transacao():
            self._db.execute(
                "INSERT INTO feedback (mensagem_id, numero, reacao, criado_em) VALUES (?, ?, ?, ?)",
                (mensagem_id, numero, reacao, _iso(agora)),
            )

    def reacoes_da_mensagem(self, mensagem_id: int) -> dict[int, Reacao]:
        """A reação mais recente a cada item da mensagem (o leitor pode mudar de ideia)."""
        linhas = self._db.execute(
            "SELECT numero, reacao FROM feedback WHERE mensagem_id = ? ORDER BY id",
            (mensagem_id,),
        )
        return {r["numero"]: r["reacao"] for r in linhas}

    def saldos_de_feedback(self) -> dict[tuple[str, str | None], int]:
        """👍 menos 👎 por (Assunto, Seguido); o Seguido é None nos itens sem Seguido. Conta a
        reação mais recente a cada item (mudar de ideia não vale duas vezes); 🔇 não entra."""
        linhas = self._db.execute(
            """SELECT i.assunto, i.seguido,
                      SUM(CASE f.reacao WHEN 'bom' THEN 1 WHEN 'ruim' THEN -1 ELSE 0 END)
               FROM feedback f
               JOIN itens_enviados i ON i.mensagem_id = f.mensagem_id AND i.numero = f.numero
               WHERE f.id = (SELECT MAX(id) FROM feedback
                             WHERE mensagem_id = f.mensagem_id AND numero = f.numero)
               GROUP BY i.assunto, i.seguido"""
        )
        return {(r[0], r[1]): r[2] for r in linhas}

    def reacoes_a_noticias(self, desde: datetime) -> list[ReacaoAoItem]:
        """👍/👎 a notícias, dadas depois de `desde` (para o aprendizado por similaridade)."""
        linhas = self._db.execute(
            """SELECT i.assunto, i.titulo, f.reacao
               FROM feedback f
               JOIN itens_enviados i ON i.mensagem_id = f.mensagem_id AND i.numero = f.numero
               WHERE i.tipo = 'noticia' AND f.reacao IN ('bom', 'ruim') AND f.criado_em > ?
                 AND f.id = (SELECT MAX(id) FROM feedback
                             WHERE mensagem_id = f.mensagem_id AND numero = f.numero)
               ORDER BY f.id""",
            (_iso(desde),),
        )
        return [ReacaoAoItem(r[0], r[1], 1 if r[2] == "bom" else -1) for r in linhas]

    # --- Silêncios ----------------------------------------------------------------------

    def silenciar(
        self,
        assunto: str,
        tipo: TipoDeSilencio,
        alvo: str,
        descricao: str,
        agora: datetime,
    ) -> tuple[int, bool]:
        """Silencia; devolve (id, novo). Se já havia um igual ativo, devolve o dele."""
        with self._transacao():
            existente = self._db.execute(
                """SELECT id FROM silencios
                   WHERE assunto = ? AND tipo = ? AND alvo = ? AND desfeito_em IS NULL""",
                (assunto, tipo, alvo),
            ).fetchone()
            if existente:
                return existente[0], False
            cursor = self._db.execute(
                """INSERT INTO silencios (assunto, tipo, alvo, descricao, criado_em)
                   VALUES (?, ?, ?, ?, ?)""",
                (assunto, tipo, alvo, descricao, _iso(agora)),
            )
            return cursor.lastrowid, True

    def desfazer_silencio(self, silencio_id: int, agora: datetime) -> Silencio | None:
        """Desfaz e devolve o silêncio; None se não existe ou já estava desfeito."""
        with self._transacao():
            r = self._db.execute(
                "UPDATE silencios SET desfeito_em = ? WHERE id = ? AND desfeito_em IS NULL",
                (_iso(agora), silencio_id),
            )
        return self.silencio(silencio_id) if r.rowcount else None

    def silencio(self, silencio_id: int) -> Silencio | None:
        linha = self._db.execute("SELECT * FROM silencios WHERE id = ?", (silencio_id,)).fetchone()
        return _silencio(linha) if linha else None

    def silencios_ativos(self) -> list[Silencio]:
        linhas = self._db.execute("SELECT * FROM silencios WHERE desfeito_em IS NULL ORDER BY id")
        return [_silencio(linha) for linha in linhas]

    # --- Acervo de candidatas -----------------------------------------------------------

    def guardar_candidatas(
        self,
        novidades: Iterable[Novidade],
        agora: datetime,
        momento: Callable[..., datetime],
    ) -> int:
        """Guarda (ou atualiza) as candidatas; devolve quantas eram novas. `visto_em` e
        `momento` ficam os da primeira coleta; o conteúdo é o da mais recente.
        `momento(quando, visto_em, fonte_nova=..., tipo=...)`: fonte_nova = Fonte sem nada no
        acervo."""
        visto = _iso(agora)
        novas = 0
        novidades = list(novidades)
        with self._transacao():
            conhecidas = self._fontes_no_acervo({n.fonte for n in novidades})
            for n in novidades:
                cursor = self._db.execute(
                    """INSERT INTO candidatas
                         (chave, fonte, assunto, quando, visto_em, momento, novidade, expira)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT (chave, fonte) DO UPDATE SET
                         assunto = excluded.assunto,
                         quando = excluded.quando,
                         novidade = excluded.novidade,
                         expira = excluded.expira
                       RETURNING visto_em""",
                    (
                        n.chave,
                        n.fonte,
                        n.assunto,
                        _iso(n.quando),
                        visto,
                        _iso(
                            momento(
                                n.quando, agora, fonte_nova=n.fonte not in conhecidas, tipo=n.tipo
                            )
                        ),
                        json.dumps(para_dict(n), ensure_ascii=False),
                        _iso(n.expira) if n.expira else None,
                    ),
                )
                novas += cursor.fetchone()[0] == visto
        return novas

    def shows_do_acervo(self, agora: datetime) -> list[tuple[Novidade, datetime]]:
        """(Novidade, momento) de todos os shows que ainda não passaram, seja qual for o dia em
        que chegaram ao acervo: a agenda do sábado vale pela data do evento."""
        linhas = self._db.execute(
            """SELECT novidade, momento FROM candidatas
               WHERE expira IS NOT NULL AND expira > ? ORDER BY momento, chave, fonte""",
            (_iso(agora),),
        )
        return [(de_dict(json.loads(r[0])), _data(r[1])) for r in linhas]

    def ja_na_agenda(self, chaves: Iterable[str]) -> set[str]:
        """Chaves que já saíram numa Edição de Sábado (na agenda de shows de outro sábado)."""
        chaves = list(dict.fromkeys(chaves))
        encontradas: set[str] = set()
        for i in range(0, len(chaves), 500):
            lote = chaves[i : i + 500]
            marcas = ",".join("?" * len(lote))
            encontradas.update(
                r[0]
                for r in self._db.execute(
                    f"""SELECT DISTINCT i.chave FROM itens_enviados i
                        JOIN edicoes e ON e.id = i.edicao_id
                        WHERE e.tipo = 'sabado' AND e.status = 'entregue'
                          AND i.chave IN ({marcas})""",
                    lote,
                )
            )
        return encontradas

    def fontes_no_acervo(self, fontes: Iterable[str]) -> set[str]:
        return self._fontes_no_acervo(set(fontes))

    def _fontes_no_acervo(self, fontes: set[str]) -> set[str]:
        return {
            f
            for f in fontes
            if self._db.execute("SELECT 1 FROM candidatas WHERE fonte = ? LIMIT 1", (f,)).fetchone()
        }

    def candidatas(self, desde: datetime, ate: datetime) -> list[tuple[Novidade, datetime]]:
        """(Novidade, momento) com `desde < momento <= ate`, em ordem de momento."""
        linhas = self._db.execute(
            """SELECT novidade, momento FROM candidatas
               WHERE momento > ? AND momento <= ? ORDER BY momento, chave, fonte""",
            (_iso(desde), _iso(ate)),
        )
        return [(de_dict(json.loads(r[0])), _data(r[1])) for r in linhas]

    def momentos(self, chaves_fontes: Iterable[tuple[str, str]]) -> dict[tuple[str, str], datetime]:
        """`momento` já gravado para cada (chave, fonte) conhecida."""
        saida = {}
        for chave, fonte in chaves_fontes:
            r = self._db.execute(
                "SELECT momento FROM candidatas WHERE chave = ? AND fonte = ?", (chave, fonte)
            ).fetchone()
            if r:
                saida[(chave, fonte)] = _data(r[0])
        return saida

    def apagar_candidatas(self, antes: datetime, agora: datetime | None = None) -> int:
        """Apaga as candidatas com momento até `antes`, menos as que ainda não expiraram em
        `agora` (shows que ainda vão acontecer)."""
        agora = agora or antes
        with self._transacao():
            return self._db.execute(
                "DELETE FROM candidatas WHERE momento <= ? AND (expira IS NULL OR expira <= ?)",
                (_iso(antes), _iso(agora)),
            ).rowcount

    # --- Cache de embeddings ------------------------------------------------------------

    def embeddings_em_cache(
        self, modelo: str, hashes: Iterable[str], agora: datetime, *, marcar_uso: bool = True
    ) -> dict[str, bytes]:
        """Vetores já calculados (e marca como usados agora, para a retenção)."""
        hashes = list(hashes)
        achados: dict[str, bytes] = {}
        with self._transacao():
            for i in range(0, len(hashes), 500):
                lote = hashes[i : i + 500]
                marcas = ",".join("?" * len(lote))
                achados.update(
                    self._db.execute(
                        f"""SELECT texto_hash, vetor FROM embeddings
                            WHERE modelo = ? AND texto_hash IN ({marcas})""",
                        [modelo, *lote],
                    ).fetchall()
                )
                if marcar_uso:
                    self._db.execute(
                        f"""UPDATE embeddings SET usado_em = ?
                            WHERE modelo = ? AND texto_hash IN ({marcas})""",
                        [_iso(agora), modelo, *lote],
                    )
        return achados

    def traducoes_em_cache(self, modelo: str, originais: Iterable[str]) -> dict[str, str]:
        achadas: dict[str, str] = {}
        for original in originais:
            linha = self._db.execute(
                "SELECT traducao FROM traducoes WHERE modelo = ? AND original = ?",
                (modelo, original),
            ).fetchone()
            if linha:
                achadas[original] = linha[0]
        return achadas

    def guardar_traducoes(self, modelo: str, traducoes: dict[str, str], agora: datetime) -> None:
        with self._transacao():
            self._db.executemany(
                """INSERT INTO traducoes (modelo, original, traducao, criada_em)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (modelo, original) DO UPDATE SET traducao = excluded.traducao""",
                [(modelo, o, t, _iso(agora)) for o, t in traducoes.items()],
            )

    def guardar_embeddings(self, modelo: str, vetores: dict[str, bytes], agora: datetime) -> None:
        with self._transacao():
            self._db.executemany(
                """INSERT INTO embeddings (modelo, texto_hash, vetor, usado_em)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (modelo, texto_hash) DO UPDATE SET usado_em = excluded.usado_em""",
                [(modelo, h, v, _iso(agora)) for h, v in vetores.items()],
            )

    def apagar_embeddings(self, antes: datetime) -> int:
        with self._transacao():
            return self._db.execute(
                "DELETE FROM embeddings WHERE usado_em <= ?", (_iso(antes),)
            ).rowcount


def entregues_de(novidades: Iterable[Novidade]) -> list[NovidadeEntregue]:
    """Inclui as outras Fontes de um grupo: a mesma história por outro link também não volta."""
    saida = []
    for n in novidades:
        saida.append(NovidadeEntregue(n.chave, n.assunto, n.tipo, n.titulo, n.url, n.seguido))
        for c in n.noticia.cobertura if n.noticia else ():
            saida.append(NovidadeEntregue(c.chave, n.assunto, n.tipo, c.titulo, c.url, n.seguido))
    return saida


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


def _silencio(r: sqlite3.Row) -> Silencio:
    return Silencio(
        id=r["id"],
        assunto=r["assunto"],
        tipo=r["tipo"],
        alvo=r["alvo"],
        descricao=r["descricao"],
        criado_em=_data(r["criado_em"]),
        desfeito_em=_data(r["desfeito_em"]),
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
