"""Snapshots da Edição. Para regravar depois de uma mudança intencional de visual:
UPDATE_SNAPSHOTS=1 .venv/bin/pytest tests/test_formato.py  (e revisar o diff no git)."""

import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from personalnewsletter.config import Config, carregar
from personalnewsletter.formato import EDICAO_VAZIA, formatar_edicao
from personalnewsletter.janela import FUSO
from personalnewsletter.novidade import Jogo, Novidade

SNAPSHOTS = Path(__file__).parent / "snapshots"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)


def _confere(nome, texto):
    arquivo = SNAPSHOTS / f"{nome}.html"
    if os.environ.get("UPDATE_SNAPSHOTS") or not arquivo.exists():
        SNAPSHOTS.mkdir(exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")
    assert texto == arquivo.read_text(encoding="utf-8")


def _jogo(mandante, visitante, inicio, placar=None, **kw):
    return Jogo(
        evento_id="1",
        liga="x",
        competicao="x",
        inicio=inicio,
        horario_definido=kw.pop("horario_definido", True),
        mandante=mandante,
        visitante=visitante,
        mandante_id=mandante[:3],
        visitante_id=visitante[:3],
        encerrado=placar is not None,
        placar_mandante=placar[0] if placar else None,
        placar_visitante=placar[1] if placar else None,
        **kw,
    )


def _nov(jogo, tipo, url=None, seguido="x", assunto="esportes"):
    return Novidade(
        chave=f"{tipo}:{jogo.mandante}-{jogo.visitante}",
        tipo=tipo,
        assunto=assunto,
        fonte="espn:x",
        quando=jogo.inicio,
        titulo=jogo.placar if jogo.encerrado else f"{jogo.mandante} × {jogo.visitante}",
        url=url,
        seguido=seguido,
        jogo=jogo,
    )


SPURS = _nov(
    _jogo(
        "Chicago Bulls",
        "San Antonio Spurs",
        datetime(2026, 11, 12, 1, 0, tzinfo=UTC),
        (119, 124),
        frase="Wembanyama, Harper lead Spurs to 10th straight win, 124-119 over Bulls",
        destaques="Cestinhas: Jalen Smith 23 (Bulls) · Victor Wembanyama 32 (Spurs)",
    ),
    "jogo",
    url="https://www.espn.com/nba/game/_/gameId/401909969/spurs-bulls",
)
SAO_PAULO = _nov(
    _jogo(
        "São Paulo",
        "Corinthians",
        datetime(2026, 11, 12, 0, 30, tzinfo=UTC),
        (0, 0),
        frase=(
            "São Paulo e Corinthians empatam clássico com chances perdidas, gol anulado e expulsão"
        ),
    ),
    "jogo",
    url="https://www.gazetaesportiva.com/campeonatos/brasileiro-serie-a/sao-paulo-corinthians/",
)
CHELSEA_PENALTIS = _nov(
    _jogo(
        "Liverpool",
        "Chelsea",
        datetime(2026, 11, 11, 20, 0, tzinfo=UTC),
        (1, 1),
        penaltis=(6, 5),
        destaques="Liverpool: Cody Gakpo 43' (pên.) · Chelsea: Morgan Rogers 40' (pên.)",
    ),
    "jogo",
)
CHELSEA_HOJE = _nov(
    _jogo("Chelsea", "Leeds United", datetime(2026, 11, 12, 15, 0, tzinfo=UTC)),
    "jogo_hoje",
    url="https://www.espn.com/soccer/match/_/gameId/1",
)
SAO_PAULO_MADRUGADA = _nov(
    _jogo("São Paulo", "Fluminense", datetime(2026, 11, 13, 0, 30, tzinfo=UTC)), "jogo_hoje"
)
PSV_SEM_HORARIO = _nov(
    _jogo(
        "PSV Eindhoven",
        "FC Twente",
        datetime(2026, 11, 12, 20, 0, tzinfo=UTC),
        horario_definido=False,
    ),
    "jogo_hoje",
)


def test_edicao_com_resultados_e_jogos_de_hoje():
    # Chegam fora de ordem e misturados; saem resultados por horário, depois "Hoje".
    novidades = [CHELSEA_HOJE, SPURS, SAO_PAULO_MADRUGADA, SAO_PAULO, PSV_SEM_HORARIO]
    [msg] = formatar_edicao(novidades, CFG, AGORA)

    assert msg.assunto == "esportes"
    assert [n.chave for n in msg.novidades] == [
        "jogo:São Paulo-Corinthians",
        "jogo:Chicago Bulls-San Antonio Spurs",
        "jogo_hoje:Chelsea-Leeds United",
        "jogo_hoje:PSV Eindhoven-FC Twente",
        "jogo_hoje:São Paulo-Fluminense",
    ]
    _confere("edicao_com_jogos", msg.texto)


def test_so_jogos_de_hoje_sem_resultados():
    [msg] = formatar_edicao([CHELSEA_HOJE], CFG, AGORA)
    _confere("edicao_so_agenda", msg.texto)


def test_penaltis_sem_link_e_escape_de_html():
    com_html = replace(
        CHELSEA_PENALTIS,
        jogo=replace(CHELSEA_PENALTIS.jogo, frase="Reds <3 & a shootout > all"),
    )
    [msg] = formatar_edicao([com_html], CFG, AGORA)
    _confere("edicao_penaltis", msg.texto)
    assert "&lt;3 &amp; a shootout &gt; all" in msg.texto


def test_edicao_vazia():
    [msg] = formatar_edicao([], CFG, AGORA)
    assert msg.texto == EDICAO_VAZIA
    assert msg.assunto is None and msg.novidades == ()


def test_uma_mensagem_por_assunto_na_ordem_de_prioridade():
    show = replace(
        CHELSEA_HOJE, assunto="shows", tipo="show", chave="show:1", titulo="Solomun @ DGTL"
    )
    msgs = formatar_edicao([show, SPURS], CFG, AGORA)
    assert [m.assunto for m in msgs] == ["esportes", "shows"]
    assert msgs[1].texto.startswith("<b>🎧 Shows</b>")
    assert msgs[1].novidades[0].chave == "show:1"  # numeração recomeça em cada mensagem
    assert "\n1. " in msgs[1].texto


def test_rodape_vai_na_ultima_mensagem():
    rodape = ["⚠️ ESPN (Chelsea) sem dados há 3 dias"]
    msgs = formatar_edicao([SPURS], CFG, AGORA, rodape=rodape)
    assert msgs[-1].texto.endswith("\n\n<i>⚠️ ESPN (Chelsea) sem dados há 3 dias</i>")

    [vazia] = formatar_edicao([], CFG, AGORA, rodape=rodape)
    assert vazia.texto.startswith(EDICAO_VAZIA)


@pytest.mark.parametrize(
    ("inicio", "esperado"),
    [
        (datetime(2026, 11, 12, 19, 45, tzinfo=FUSO), "19:45 "),
        (datetime(2026, 11, 13, 1, 30, tzinfo=FUSO), "01:30 (amanhã) "),
        (datetime(2026, 11, 15, 1, 30, tzinfo=FUSO), "01:30 (15/11) "),
    ],
)
def test_horario_dos_jogos_de_hoje(inicio, esperado):
    n = _nov(_jogo("A", "B", inicio), "jogo_hoje")
    [msg] = formatar_edicao([n], CFG, AGORA)
    assert f"1. {esperado}A × B" in msg.texto


# --- ver o resto --------------------------------------------------------------------------


def test_resto_compacto_agrupa_por_assunto_na_ordem_e_escapa():
    from datetime import datetime

    from personalnewsletter.formato import formatar_resto

    def n(chave, titulo, assunto, url=None):
        return Novidade(
            chave=chave, tipo="noticia", assunto=assunto, fonte="rss:x",
            quando=datetime(2026, 11, 13, tzinfo=FUSO), titulo=titulo, url=url,
        )  # fmt: skip

    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["ai", "milhas"],
            "assuntos": {
                "ai": {"nome": "AI", "emoji": "🤖", "edicoes": {"diaria": None}},
                "milhas": {"nome": "Milhas", "edicoes": {"diaria": None}},
            },
        }
    )
    omitidas = [
        n("1", "Um <b>", "ai", "https://x.com/?a=1&b=2"),
        n("2", "Dois", "milhas"),
        n("3", "Três", "ai"),
    ]

    texto = formatar_resto(omitidas, cfg, datetime(2026, 11, 13, 8, 0, tzinfo=FUSO))

    assert texto == (
        "<b>O resto da Edição de sex 13/11</b> (3)\n\n"
        "<i>🤖 AI</i>\n"
        '• <a href="https://x.com/?a=1&amp;b=2">Um &lt;b&gt;</a>\n'
        "• Três\n\n"
        "<i>Milhas</i>\n"
        "• Dois"
    )
