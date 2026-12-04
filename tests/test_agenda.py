"""Agenda de shows e clubs no sábado (feedback de 14/11) e o formato dos clubs."""

from datetime import date, datetime, timedelta

import httpx
import pytest

from personalnewsletter import edicao
from personalnewsletter.config import Config
from personalnewsletter.estado import Estado
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, fim_da_agenda
from personalnewsletter.novidade import Lancamento, Novidade, Show

SAB = datetime(2026, 11, 14, 8, 0, tzinfo=FUSO)
SEX = SAB - timedelta(days=1)

CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 30},
        "prioridade": ["shows", "musica"],
        "assuntos": {
            "shows": {"nome": "Shows", "emoji": "🎧", "edicoes": {"diaria": None, "sabado": None}},
            "musica": {
                "nome": "Música",
                "emoji": "🎵",
                "edicoes": {"sabado": {"janela": "semana"}},
            },
        },
        "seguidos": [
            {
                "id": "dixon",
                "nome": "Dixon",
                "assunto": "musica",
                "paises": ["*"],
                "fontes": [{"tipo": "ra_artista", "artista_id": "758", "assunto": "shows"}],
            },
            {
                "id": "melkweg",
                "nome": "Melkweg",
                "assunto": "musica",
                "fontes": [{"tipo": "ra_club", "club_id": "1"}],
            },
        ],
    }
)


def _show(
    evento, dia, fim=None, *, fonte="ra_artista:758", seguido="dixon", artistas=(), titulo=None
):
    assunto = "musica" if fonte.startswith("ra_club") else "shows"
    return Novidade(
        chave=f"show:ra:{evento}",
        tipo="show",
        assunto=assunto,
        fonte=fonte,
        quando=SAB - timedelta(days=40),
        titulo=titulo or f"Evento {evento}",
        url=f"https://ra.co/events/{evento}",
        seguido=seguido,
        show=Show(
            evento_id=evento,
            titulo=titulo or f"Evento {evento}",
            data=dia,
            fim=fim or dia,
            local="Lugar",
            cidade="Amsterdam",
            pais="NL",
            pais_nome="Netherlands",
            artistas=tuple(artistas),
        ),
    )


# --- janela da agenda ---------------------------------------------------------------------


def test_agenda_vai_ate_o_domingo_da_semana_que_vem():
    assert fim_da_agenda(SAB) == date(2026, 11, 22)
    assert fim_da_agenda(SAB + timedelta(days=7)) == date(2026, 11, 29)
    assert fim_da_agenda(datetime(2026, 11, 22, 9, 0, tzinfo=FUSO)) == date(2026, 11, 29)  # domingo


# --- na Edição ----------------------------------------------------------------------------

SHOWS = [
    _show("passado", date(2026, 11, 13)),
    _show("virada", date(2026, 11, 13), date(2026, 11, 14)),  # sexta à noite, acabou às 6h
    _show("hoje", date(2026, 11, 14)),
    _show("festival", date(2026, 11, 12), date(2026, 11, 15)),  # começou ontem, acaba amanhã
    _show("segunda", date(2026, 11, 16)),
    _show("domingo", date(2026, 11, 22)),  # o último dia
    _show("depois", date(2026, 11, 23)),
    _show("2027", date(2027, 5, 16)),
]


@pytest.fixture
def estado(tmp_path):
    with Estado(tmp_path / "estado.sqlite") as e:
        yield e


class FalsoTelegram:
    def __init__(self):
        self.enviadas = []

    def enviar(self, texto, *, silenciosa=False, teclado=None):
        self.enviadas.append(texto)
        return [len(self.enviadas)]


def _semear(estado, shows=SHOWS):
    """Tudo no acervo, anunciado há semanas: nada disso cairia na janela de anúncios."""
    estado.guardar_candidatas(shows, SAB - timedelta(days=30), lambda quando, visto, **kw: quando)


def _executar(estado, agora=SAB, shows=(), **kw):
    def coletar(fonte, seguido, janela, http):
        return list(shows)

    with httpx.Client() as http:
        return edicao.executar(
            CFG, estado, http, agora, coletores={"ra_artista": coletar, "ra_club": coletar}, **kw
        )


def _eventos(r):
    return [n.show.evento_id for m in r.mensagens for n in m.novidades if n.show]


def test_sabado_lista_os_shows_da_semana_mesmo_anunciados_ha_semanas(estado):
    _semear(estado)

    r = _executar(estado, dry_run=True)

    assert sorted(_eventos(r)) == ["domingo", "festival", "hoje", "segunda"]
    assert "Agenda até dom 22/11" in r.mensagens[0].texto  # e não vem o de 2027 nem o de 23/11


