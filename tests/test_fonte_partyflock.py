from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.config import Config, Seguido, carregar
from personalnewsletter.estado import Estado
from personalnewsletter.fontes import ErroDeFonte, Ritmo, partyflock
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, Janela

# Páginas reais de organização em 13/11.
FIXTURES = Path(__file__).parent / "fixtures" / "partyflock"
PAGINAS = {
    "4591": "organizacao_4591_geheime_liefde.html",
    "10211": "organizacao_10211_bontgenoten.html",
}
AGORA = datetime(2026, 11, 13, 8, 0, tzinfo=FUSO)
JANELA = Janela(AGORA - timedelta(days=15), AGORA, AGORA - timedelta(days=15))


def baixar_fixture(http, url, extras=None):
    org = url.rsplit("/", 1)[1]
    assert url == f"https://partyflock.nl/organization/{org}"
    if extras and org in extras:
        return extras[org]
    return (FIXTURES / PAGINAS[org]).read_text()


def _seguido(id_, nome, org, **extra):
    return Seguido(
        id=id_,
        nome=nome,
        assunto="shows",
        fontes=[{"tipo": "partyflock", "organizacao_id": org}],
        **extra,
    )


GEHEIME = _seguido("geheime-liefde", "Geheime Liefde", "4591")
BONTGENOTEN = _seguido("bontgenoten", "Bontgenoten", "10211")


def _coletar(seguido, janela=JANELA, **extras):
    [fonte] = seguido.fontes
    baixar = partial(baixar_fixture, extras=extras)
    return partyflock.coletar(fonte, seguido, janela, httpx.Client(), baixar=baixar, ritmo=Ritmo(0))


def test_proximos_eventos_da_organizacao():
    novidades = {n.show.evento_id: n for n in _coletar(GEHEIME)}
    # 01/05 ainda sem página própria (link da série); 08/05 com página da festa.
    assert set(novidades) == {"geheime-liefde-nl:2027-05-01", "494684"}

    n = novidades["494684"]
    assert n.tipo == "show" and n.assunto == "shows" and n.seguido == "geheime-liefde"
    assert n.chave == "show:partyflock:494684" and n.fonte == "partyflock:4591"
    assert n.url == "https://partyflock.nl/party/494684:Geheime-Liefde"
    assert n.quando == JANELA.inicio  # sem data de anúncio: a 1ª coleta não traz o já marcado
    s = n.show
    assert (s.titulo, s.local, s.cidade, s.pais) == (
        "Geheime Liefde",
        "Fort bij de Vechten",
        "Bunnik",
        "NL",
    )
    assert s.data == date(2027, 5, 8) and s.fim == date(2027, 5, 9)
    assert novidades["geheime-liefde-nl:2027-05-01"].url == (
        "https://partyflock.nl/event/geheime-liefde-nl"
    )


def test_festival_e_edicao_de_verao():
    titulos = {n.show.titulo: n.show.data for n in _coletar(BONTGENOTEN)}
    assert titulos == {
        "Bontgenoten Festival": date(2027, 6, 5),
        "Zongenoten Festival": date(2027, 9, 11),
    }


def _pagina(*eventos):
    cabeca = '<html><title>X - alle evenementen</title><a href="/organization/4591:X">'
    return cabeca + "".join(eventos) + "</html>"


def _evento(url, inicio, fim, pais="NL", status="EventScheduled"):
    return f"""<tbody class="hl" itemprop="event" itemscope itemtype="https://schema.org/Event">
<meta itemprop="eventStatus" content="https://schema.org/{status}" />
<meta itemprop="startDate" content="{inicio}" /><meta itemprop="endDate" content="{fim}" />
<meta itemprop="url" content="{url}" /><span itemprop="name">Festa &amp; Cia</span>
<span itemprop="location" itemscope><meta itemprop="name" content="Local" />
<span itemprop="address" itemscope><meta itemprop="addressLocality" content="Gent" />
<span itemprop="addressCountry" itemscope><meta itemprop="name" content="Belgi&euml;" />
<meta itemprop="alternateName" content="{pais}" /></span></span></span></tbody>"""


DEZ = ("2026-12-01T22:00:00+01:00", "2026-12-02T05:00:00+01:00")
ONTEM = ("2026-11-11T22:00:00+01:00", "2026-11-12T05:00:00+01:00")


def _festa(id_, datas=DEZ, **extra):
    return _evento(f"https://partyflock.nl/party/{id_}:X", *datas, **extra)


