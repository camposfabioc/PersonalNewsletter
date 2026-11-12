import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fabionewsletter import cli, edicao
from fabionewsletter.config import Config
from fabionewsletter.estado import Estado
from fabionewsletter.formato import EDICAO_VAZIA
from fabionewsletter.janela import FUSO
from fabionewsletter.novidade import Jogo, Novidade

QUI = datetime(2026, 11, 12, 8, 0, tzinfo=FUSO)

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["esportes", "shows", "musica"],
        "assuntos": {
            "esportes": {"nome": "Esportes", "edicoes": {"diaria": None, "sabado": None}},
            "shows": {"nome": "Shows", "edicoes": {"diaria": None}},
            "musica": {"nome": "Música", "edicoes": {"sabado": None}},
        },
        "seguidos": [
            {
                "id": "spurs",
                "nome": "Spurs",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "basketball", "liga": "nba", "time": "sa"}],
            },
            {
                "id": "chelsea",
                "nome": "Chelsea",
                "assunto": "esportes",
                "fontes": [{"tipo": "espn", "esporte": "soccer", "liga": "all", "time": "363"}],
            },
            {
                "id": "dj",
                "nome": "DJ",
                "assunto": "musica",  # só sábado: não pode ser coletado numa quinta
                "fontes": [{"tipo": "espn", "esporte": "soccer", "liga": "all", "time": "999"}],
            },
            {
                "id": "show",
                "nome": "Show",
                "assunto": "shows",
                "fontes": [{"tipo": "deezer", "artista_id": 1}],  # sem coletor ainda: pulada
            },
        ],
    }
)


def _novidade(seguido, chave, encerrado=True):
    jogo = Jogo(
        evento_id=chave,
        liga="x",
        competicao="x",
        inicio=QUI - timedelta(hours=6),
        horario_definido=True,
        mandante=f"{seguido} A",
        visitante=f"{seguido} B",
        mandante_id="1",
        visitante_id="2",
        encerrado=encerrado,
        placar_mandante=1,
        placar_visitante=0,
    )
    return Novidade(
        chave=chave,
        tipo="jogo",
        assunto="esportes",
        fonte=f"espn:{seguido}",
        quando=jogo.inicio,
        titulo=jogo.placar,
        seguido=seguido,
        jogo=jogo,
    )


class FalsoTelegram:
    def __init__(self, falhar_na=None):
        self.enviadas = []
        self.falhar_na = falhar_na

    def enviar(self, texto, *, silenciosa=False):
        if self.falhar_na is not None and len(self.enviadas) == self.falhar_na:
            self.falhar_na = None
            raise RuntimeError("Telegram fora do ar")
        self.enviadas.append((texto, silenciosa))
        return [len(self.enviadas)]


def _coletores(**por_seguido):
    """Coletor falso: devolve (ou levanta) o que foi dado para cada Seguido."""
    chamados = []

    def coletar(fonte, seguido, janela, http):
        chamados.append(seguido.id)
        r = por_seguido.get(seguido.id, [])
        if isinstance(r, Exception):
            raise r
        return r

    return {"espn": coletar}, chamados


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


def _executar(estado, coletores, telegram=None, agora=QUI, **kw):
    with httpx.Client() as http:
        return edicao.executar(
            CFG, estado, http, agora, mensageiro=telegram, coletores=coletores, **kw
        )


# --- sucesso ------------------------------------------------------------------------------


def test_edicao_coleta_formata_envia_e_registra(estado):
    coletores, chamados = _coletores(
        spurs=[_novidade("Spurs", "jogo:1")], chelsea=[_novidade("Chelsea", "jogo:2")]
    )
    tg = FalsoTelegram()

    r = _executar(estado, coletores, tg)

    assert chamados == ["spurs", "chelsea"]  # o DJ (só sábado) não é coletado na quinta
    assert r.enviada and r.tipo == "diaria"
    [(texto, silenciosa)] = tg.enviadas
    assert "Spurs A 1 × 0 Spurs B" in texto and "Chelsea A 1 × 0 Chelsea B" in texto
    assert silenciosa is False
    assert estado.ultima_entregue().janela_fim == QUI
    assert estado.ja_entregues(["jogo:1", "jogo:2"]) == {"jogo:1", "jogo:2"}
    assert estado.saude("espn:basketball/nba/sa").falhas_seguidas == 0


def test_so_a_primeira_mensagem_notifica(estado):
    show = _novidade("Show", "show:1")
    show = show.__class__(**{**show.__dict__, "assunto": "shows", "tipo": "show"})
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1"), show])
    tg = FalsoTelegram()

    _executar(estado, coletores, tg)

    assert [s for _, s in tg.enviadas] == [False, True]