def test_diaria_traz_todo_show_assim_que_anunciado_com_a_data_que_for(estado):
    novos = [*SHOWS, _show("novo", date(2027, 5, 16))]
    estado.guardar_candidatas(novos, SEX - timedelta(hours=3), lambda q, visto, **kw: visto)

    r = _executar(estado, agora=SEX, dry_run=True)

    # tudo o que ainda não passou: de 13/11 (hoje) a 2027, sem limite de data
    assert sorted(_eventos(r)) == sorted(n.show.evento_id for n in novos)
    assert r.mensagens[0].texto.split("\n")[2] == "<i>Novos anúncios</i>"


def test_diaria_nao_traz_o_que_foi_anunciado_ha_semanas(estado):
    _semear(estado)  # anunciados há 40 dias, e ainda nunca entregues

    r = _executar(estado, agora=SEX, dry_run=True)

    assert _eventos(r) == []


def test_sabado_traz_o_que_um_dj_seguido_confirmou_na_semana_mesmo_para_2027(estado):
    # Anunciados na sexta às 20:00, depois da Diária e antes da Edição de Sábado.
    estado.guardar_candidatas(SHOWS, SAB - timedelta(hours=12), lambda q, visto, **kw: visto)

    r = _executar(estado, dry_run=True)

    # a agenda (14 a 22/11) e, por cima, os anunciados na semana de qualquer data
    assert sorted(_eventos(r)) == ["2027", "depois", "domingo", "festival", "hoje", "segunda"]
    texto = r.mensagens[0].texto
    assert texto.index("Agenda até dom 22/11") < texto.index("Novos anúncios da semana")
    assert texto.index("Novos anúncios da semana") < texto.index("Evento 2027")


def test_anuncio_da_semana_sai_no_sabado_e_nao_volta_na_diaria_nem_no_proximo(estado):
    estado.guardar_candidatas(SHOWS, SAB - timedelta(hours=12), lambda q, visto, **kw: visto)
    _executar(estado, mensageiro=FalsoTelegram())

    segunda = _executar(estado, agora=SAB + timedelta(days=2), dry_run=True)
    sabado = _executar(estado, agora=SAB + timedelta(days=7), dry_run=True)

    assert _eventos(segunda) == []
    assert _eventos(sabado) == []  # nem "depois" (23/11), que a agenda anterior não cobria


def test_anuncio_de_antes_da_semana_nao_entra_se_for_depois_da_agenda(estado):
    _semear(estado)  # visto há 30 dias: "depois" e "2027" não são desta semana

    r = _executar(estado, dry_run=True)

    assert "2027" not in _eventos(r) and "depois" not in _eventos(r)


def test_anuncio_da_semana_so_vale_para_dj_seguido_nao_para_club(estado):
    club = _show("clube-2027", date(2027, 3, 5), fonte="ra_club:1", seguido="melkweg")
    estado.guardar_candidatas([club], SAB - timedelta(hours=12), lambda q, visto, **kw: visto)

    r = _executar(estado, dry_run=True)

    assert _eventos(r) == []


def test_show_so_anunciado_na_diaria_entra_na_agenda(estado):
    _semear(estado)
    estado.registrar_entrega(
        "diaria",
        SEX - timedelta(days=1),
        SEX,
        [_entregue(SHOWS[3])],  # "segunda" saiu como anúncio
        SEX,
    )

    r = _executar(estado, dry_run=True)

    assert "segunda" in _eventos(r)


def test_show_da_agenda_de_outro_sabado_nao_se_repete(estado):
    _semear(estado)
    tg = FalsoTelegram()
    _executar(estado, mensageiro=tg)  # a agenda do sábado 14/11 sai de verdade

    r = _executar(estado, agora=SAB + timedelta(days=7), dry_run=True)  # sábado 21/11

    # só o que a agenda anterior não cobriu: "depois" (23/11); "domingo" (22/11) já saiu
    assert _eventos(r) == ["depois"]


def test_agenda_nao_vale_em_dry_run_nem_marca_nada(estado):
    _semear(estado)
    _executar(estado, dry_run=True)
    assert estado.ja_na_agenda([n.chave for n in SHOWS]) == set()


def test_shows_do_acervo_so_os_que_ainda_nao_passaram(estado):
    _semear(estado)
    chaves = {n.chave for n, _ in estado.shows_do_acervo(SAB)}
    assert "show:ra:passado" not in chaves
    assert {"show:ra:hoje", "show:ra:festival", "show:ra:2027"} <= chaves


def _entregue(n):
    from personalnewsletter.estado import NovidadeEntregue

    return NovidadeEntregue(n.chave, n.assunto, n.tipo, n.titulo, n.url, n.seguido)


# --- formato dos clubs --------------------------------------------------------------------


def _club(evento, dia, titulo, artistas=()):
    return _show(
        evento, dia, fonte="ra_club:1", seguido="melkweg", titulo=titulo, artistas=artistas
    )


