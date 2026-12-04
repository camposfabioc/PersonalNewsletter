from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from personalnewsletter.config import Config, FonteGithubTrending, carregar
from personalnewsletter.fontes import ErroDeFonte, github
from personalnewsletter.formato import formatar_edicao
from personalnewsletter.janela import FUSO, Janela
from personalnewsletter.orcamento import cortar

# github.com/trending?since=weekly em 13/11 (14 repositórios).
PAGINA = Path(__file__).parent / "fixtures" / "github" / "trending_weekly.html"
CFG = carregar(Path(__file__).parent.parent / "config" / "assuntos.yaml")
AGORA = datetime(2026, 11, 14, 8, 0, tzinfo=FUSO)
JANELA = Janela(AGORA - timedelta(days=7), AGORA, AGORA - timedelta(days=7))
FONTE = FonteGithubTrending(tipo="github_trending", assunto="projetos-ai")


def baixar_fixture(http, url, pagina=None):
    assert url == "https://github.com/trending?since=weekly"
    return pagina if pagina is not None else PAGINA.read_text()


def _coletar(pagina=None):
    baixar = partial(baixar_fixture, pagina=pagina)
    return github.coletar(FONTE, None, JANELA, httpx.Client(), baixar=baixar)


def test_so_projetos_de_ai_em_ordem_de_estrelas_da_semana():
    novidades = _coletar()
    repos = [n.projeto.repo for n in novidades]
    assert "sherlock-project/sherlock" not in repos  # busca de contas em redes sociais
    assert "google-deepmind/mujoco" not in repos  # simulador de física
    assert repos[:3] == [
        "cloudflare/security-audit-skill",
        "milind-soni/OpenMausBot",
        "mattpocock/skills",
    ]
    estrelas = [n.projeto.estrelas_periodo for n in novidades]
    assert estrelas == sorted(estrelas, reverse=True)

    n = novidades[0]
    assert n.tipo == "projeto" and n.assunto == "projetos-ai"
    assert n.chave == "projeto:github:cloudflare/security-audit-skill"
    assert n.url == "https://github.com/cloudflare/security-audit-skill"
    assert n.projeto.estrelas_periodo == 10_700 and n.projeto.estrelas == 71_514


def test_pagina_sem_repositorios_e_erro():
    with pytest.raises(ErroDeFonte, match="sem repositórios"):
        _coletar("<html><title>Just a moment...</title></html>")


def test_sabado_traz_os_dez_com_mais_estrelas():
    novidades = _coletar()
    corte = cortar(novidades, CFG, "sabado")
    escolhidos = [n.projeto.repo for n in corte.escolhidas]
    assert len(novidades) > 10  # a fixture tem mais de 10 de AI: o teto é que corta
    assert escolhidos == [n.projeto.repo for n in novidades[:10]]
    assert escolhidos[0] == "cloudflare/security-audit-skill"


def test_formato():
    cfg = Config.model_validate(
        {
            "orcamento_minutos": {"diaria": 5, "sabado": 30},
            "prioridade": ["projetos-ai"],
            "assuntos": {
                "projetos-ai": {"nome": "Projetos de AI", "emoji": "🛠️", "edicoes": {"sabado": None}}
            },
        }
    )
    [msg] = formatar_edicao(_coletar()[:1], cfg, AGORA)
    assert msg.texto.split("\n")[2] == (
        '1. <a href="https://github.com/cloudflare/security-audit-skill">'
        "cloudflare/security-audit-skill</a> — A coding-agent skill for multi-phase security "
        "audits with independently verified, machine-readable findings "
        "<i>(+10.700 ★ na semana)</i>"
    )


@pytest.mark.live
def test_ao_vivo_trending_ainda_tem_o_formato_esperado():
    from personalnewsletter.fontes import cliente_http

    with cliente_http() as http:
        novidades = github.coletar(FONTE, None, JANELA, http)
    assert len(novidades) >= 3 and all(n.projeto.estrelas_periodo > 0 for n in novidades)