def test_cancelado_terminado_e_fora_dos_paises_ficam_de_fora():
    pagina = _pagina(
        _festa("1"),
        _festa("2", status="EventCancelled"),
        _festa("3", ONTEM),
        _festa("4", pais="BE"),
    )
    [n] = _coletar(GEHEIME, **{"4591": pagina})
    assert n.show.evento_id == "1" and n.show.titulo == "Festa & Cia"

    so_be = GEHEIME.model_copy(update={"paises": ["NL", "BE"]})
    assert {n.show.evento_id for n in _coletar(so_be, **{"4591": pagina})} == {"1", "4"}


def test_pais_gb_vira_uk_como_no_ra():
    seguido = GEHEIME.model_copy(update={"paises": ["UK"]})
    [n] = _coletar(seguido, **{"4591": _pagina(_festa("9", pais="GB"))})
    assert n.show.pais == "UK"


def test_organizacao_sem_eventos_e_pagina_estranha():
    assert _coletar(GEHEIME, **{"4591": _pagina()}) == []
    desafio = "<html><title>Just a moment...</title><body>Verifying you are human</body></html>"
    with pytest.raises(ErroDeFonte, match="desafio do Cloudflare"):
        _coletar(GEHEIME, **{"4591": desafio})


def test_formato_igual_ao_dos_festivais_do_ra():
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["shows"],
            "assuntos": {"shows": {"nome": "Shows", "emoji": "🎧", "edicoes": {"diaria": None}}},
            "seguidos": [BONTGENOTEN.model_dump()],
        }
    )
    festival = next(n for n in _coletar(BONTGENOTEN) if n.show.titulo == "Bontgenoten Festival")
    [msg] = formatar_edicao([festival], cfg, AGORA)
    assert msg.texto.endswith(
        '1. <a href="https://partyflock.nl/event/bontgenoten-festival-nl">'
        "⭐ Bontgenoten Festival</a> <i>(Karpendonkse plas, Eindhoven · sáb 05/06/2027)</i>"
    )


def test_evento_novo_chega_uma_vez_e_o_ja_marcado_nao(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["shows"],
            "assuntos": {"shows": {"nome": "Shows", "edicoes": {"diaria": None}}},
            "seguidos": [BONTGENOTEN.model_dump()],
        }
    )
    pagina = (FIXTURES / PAGINAS["10211"]).read_text()
    so_o_festival = pagina.replace("zongenoten-festival-nl", "x").replace("Zongenoten", "X")
    so_o_festival = so_o_festival.replace('content="2027-09-11', 'content="2025-09-11')
    paginas = {"10211": so_o_festival}

    def coletar(fonte, seguido, janela, http):
        baixar = partial(baixar_fixture, extras=paginas)
        return partyflock.coletar(fonte, seguido, janela, http, baixar=baixar, ritmo=Ritmo(0))

    class Telegram:
        def __init__(self):
            self.textos = []

        def enviar(self, texto, *, silenciosa=False, teclado=None):
            self.textos.append(texto)
            return [len(self.textos)]

    coletores = {"partyflock": coletar}
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        quinta = AGORA - timedelta(days=1)
        edicao.coletar(cfg, estado, http, quinta - timedelta(hours=1), coletores=coletores)
        tg = Telegram()
        edicao.executar(cfg, estado, http, quinta, mensageiro=tg, coletores=coletores)
        assert tg.textos == ["Nada novo hoje ✌️"]  # o Bontgenoten já estava marcado

        paginas.clear()  # o Zongenoten 2027 aparece no Partyflock
        tg = Telegram()
        edicao.executar(cfg, estado, http, AGORA, mensageiro=tg, coletores=coletores)
        assert "Zongenoten Festival" in tg.textos[0] and "Bontgenoten Festival" not in tg.textos[0]


def _fontes_do_yaml():
    cfg = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
    return [(s, f) for s in cfg.seguidos for f in s.fontes if f.tipo == "partyflock"]


def test_yaml_organizacoes_do_partyflock():
    ids = {s.id: f.organizacao_id for s, f in _fontes_do_yaml()}
    assert ids == {
        "slacker-85": "20046",
        "house-feeling": "17505",
        "full-circle": "10413",
        "bontgenoten": "10211",
        "geheime-liefde": "4591",
    }
    for s, f in _fontes_do_yaml():
        assert s.assunto_da(f) == "shows", s.id


@pytest.mark.live
@pytest.mark.parametrize(
    ("seguido", "fonte"), _fontes_do_yaml(), ids=lambda x: getattr(x, "id", "")
)
def test_ao_vivo_organizacao_existe(seguido, fonte):
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        pagina = partyflock.baixar(http, f"{partyflock.SITE}/organization/{fonte.organizacao_id}")
    assert seguido.nome.split()[0].lower() in pagina.lower()