def _lancamento():
    return Novidade(
        chave="l1",
        tipo="lancamento",
        assunto="musica",
        fonte="deezer:1",
        quando=SAB,
        titulo="Volkoder — 2026 Girls EP",
        seguido="dixon",
        lancamento=Lancamento(
            album_id="1",
            titulo="2026 Girls EP",
            tipo="ep",
            artistas=("Volkoder",),
            data=date(2026, 11, 13),
            selo="Diynamic",
        ),
    )


def test_clubs_numa_mensagem_a_parte_depois_dos_lancamentos():
    clube = _club("c1", date(2026, 11, 20), "Techno Tuesday")

    musica, clubs = formatar_edicao([_lancamento(), clube], CFG, SAB)

    assert musica.texto.startswith("<b>🎵 Música</b>\n\n1. ") and "Techno" not in musica.texto
    assert clubs.texto.startswith("<b>🎵 Música · Clubs</b>\n\n<i>Agenda até dom 22/11</i>\n1. ")
    assert [n.chave for n in clubs.novidades] == ["show:ra:c1"]
    assert [n.chave for n in musica.novidades] == ["l1"]  # numeração de cada mensagem recomeça


def test_so_clubs_gera_so_a_mensagem_de_clubs():
    [msg] = formatar_edicao([_club("c1", date(2026, 11, 20), "Techno Tuesday")], CFG, SAB)
    assert msg.texto.startswith("<b>🎵 Música · Clubs</b>")


def test_lineup_embaixo_do_evento_com_os_primeiros_nomes_e_o_resto():
    nomes = [
        "Gaskin",
        "Dennis Quin",
        "Joss Dean",
        "Laura De Greef",
        "Stef Davidse",
        "Kamma",
        "Prunk",
    ]
    artistas = [(str(i), n) for i, n in enumerate(nomes)]
    clube = _club("c1", date(2026, 11, 20), "Thuishaven with Gaskin", artistas)

    [msg] = formatar_edicao([clube], CFG, SAB)

    linhas = msg.texto.split("\n")
    assert linhas[-1] == "   Gaskin, Dennis Quin, Joss Dean, Laura De Greef, Stef Davidse +2"


def test_lineup_traz_o_seguido_que_ficaria_de_fora_com_estrela():
    nomes = ["A1", "A2", "A3", "A4", "A5", "A6", "Dixon"]
    artistas = [(str(i), n) for i, n in enumerate(nomes)]
    artistas[-1] = ("758", "Dixon")  # o id do RA de Dixon no CFG
    clube = _club("c1", date(2026, 11, 20), "Noite", artistas)

    [msg] = formatar_edicao([clube], CFG, SAB)

    assert msg.texto.split("\n")[-1] == "   A1, A2, A3, A4, A5, ⭐ Dixon +1"


@pytest.mark.parametrize(
    ("titulo", "artistas"),
    [
        ("Thuishaven with Enzo Siragusa 10HRS", [("1", "Enzo Siragusa")]),  # o título já diz
        ("Phantom Wizard", []),  # sem line-up no RA
    ],
)
def test_sem_lineup_redundante_ou_vazio_nao_ha_linha_extra(titulo, artistas):
    [msg] = formatar_edicao([_club("c1", date(2026, 11, 20), titulo, artistas)], CFG, SAB)

    assert len(msg.texto.split("\n")) == 4  # título, linha vazia, subtítulo, 1 evento


def test_lineup_escapa_html():
    clube = _club("c1", date(2026, 11, 20), "Noite", [("1", "A & B <live>"), ("2", "C")])
    [msg] = formatar_edicao([clube], CFG, SAB)
    assert msg.texto.split("\n")[-1] == "   A &amp; B &lt;live&gt;, C"


def test_shows_de_seguidos_levam_o_subtitulo_de_agenda_ou_de_anuncios():
    show = _show("s1", date(2026, 11, 16))

    [sabado] = formatar_edicao([show], CFG, SAB)
    [diaria] = formatar_edicao([show], CFG, SEX)

    assert sabado.texto.startswith("<b>🎧 Shows</b>\n\n<i>Agenda até dom 22/11</i>\n1. ")
    assert diaria.texto.startswith("<b>🎧 Shows</b>\n\n<i>Novos anúncios</i>\n1. ")


def test_sabado_separa_a_agenda_dos_anuncios_da_semana():
    agenda = _show("s1", date(2026, 11, 16))
    futuro = _show("s2", date(2027, 5, 16))

    [msg] = formatar_edicao([futuro, agenda], CFG, SAB)

    linhas = msg.texto.split("\n")
    assert linhas[2] == "<i>Agenda até dom 22/11</i>" and "Evento s1" in linhas[3]
    assert linhas[5] == "<i>Novos anúncios da semana</i>" and "Evento s2" in linhas[6]
    assert [n.show.evento_id for n in msg.novidades] == ["s1", "s2"]