def test_edicao_vazia_envia_uma_linha_e_move_a_janela(estado):
    coletores, _ = _coletores()
    tg = FalsoTelegram()

    _executar(estado, coletores, tg)

    assert tg.enviadas == [(EDICAO_VAZIA, False)]
    assert estado.ultima_entregue() is not None


def test_ja_entregue_nao_volta_no_dia_seguinte(estado):
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1")])
    _executar(estado, coletores, FalsoTelegram())

    tg = FalsoTelegram()
    _executar(estado, coletores, tg, agora=QUI + timedelta(days=1))
    assert tg.enviadas == [(EDICAO_VAZIA, False)]


# --- falhas -------------------------------------------------------------------------------


def test_fonte_quebrada_nao_derruba_a_edicao(estado):
    coletores, _ = _coletores(
        spurs=RuntimeError("ESPN 502"), chelsea=[_novidade("Chelsea", "jogo:2")]
    )
    tg = FalsoTelegram()

    r = _executar(estado, coletores, tg)

    assert r.enviada
    assert "Chelsea A 1 × 0 Chelsea B" in tg.enviadas[0][0]
    assert r.falhas == {"espn:basketball/nba/sa": "RuntimeError: ESPN 502"}
    saude = estado.saude("espn:basketball/nba/sa")
    assert saude.falhas_seguidas == 1 and "ESPN 502" in saude.ultimo_erro
    assert estado.saude("espn:soccer/all/363").falhas_seguidas == 0


def test_erro_geral_avisa_no_telegram_e_nao_move_a_janela(estado):
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1")])

    def ja_entregues_quebrado(chaves):
        raise RuntimeError("disco cheio")

    estado.ja_entregues = ja_entregues_quebrado
    tg = FalsoTelegram()

    with pytest.raises(edicao.ErroDaEdicao, match="disco cheio"):
        _executar(estado, coletores, tg)

    [(aviso, _)] = tg.enviadas
    assert aviso.startswith("⚠️ A Edição de hoje falhou: RuntimeError: disco cheio")
    assert estado.ultima_entregue() is None
    assert estado.ultima_edicao().status == "falhou"


def test_falha_no_meio_do_envio_nao_repete_o_que_ja_chegou(estado):
    show = _novidade("Show", "show:1")
    show = show.__class__(**{**show.__dict__, "assunto": "shows", "tipo": "show"})
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1"), show])
    tg = FalsoTelegram(falhar_na=1)  # Esportes sai, Shows falha

    with pytest.raises(edicao.ErroDaEdicao):
        _executar(estado, coletores, tg)

    assert estado.ultima_entregue() is None  # janela não andou
    assert estado.ja_entregues(["jogo:1", "show:1"]) == {"jogo:1"}  # Esportes já chegou

    tg2 = FalsoTelegram()
    _executar(estado, coletores, tg2, agora=QUI + timedelta(minutes=10))
    [(texto, _)] = tg2.enviadas
    assert "Show A" in texto and "Spurs" not in texto


# --- dry-run e proteção contra Edição dupla ----------------------------------------------


def test_dry_run_nao_envia_nem_grava(estado):
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1")], chelsea=RuntimeError("x"))

    r = _executar(estado, coletores, telegram=None, dry_run=True)

    assert "Spurs A 1 × 0 Spurs B" in r.mensagens[0].texto
    assert not r.enviada
    assert estado.ultima_edicao() is None
    assert estado.saude("espn:soccer/all/363") is None
    assert estado.ja_entregues(["jogo:1"]) == set()


def test_segunda_execucao_no_mesmo_dia_nao_envia(estado):
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1")])
    _executar(estado, coletores, FalsoTelegram())

    tg = FalsoTelegram()
    r = _executar(estado, coletores, tg, agora=QUI + timedelta(hours=2))
    assert r.pulada and tg.enviadas == []

    r = _executar(estado, coletores, tg, agora=QUI + timedelta(hours=2), forcar=True)
    assert r.enviada and tg.enviadas == [(EDICAO_VAZIA, False)]


def test_sabado_coleta_os_assuntos_do_sabado(estado):
    coletores, chamados = _coletores()
    _executar(estado, coletores, FalsoTelegram(), agora=QUI + timedelta(days=2))
    assert chamados == ["spurs", "chelsea", "dj"]


# --- CLI ----------------------------------------------------------------------------------


