"""Fonte GitHub Trending: Projetos de AI da semana (passo 4.4).

A página `github.com/trending?since=weekly` (sem API) traz ~15–25 repositórios com as estrelas
ganhas na semana ("6,055 stars this week"): é o ranking do sábado sem precisar de fotos diárias
das estrelas. Fica o que a descrição ou o nome ligam a AI (`TERMOS`); a ordem é a das estrelas
da semana. Um projeto já mostrado não volta (a chave é o repositório).

Ainda não: a busca da API por tópicos e os links do GitHub citados nas Fontes de AI/HN.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable

import httpx

from ..config import FonteGithubTrending, Seguido
from ..janela import Janela
from ..novidade import Novidade, Projeto
from . import ErroDeFonte, buscar

SITE = "https://github.com"
TERMOS = re.compile(
    r"\b(ai|a\.i\.|llms?|gpt\w*|claude|gemini|grok|llama|mistral|qwen|deepseek|openai|anthropic|"
    r"agents?|agentic|mcp|rag|"
    r"prompts?|skills?|copilot|inference|transformers?|diffusion|embeddings?|fine-?tun\w*|"
    r"vibe coding|coding assistant|chatbot|machine learning|deep learning|neural)\b",
    re.IGNORECASE,
)
_ARTIGO = re.compile(r'<article class="Box-row">(.*?)</article>', re.S)


def baixar(http: httpx.Client, url: str) -> str:
    return buscar(http, url).text


def coletar(
    fonte: FonteGithubTrending,
    seguido: Seguido | None,
    janela: Janela,
    http: httpx.Client,
    *,
    baixar: Callable[[httpx.Client, str], str] = baixar,
) -> list[Novidade]:
    assunto = seguido.assunto_da(fonte) if seguido else fonte.assunto
    if assunto is None:
        raise ValueError(f"{fonte.chave}: Fonte sem Assunto")
    pagina = baixar(http, f"{SITE}/trending?since={fonte.periodo}")
    artigos = _ARTIGO.findall(pagina)
    if not artigos:
        raise ErroDeFonte(f"{fonte.chave}: página do Trending sem repositórios")
    novidades = []
    for artigo in artigos:
        projeto = _projeto(artigo)
        if projeto is None or not TERMOS.search(f"{projeto.repo} {projeto.descricao}"):
            continue
        novidades.append(
            Novidade(
                chave=f"projeto:github:{projeto.repo.lower()}",
                tipo="projeto",
                assunto=assunto,
                fonte=fonte.chave,
                quando=janela.fim,
                titulo=f"{projeto.repo} — {projeto.descricao}",
                url=f"{SITE}/{projeto.repo}",
                seguido=seguido.id if seguido else None,
                projeto=projeto,
            )
        )
    return sorted(novidades, key=lambda n: -n.projeto.estrelas_periodo)


def _projeto(artigo: str) -> Projeto | None:
    nome = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([^"/]+/[^"/]+)"', artigo)
    periodo = re.search(r"([\d,]+)\s+stars? (?:this week|today|this month)", artigo)
    if not nome or not periodo:
        return None
    descricao = re.search(r'<p class="[^"]*">\s*(.*?)\s*</p>', artigo, re.S)
    total = re.search(r'href="/[^"]+/stargazers"[^>]*>.*?([\d,]+)\s*</a>', artigo, re.S)
    linguagem = re.search(r'itemprop="programmingLanguage">([^<]+)<', artigo)
    texto = html.unescape(re.sub(r"<[^>]+>", "", descricao.group(1))) if descricao else ""
    return Projeto(
        repo=nome.group(1),
        descricao=re.sub(r"\s+", " ", texto).strip(),
        estrelas_periodo=_numero(periodo.group(1)),
        estrelas=_numero(total.group(1)) if total else 0,
        linguagem=linguagem.group(1).strip() if linguagem else None,
    )


def _numero(texto: str) -> int:
    return int(texto.replace(",", ""))
