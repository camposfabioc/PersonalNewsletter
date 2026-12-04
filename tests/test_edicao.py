import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import RAIZ

from personalnewsletter import acervo, cli, edicao
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.formato import EDICAO_VAZIA
from personalnewsletter.janela import FUSO
from personalnewsletter.novidade import Jogo, Noticia, Novidade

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
        self.teclados = []
        self.falhar_na = falhar_na

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        if self.falhar_na is not None and len(self.enviadas) == self.falhar_na:
            self.falhar_na = None
            raise RuntimeError("Telegram fora do ar")
        self.enviadas.append((texto, silenciosa))
        self.teclados.append(teclado)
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
    config = tmp_path / "assuntos.yaml"
    config.write_bytes((RAIZ / "config" / "assuntos.yaml").read_bytes())
    (tmp_path / "seguidos.yaml").write_bytes(
        (RAIZ / "tests" / "fixtures" / "config" / "seguidos.yaml").read_bytes()
    )

    codigo = cli.main(
        [
            "--config",
            str(config),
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


# --- acervo: Fontes acumuláveis e janela por participação ---------------------------------

CFG_NOTICIAS = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 15},
        "prioridade": ["ai", "games"],
        "assuntos": {
            "ai": {
                "nome": "AI",
                "edicoes": {"diaria": {"teto": 3}, "sabado": {"janela": "semana"}},
                "fontes": [{"tipo": "rss", "url": "https://arstechnica.com/ai/feed/"}],
            },
            "games": {
                "nome": "Games",
                "edicoes": {"diaria": {"so_seguidos": True}, "sabado": {"janela": "semana"}},
                "fontes": [{"tipo": "rss", "url": "https://www.eurogamer.net/feed"}],
            },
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
TER = QUI - timedelta(days=2)
SAB = QUI + timedelta(days=2)


def _noticia(titulo, quando):
    return Novidade(
        chave=f"noticia:{titulo}",
        tipo="noticia",
        assunto="?",
        fonte="?",
        quando=quando,
        titulo=titulo,
        noticia=Noticia(veiculo="x", idioma="en"),
    )


def _feeds(**por_url):
    """Coletor RSS falso: cada URL devolve suas notícias com Fonte, Assunto e Seguido certos."""
    chamados = []

    def coletar(fonte, seguido, janela, http):
        chamados.append((fonte, seguido, janela))
        return [
            replace(
                n,
                fonte=fonte.chave,
                assunto=seguido.assunto_da(fonte) if seguido else fonte.assunto,
                seguido=seguido.id if seguido else None,
                chave=f"{n.chave}@{fonte.url}",
            )
            for n in por_url.get(fonte.url, [])
            if janela.contem(n.quando)
        ]

    return {"rss": coletar}, chamados


def _titulos(r):
    return sorted(n.titulo for m in r.mensagens for n in m.novidades)


def _edicao(estado, agora, coletores, **kw):
    with httpx.Client() as http:
        return edicao.executar(CFG_NOTICIAS, estado, http, agora, coletores=coletores, **kw)


def _coleta(estado, agora, coletores):
    with httpx.Client() as http:
        return edicao.coletar(CFG_NOTICIAS, estado, http, agora, coletores=coletores)


def test_toda_fonte_acumulavel_e_coletada_com_assunto_e_janela_ampla(estado):
    coletores, chamados = _feeds()
    _edicao(estado, QUI, coletores, dry_run=True)

    urls = [f.url for f, _, _ in chamados]
    # Games é só_seguidos na quinta, mas a Fonte dele vai para o acervo mesmo assim (sábado).
    assert urls == [
        "https://um-jogo.com/feed",
        "https://arstechnica.com/ai/feed/",
        "https://www.eurogamer.net/feed",
    ]
    ars, seguido, janela = chamados[1]
    assert ars.assunto == "ai" and seguido is None
    assert ars.chave == "rss:https://arstechnica.com/ai/feed/"  # a saúde continua batendo
    assert janela.fim == QUI and janela.fim - janela.inicio == acervo.RETENCAO


def test_noticia_vista_na_terca_entra_no_sabado_mesmo_fora_do_feed(estado):
    noticia = _noticia("GTA 6 bate recorde", TER - timedelta(hours=1))
    coletores, _ = _feeds(**{"https://www.eurogamer.net/feed": [noticia]})
    assert _coleta(estado, TER, coletores).novas == 1

    vazio, _ = _feeds()  # no sábado o item já saiu do feed
    assert _titulos(_edicao(estado, SAB, vazio, dry_run=True)) == ["GTA 6 bate recorde"]


def test_diaria_so_le_a_janela_dela_e_so_seguidos_vale_na_leitura(estado):
    antiga = _noticia("AI de terça", TER - timedelta(hours=1))
    recente = _noticia("AI de quarta à noite", QUI - timedelta(hours=10))
    do_seguido = _noticia("Um Jogo ganha data", QUI - timedelta(hours=10))
    do_assunto = _noticia("Notícia geral de games", QUI - timedelta(hours=10))
    coletores, _ = _feeds(
        **{
            "https://arstechnica.com/ai/feed/": [antiga, recente],
            "https://um-jogo.com/feed": [do_seguido],
            "https://www.eurogamer.net/feed": [do_assunto],
        }
    )
    _coleta(estado, TER, coletores)
    _coleta(estado, QUI - timedelta(hours=9), coletores)

    quinta = _edicao(estado, QUI, coletores, dry_run=True)
    assert _titulos(quinta) == ["AI de quarta à noite", "Um Jogo ganha data"]

    sabado = _edicao(estado, SAB, coletores, dry_run=True)
    assert "Notícia geral de games" in _titulos(sabado)
    assert "AI de terça" in _titulos(sabado)  # AI no sábado: semana inteira


def test_dry_run_le_o_acervo_mas_nao_grava(estado):
    noticia = _noticia("Vista agora", QUI - timedelta(hours=2))
    coletores, _ = _feeds(**{"https://arstechnica.com/ai/feed/": [noticia]})

    r = _edicao(estado, QUI, coletores, dry_run=True)

    assert _titulos(r) == ["Vista agora"]
    assert estado.candidatas(QUI - timedelta(days=30), QUI) == []
    assert estado.saude("rss:https://arstechnica.com/ai/feed/") is None


def test_edicao_de_verdade_grava_o_acervo_e_a_saude(estado):
    noticia = _noticia("Vista agora", QUI - timedelta(hours=2))
    coletores, _ = _feeds(**{"https://arstechnica.com/ai/feed/": [noticia]})

    _edicao(estado, QUI, coletores, mensageiro=FalsoTelegram())

    [(n, momento)] = estado.candidatas(QUI - timedelta(days=30), QUI)
    assert n.titulo == "Vista agora"
    assert momento == noticia.quando  # primeira coleta do feed: vale a data de publicação
    assert estado.saude("rss:https://arstechnica.com/ai/feed/").falhas_seguidas == 0


def test_fonte_que_saiu_do_yaml_nao_volta_do_acervo(estado):
    noticia = _noticia("De um feed removido", QUI - timedelta(hours=2))
    estado.guardar_candidatas(
        [replace(noticia, fonte="rss:https://removido.com/feed", assunto="ai")],
        QUI - timedelta(hours=1),
        acervo.momento,
    )
    coletores, _ = _feeds()
    assert _titulos(_edicao(estado, QUI, coletores, dry_run=True)) == []


def test_falha_na_coleta_periodica_entra_na_saude(estado):
    def quebrado(fonte, seguido, janela, http):
        raise RuntimeError("502")

    r = _coleta(estado, TER, {"rss": quebrado})

    assert set(r.falhas) == {
        "rss:https://um-jogo.com/feed",
        "rss:https://arstechnica.com/ai/feed/",
        "rss:https://www.eurogamer.net/feed",
    }
    assert estado.saude("rss:https://www.eurogamer.net/feed").falhas_seguidas == 1


def test_coleta_periodica_apaga_o_que_passou_da_retencao(estado):
    velha = _noticia("Velha", TER - timedelta(days=20))
    estado.guardar_candidatas(
        [replace(velha, fonte="rss:https://arstechnica.com/ai/feed/", assunto="ai")],
        TER - timedelta(days=20),
        acervo.momento,
    )
    coletores, _ = _feeds()
    assert _coleta(estado, TER, coletores).apagadas == 1


def test_cli_collect_grava_o_acervo(tmp_path, monkeypatch, capsys):
    noticia = _noticia("Vista pela coleta", QUI - timedelta(hours=2))
    coletores, _ = _feeds(**{"https://arstechnica.com/ai/feed/": [noticia]})
    monkeypatch.setattr(edicao, "COLETORES", coletores)
    config = tmp_path / "assuntos.yaml"
    config.write_text(
        "orcamento_minutos: {diaria: 5, sabado: 15}\n"
        "prioridade: [ai]\n"
        "assuntos:\n"
        "  ai:\n"
        "    nome: AI\n"
        "    edicoes: {diaria: null}\n"
        '    fontes: [{tipo: rss, url: "https://arstechnica.com/ai/feed/"}]\n'
        "seguidos: []\n"
    )
    banco = tmp_path / "e.sqlite"

    codigo = cli.main(
        ["--config", str(config), "--banco", str(banco), "collect", "--agora", "2026-11-12T08:00"]
    )

    assert codigo == 0
    assert "1 nova(s) no acervo" in capsys.readouterr().err
    with Estado(banco) as e:
        [(n, _)] = e.candidatas(QUI - timedelta(days=1), QUI)
        assert n.titulo == "Vista pela coleta"


def test_mensagem_vai_com_botoes_e_os_itens_ficam_guardados(estado):
    coletores, _ = _coletores(
        spurs=[_novidade("Spurs", "jogo:1")], chelsea=[_novidade("Chelsea", "jogo:2")]
    )
    tg = FalsoTelegram()

    _executar(estado, coletores, tg)

    [teclado] = tg.teclados
    assert [b.dados for b in teclado[0]] == ["n:1", "n:2"]
    mensagem_id = 1  # o FalsoTelegram numera as mensagens a partir de 1
    assert estado.total_de_itens(mensagem_id) == 2
    assert {estado.item(mensagem_id, n).chave for n in (1, 2)} == {"jogo:1", "jogo:2"}


def test_edicao_vazia_e_dry_run_nao_levam_botoes(estado):
    coletores, _ = _coletores()
    tg = FalsoTelegram()
    _executar(estado, coletores, tg)
    assert tg.teclados == [None]

    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:9")])
    r = _executar(estado, coletores, None, dry_run=True, forcar=True)
    assert r.mensagens and estado.total_de_itens(1) == 0


# --- Preferências -------------------------------------------------------------


def test_seguido_silenciado_some_da_proxima_edicao(estado):
    coletores, _ = _coletores(
        spurs=[_novidade("Spurs", "jogo:1")], chelsea=[_novidade("Chelsea", "jogo:2")]
    )
    estado.silenciar(
        "esportes", "seguido", "Chelsea", "Chelsea (Esportes)", QUI
    )  # o fake grava o nome
    tg = FalsoTelegram()

    r = _executar(estado, coletores, tg)

    [(texto, _)] = tg.enviadas
    assert "Spurs A" in texto and "Chelsea" not in texto
    assert estado.ja_entregues(["jogo:1", "jogo:2"]) == {"jogo:1"}  # silenciado não é entregue
    assert r.enviada


def test_silencio_desfeito_traz_o_seguido_de_volta(estado):
    coletores, _ = _coletores(chelsea=[_novidade("Chelsea", "jogo:2")])
    silencio_id, _ = estado.silenciar("esportes", "seguido", "Chelsea", "Chelsea", QUI)
    estado.desfazer_silencio(silencio_id, QUI)
    tg = FalsoTelegram()

    _executar(estado, coletores, tg)

    assert "Chelsea A" in tg.enviadas[0][0]


def test_votos_reordenam_os_assuntos_na_mensagem(estado):
    show = _novidade("Show", "show:1")
    show = show.__class__(**{**show.__dict__, "assunto": "shows", "tipo": "show"})
    coletores, _ = _coletores(spurs=[_novidade("Spurs", "jogo:1"), show])
    # Esportes é o 1º da prioridade; 4 👎 (1 posição por 3 votos) passam Shows na frente.
    itens = [_novidade("Spurs", f"velho:{i}") for i in range(4)]
    estado.guardar_itens(99, [n.__class__(**{**n.__dict__, "seguido": None}) for n in itens], QUI)
    for i in range(1, 5):
        estado.registrar_feedback(99, i, "ruim", QUI)
    tg = FalsoTelegram()

    _executar(estado, coletores, tg)

    assert ["Shows" in t[0] for t in tg.enviadas] == [True, False]
    assert "Spurs" in tg.enviadas[1][0]