def test_cli_dry_run_imprime_a_edicao(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        edicao, "COLETORES", {"espn": lambda f, s, j, h: [_novidade(s.nome, f"jogo:{s.id}")]}
    )
    banco = tmp_path / "estado.sqlite"

    codigo = cli.main(
        [
            "--banco",
            str(banco),
            "--env",
            str(tmp_path / "nao-existe.env"),
            "edition",
            "--dry-run",
            "--agora",
            "2026-11-12T08:00",
        ]
    )

    saida = capsys.readouterr()
    assert codigo == 0
    assert "San Antonio Spurs A 1 × 0 San Antonio Spurs B" in saida.out
    assert "<b>" not in saida.out  # texto de terminal, sem HTML
    assert saida.out.rstrip().endswith("(dry-run: nada enviado, nada gravado)")
    with Estado(banco) as e:
        assert e.ultima_edicao() is None


def test_cli_sem_credenciais_do_telegram_falha_claro(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    codigo = cli.main(
        ["--banco", str(tmp_path / "e.sqlite"), "--env", str(tmp_path / "x.env"), "edition"]
    )
    assert codigo == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_cli_nao_loga_urls_do_httpx(tmp_path, monkeypatch, caplog):
    # A URL do Telegram contém o token; nem com -v ela pode ir para o log.
    monkeypatch.setattr(edicao, "COLETORES", {})
    cli.main(["--banco", str(tmp_path / "e.sqlite"), "-v", "edition", "--dry-run"])
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING


def test_texto_puro_para_o_terminal():
    html = '1. <b><a href="https://x/y?a=1&amp;b=2">São Paulo 0 × 0 Corinthians</a></b>\n   R&amp;B'
    assert cli._texto_puro(html) == ("1. São Paulo 0 × 0 Corinthians <https://x/y?a=1&b=2>\n   R&B")


def test_agora_sem_fuso_e_amsterdam():
    assert cli._data("2026-11-12T08:00") == datetime(2026, 11, 12, 7, 0, tzinfo=UTC)


# --- Fontes dos próprios Assuntos e janela por participação --------------------------------

CFG_NOTICIAS = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["ai"],
        "assuntos": {
            "ai": {
                "nome": "AI",
                "edicoes": {"diaria": {"teto": 3}, "sabado": {"janela": "semana"}},
                "fontes": [{"tipo": "rss", "url": "https://arstechnica.com/ai/feed/"}],
            }
        },
        "seguidos": [],
    }
)


def _coletor_espiao():
    vistos = []

    def coletar(fonte, seguido, janela, http):
        vistos.append((fonte, seguido, janela))
        return []

    return {"rss": coletar}, vistos


def test_fonte_do_assunto_e_coletada_com_o_assunto_preenchido(estado):
    coletores, vistos = _coletor_espiao()
    with httpx.Client() as http:
        r = edicao.executar(CFG_NOTICIAS, estado, http, QUI, dry_run=True, coletores=coletores)

    [(fonte, seguido, janela)] = vistos
    assert fonte.assunto == "ai" and seguido is None
    assert fonte.chave == "rss:https://arstechnica.com/ai/feed/"  # a saúde continua batendo
    assert janela == r.janela  # Diária: desde a última Edição


def test_janela_semana_no_sabado_olha_sete_dias(estado):
    coletores, vistos = _coletor_espiao()
    sabado = QUI + timedelta(days=2)
    with httpx.Client() as http:
        r = edicao.executar(CFG_NOTICIAS, estado, http, sabado, dry_run=True, coletores=coletores)

    [(_, _, janela)] = vistos
    assert janela.inicio == r.janela.inicio_semana
    assert janela.inicio == datetime(2026, 11, 7, 7, 0, tzinfo=UTC)  # sáb 07/11 08:00 Amsterdam
    assert janela.fim == r.janela.fim


def test_so_seguidos_deixa_de_fora_as_fontes_do_proprio_assunto(estado):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["games"],
            "assuntos": {
                "games": {
                    "nome": "Games",
                    "edicoes": {"diaria": {"so_seguidos": True}, "sabado": {"janela": "semana"}},
                    "fontes": [{"tipo": "rss", "url": "https://www.eurogamer.net/feed"}],
                }
            },
            "seguidos": [
                {
                    "id": "um-jogo",
                    "nome": "Um Jogo",
                    "assunto": "games",
                    "fontes": [{"tipo": "rss", "url": "https://um-jogo.com/feed"}],
                }
            ],
        }
    )
    coletores, vistos = _coletor_espiao()
    with httpx.Client() as http:
        edicao.executar(cfg, estado, http, QUI, dry_run=True, coletores=coletores)
        assert [f.url for f, _, _ in vistos] == ["https://um-jogo.com/feed"]  # quinta

        vistos.clear()
        edicao.executar(
            cfg, estado, http, QUI + timedelta(days=2), dry_run=True, coletores=coletores
        )
        assert [f.url for f, _, _ in vistos] == [
            "https://um-jogo.com/feed",
            "https://www.eurogamer.net/feed",
        ]  # sábado
