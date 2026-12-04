# PersonalNewsletter

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A self-hosted replacement for the social media feed. Every morning it sends one short **Edition**
(a Telegram message, about 5 minutes of reading) with only what happened to the teams, artists,
games and topics you follow, instead of an infinite scroll. It collects from APIs and RSS feeds,
filters and deduplicates, cuts to a reading-time budget, and learns from 👍/👎 buttons on each item.

Runs on a Raspberry Pi 5 (Python 3.13, SQLite, a local Ollama for embeddings), costs nothing per
day, and has no LLM in the critical path.

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Sources (APIs, RSS, scraping)"]
        S1[ESPN]:::s
        S2[Deezer / MusicBrainz]:::s
        S3[Resident Advisor / Partyflock]:::s
        S4[RSS / Atom feeds]:::s
    end
    Sources --> F[Filters<br/>include / exclude terms per Subject]
    F --> N["News items<br/>(deterministic dedup +<br/>embedding clustering)"]
    N --> B["Reading budget<br/>score, per-Subject caps,<br/>5 min daily / 30 min Saturday"]
    B --> E[Edition<br/>Telegram, one message per Subject]
    E -- "buttons: 👍 👎 🔇" --> FB[Feedback]
    FB --> P[Preferences]
    P -- "reorder, mute,<br/>similarity boost" --> B
    DB[(SQLite<br/>state, candidate archive,<br/>embedding cache)] <--> N
    DB <--> FB
    classDef s fill:#eef,stroke:#88a
```

| Stage | Module | What it does |
|---|---|---|
| Sources | `fontes/` | One adapter per source type (ESPN, Deezer, MusicBrainz, Resident Advisor, Partyflock, GitHub Trending, generic RSS/Atom). Each returns normalized items. |
| Filters | `filtro.py` | Per-Subject regex include/exclude rules, tested against labeled real titles. |
| Dedup and clustering | `dedup.py`, `agrupamento.py` | One item per key, nothing already delivered; the same story from several outlets (even in different languages) collapses into one line. |
| Reading budget | `orcamento.py` | Scores items, applies per-Subject caps, cuts to the time budget and says how many were left out. |
| Edition | `edicao.py`, `formato.py`, `telegram.py` | Orchestrates a run and renders Telegram HTML. |
| Feedback → Preference | `botoes.py`, `preferencias.py`, `afinidade.py` | Button taps become persistent preferences; similarity to past 👍/👎 items shifts scores. |

## Domain-driven design and the Portuguese code

The project is modeled with domain-driven design and a **ubiquitous language**, defined in
[GLOSSARY.md](GLOSSARY.md) (written in Portuguese, the author's language). Code, tests, config
keys and docstrings use those exact terms, so a reader can go from the glossary straight to the
module that implements a term. Rough translation of the core vocabulary:

| Term | English | Meaning |
|---|---|---|
| Assunto | Subject | A topic the reader follows (Sports, AI, Space…); the unit of organization |
| Seguido | Followed | A specific thing inside a Subject (a club, a DJ) |
| Fonte | Source | Where items come from (an API, a feed) |
| Filtro | Filter | Include/exclude terms that turn source content into items |
| Novidade | News item | A new fact not yet in any delivered Edition; shown once, even if several Sources confirm it |
| Orçamento de Leitura | Reading budget | Max reading time of an Edition |
| Edição | Edition | One delivery (daily, or the larger Saturday one) |
| Feedback / Preferência | Feedback / Preference | A reaction, and the persistent adjustment it causes |

## Key technical decisions

- **Deterministic first, LLM only where unavoidable** ([ADR 0002](docs/adr/0002-llm-so-onde-inevitavel.md)).
  Collection, filtering, formatting and ranking are rules; a small local embedding model groups
  duplicates and measures similarity; a generative model is used only to translate Dutch
  headlines. Predictable, free to run, and it degrades gracefully: if Ollama is down, the Edition
  still goes out without clustering or translation.
- **Structured sources over scraping, no social network as a source**
  ([ADR 0001](docs/adr/0001-sem-instagram-no-mvp.md)). Each followed thing is served by an API or a
  feed.
- **Duplicate detection calibrated on labeled data**
  ([research note](docs/research/2026-11-12-agrupamento.md)). Cosine similarity alone could not
  separate "same story" from "neighboring story", so the rule is similarity ≥ 0.80, *or*
  similarity ≥ 0.60 plus a rare-word overlap (IDF-weighted Jaccard) ≥ 0.20.
- **Feeds are volatile, so collection is decoupled from delivery.** Some feeds keep under a day
  of history. A periodic `collect` job stores filtered candidates in SQLite and the Edition reads
  from that archive, so a Saturday Edition can cover the whole week.
- **The Edition window is "since the last delivered Edition"** (capped at 3 days). A failed run
  does not advance it, so a powered-off Pi neither loses nor repeats anything.
- **Offline, fixture-based tests.** Every source is tested against recorded real responses in
  `tests/fixtures/`; Telegram and Ollama are faked. Live smoke tests are opt-in (`-m live`).
- **Separate bot per project** ([ADR 0003](docs/adr/0003-bot-telegram-separado.md)): two
  processes polling one bot with `getUpdates` would steal each other's messages.

Research notes with the measurements behind the choices: [docs/research/](docs/research/).

## Results and metrics

Measured on the author's setup, not benchmarks of a general system.

| What | Result |
|---|---|
| Test suite | 473 offline tests, about 4 s, no network and no API key needed |
| Duplicate clustering | 34/40 hand-labeled pairs correct, **0 false merges** (22 same-story, 18 different-but-neighboring pairs) |
| Filters | Milhas filter validated against 162 labeled real titles; the other Subjects have their own fixtures in `tests/fixtures/filtro/` |
| Embeddings on a Raspberry Pi 5 | `embeddinggemma` 300M, 556 titles in 29 s (batch of 32), about 660 MB RAM while loaded, freed right after |
| Saturday Edition (simulated run on the Pi, 13 Nov 2026) | about 9.4 min of reading, 2 min 14 s end to end |
| Daily Edition dry run (laptop, 4 Dec 2026, example config) | about 36 s end to end, dominated by network calls |
| Runtime cost | no API fees: sources are free/public, models run locally |

## Getting started

Requires Python 3.13.

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e '.[dev]'

cp config/seguidos.example.yaml config/seguidos.yaml   # your Followed items (git-ignored)
.venv/bin/personalnewsletter edition --dry-run          # prints the Edition, sends nothing
```

