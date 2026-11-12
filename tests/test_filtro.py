import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from fabionewsletter import edicao
from fabionewsletter.config import Config, Filtro, FonteRss, carregar
from fabionewsletter.estado import Estado
from fabionewsletter.filtro import filtrar, manchete_e_resumo, motivo, passa
from fabionewsletter.fontes import rss
from fabionewsletter.janela import FUSO, janela_da_edicao
from fabionewsletter.novidade import Noticia, Novidade

RAIZ = Path(__file__).parent.parent
CFG = carregar(RAIZ / "config" / "assuntos.yaml")
MILHAS = CFG.assuntos["milhas"].filtro
ROTULADOS = json.loads((Path(__file__).parent / "fixtures" / "filtro" / "milhas.json").read_text())


def _manchete(item):
    return "\n".join([item["titulo"], " · ".join(item["tags"])])


def _motivo(item):
    return motivo(MILHAS, _manchete(item), item["resumo"])


# --- o Filtro real de Milhas contra 162 itens reais rotulados ----------------------------


def test_filtro_de_milhas_acerta_todos_os_itens_rotulados():
    erros = [
        f"{item['esperado']:>9}: {item['titulo']}  ← {_motivo(item)}"
        for item in ROTULADOS
        if passa(MILHAS, _manchete(item), item["resumo"]) != (item["esperado"] == "manter")
    ]
    assert not erros, "\n".join(erros)


def test_fixture_cobre_as_decisoes_do_leitor():
    motivos = {item.get("motivo") for item in ROTULADOS if item["esperado"] == "descartar"}
    assert {"hotel", "voo nacional", "Radar PPV", "assinatura/cadastro"} <= motivos
    assert len(ROTULADOS) == 162


@pytest.mark.parametrize(
    "titulo",
    [
        # spec: "inclui Clube Livelo"
        "Livelo oferece até 57% de desconto na compra de pontos para assinantes do Clube – "
        "milheiro a partir de R$ 29,50",
        "TAP Miles&Go oferece 20% de bônus nas transferências de pontos da Revolut",
        "Alerta PPV! Passagens internacionais a partir de 17.800 pontos + taxas",  # "nacionais"
    ],
)
def test_casos_que_tem_que_ficar(titulo):
    assert passa(MILHAS, titulo)


@pytest.mark.parametrize(
    "titulo",
    [
        "Gere o euro a partir de R$ 3,47 ao transferir pontos Azul para o ALL Accor",
        "Alerta PPV! Azul Fidelidade oferece voos para Curitiba a partir de 4.200 pontos",
        "Segue valendo! Assine o Clube Smiles e ganhe 10 mil milhas bônus",
        "Azul Fidelidade oferece até 15 pontos por real gasto no Magalu – incluindo Smartphones",
    ],
)
def test_casos_que_tem_que_sair(titulo):
    assert not passa(MILHAS, titulo)


# --- regras do Filtro ---------------------------------------------------------------------


def test_sem_acento_e_sem_maiusculas_dos_dois_lados():
    f = Filtro(incluir=["transferência"], excluir=["HOTEL"])
    assert passa(f, "TRANSFERENCIA com bônus")
    assert not passa(f, "Transferência para Hotéis… não: para o hotel")


def test_exclusao_olha_so_a_manchete_e_inclusao_olha_o_resumo_tambem():
    f = Filtro(incluir=["com pontos"], excluir=["nacionais"])
    assert passa(f, "Desconto em passagens", "resgate com pontos, inclusive trechos nacionais")
    assert not passa(f, "Trechos nacionais com pontos")


def test_sem_termos_de_inclusao_passa_tudo_que_nao_e_excluido():
    f = Filtro(excluir=["patrocinado"])
    assert passa(f, "qualquer coisa")
    assert not passa(f, "Conteúdo patrocinado")
    assert passa(None, "sem Filtro nenhum")


def test_motivo_diz_qual_termo_decidiu():
    f = Filtro(incluir=["bonus"], excluir=["accor"])
    assert motivo(f, "Bônus para o ALL Accor") == "excluído por 'accor'"
    assert motivo(f, "Bônus na Smiles") == "incluído por 'bonus'"
    assert motivo(f, "Notícia da Azul") == "descartado: nenhum termo de inclusão casou"


# --- onde o Filtro é aplicado -------------------------------------------------------------


def _noticia(titulo, assunto="milhas", seguido=None, tags=(), resumo=""):
    return Novidade(
        chave=f"noticia:{titulo}",
        tipo="noticia",
        assunto=assunto,
        fonte="rss:x",
        quando=datetime(2026, 11, 12, 6, 0, tzinfo=UTC),
        titulo=titulo,
        seguido=seguido,
        noticia=Noticia(veiculo="x", idioma="pt", resumo=resumo, tags=tags),
    )


def test_filtro_do_assunto_nao_vale_para_seguidos():
    hotel = "Hilton Honors oferece 120% de bônus na compra de pontos"
    assert filtrar([_noticia(hotel)], CFG) == []
    assert len(filtrar([_noticia(hotel, seguido="alguem")], CFG)) == 1


def test_tags_contam_como_manchete():
    n = _noticia("Até 30% OFF", tags=("Compre e pontue",), resumo="milheiro a R$ 10")
    assert manchete_e_resumo(n) == ("Até 30% OFF\nCompre e pontue", "milheiro a R$ 10")
    assert filtrar([n], CFG) == []


def test_filtro_da_fonte_vale_dentro_da_coleta():
    fonte = FonteRss(
        tipo="rss",
        url="https://passageirodeprimeira.com/feed/",
        assunto="milhas",
        filtro=Filtro(incluir=["Azul"]),
    )
    feed = (
        Path(__file__).parent / "fixtures" / "rss" / "passageiro_transferencia.xml"
    ).read_bytes()
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=feed)))
    janela = janela_da_edicao(datetime(2026, 11, 12, 18, 0, tzinfo=FUSO), None)

    novidades = rss.coletar(fonte, None, janela, http)

    assert novidades and all("azul" in n.titulo.lower() for n in novidades)


def test_edicao_descarta_o_que_o_filtro_do_assunto_rejeita(tmp_path):
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 15},
            "prioridade": ["milhas"],
            "assuntos": {
                "milhas": {
                    "nome": "Milhas",
                    "edicoes": {"diaria": None},
                    "filtro": MILHAS.model_dump(),
                    "fontes": [{"tipo": "rss", "url": "https://x.com/feed"}],
                }
            },
            "seguidos": [],
        }
    )
    candidatas = [
        _noticia("Smiles oferece até 375% de bônus na compra de milhas"),
        _noticia("Hilton Honors oferece 120% de bônus na compra de pontos"),
    ]
    with Estado(tmp_path / "e.sqlite") as estado, httpx.Client() as http:
        r = edicao.executar(
            cfg,
            estado,
            http,
            datetime(2026, 11, 12, 8, 0, tzinfo=FUSO),
            dry_run=True,
            coletores={"rss": lambda f, s, j, h: candidatas},
        )
    [msg] = r.mensagens
    assert [n.titulo for n in msg.novidades] == [candidatas[0].titulo]