`--dry-run` calls the real sources (about 30 s) but needs no Telegram credentials and sends and
stores nothing. The Edition is printed to the terminal. Ollama is optional: if nothing answers at
`OLLAMA_URL` (default `http://localhost:11434`), or the `embeddinggemma:300m-qat-q8_0` model is not
pulled, the Edition is still produced without clustering or translation and says so in a
`⚠️ Fonte embeddings falhou` line at the end. That warning is expected on a bare machine; run
`ollama pull embeddinggemma:300m-qat-q8_0` to remove it.

To send for real, create a bot with BotFather, then:

```bash
cp .env.example .env     # fill in TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
.venv/bin/personalnewsletter edition
```

Configuration lives in two files: `config/assuntos.yaml` (Subjects, Sources and Filters, tracked)
and `config/seguidos.yaml` (your Followed items, personal and git-ignored; start from
`config/seguidos.example.yaml`). The tests do not read your file: they use a fixed list in
`tests/fixtures/config/seguidos.yaml` whose IDs match the recorded API responses.

## Testing

```bash
.venv/bin/pytest                 # same as: pytest -m "not live" (offline, what CI runs)
.venv/bin/pytest -m live         # smoke tests against the real sources
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs ruff and `pytest -m "not live"` on
every push and pull request, plus a gitleaks scan of the full history.

The files in `tests/fixtures/` are recorded public responses from third-party feeds and APIs,
kept only so the tests run offline. The [MIT license](LICENSE) covers this project's code, not
that third-party content.

## Operation

How it runs on the Pi. Paths assume the repo is cloned in `~/PersonalNewsletter`.

**Scheduling (cron).** [`deploy/rodar.sh`](deploy/rodar.sh) is the wrapper for both jobs:

```cron
0 8 * * *     $HOME/PersonalNewsletter/deploy/rodar.sh            # the Edition
40 */3 * * *  $HOME/PersonalNewsletter/deploy/rodar.sh collect    # candidate archive
```

It uses `flock` so only one run happens at a time: the Edition waits up to 10 minutes for a
running collection, while a collection simply skips its round if something is already running.
Output goes to `~/.local/state/personalnewsletter/{edition,collect}.log`.

**Feedback bot (systemd).** [`deploy/personalnewsletter-bot.service`](deploy/personalnewsletter-bot.service)
is a user service that long-polls Telegram for button taps and messages, with `Restart=always`.
Install steps are in the file header (`loginctl enable-linger`, symlink into
`~/.config/systemd/user`, `systemctl --user enable --now`). Logs: `journalctl --user -u personalnewsletter-bot`.

**Deploying.** [`deploy/atualizar.sh`](deploy/atualizar.sh) does `git pull --ff-only`, refreshes
the virtualenv, validates the config and every source with `edition --dry-run --forcar`, and
restarts the bot service if it is enabled. It aborts on the first error (`set -e`).
Secrets stay on the Pi: copy `.env` and `config/seguidos.yaml` there by hand, they are not in git.

**Log rotation.** [`deploy/logrotate.conf`](deploy/logrotate.conf) is rendered per run by
`rodar.sh` and executed by `logrotate` as the normal user (no root, own state file): weekly,
8 rotations, compressed, missing or empty logs ignored.

**When a Source fails.**
- One failing Source never fails the Edition: the error is recorded in the per-Source health table
  and the other Sources still go out.
- A Source with 2 consecutive runs without data adds a line to the Edition footer
  (`⚠️ <source> sem dados há 2 dias`, at most 5, the rest summarized as "+N"). A success resets the
  counter. Only Sources still present in the YAML are reported.
- `/status` in the bot shows the last Edition, the last collection, how many Sources respond,
  which ones fail with the last error, and what is muted.
- If Ollama fails, the Edition goes out without clustering or translation (the failure is recorded
  like a Source failure).
- If the whole run fails, a warning line is sent to Telegram and the Edition is stored as
  "failed", which does **not** advance the window: the next run covers the same period.

## Limitations

- Single-user by design: one reader, one Telegram chat, one SQLite file. There is no web UI.
- Several sources are unofficial (Resident Advisor GraphQL, GitHub Trending page, Partyflock HTML)
  and can break without notice; the health footer exists for that reason. Tests catch parser
  regressions against recorded responses, not upstream changes.
- Some Filters are regexes tuned by hand to one reader's taste; they need retuning for another
  reader. The embedding thresholds were calibrated on a small labeled set (40 pairs).
- Free-text feedback ("follow X", "less of Y") through the chat is not implemented yet; only
  buttons are.
- Code, config keys and docs are in Portuguese by design (see the glossary section above).
- Metrics are from one deployment and a few weeks of use; they are not a benchmark.
