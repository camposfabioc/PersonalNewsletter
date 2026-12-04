"""Tradução de títulos em holandês para inglês (passo 4.3; spec 5.5): `gemma4:e2b` no Ollama do Pi.

Só os títulos que já entraram na Edição (depois do corte) são traduzidos, de uma vez, com
saída em JSON Schema (uma tradução por título, na ordem). A tradução fica em cache no SQLite.
Se o Ollama falhar, demorar ou devolver outra quantidade, fica o título original e a falha vai
para a saúde, como a dos embeddings. A tradução só muda o que se lê: o título registrado como
entregue (e usado no agrupamento) é o original.

Medição em 13/11 (Ollama 0.40.16): 20 títulos do ED em 69 s, 19 s de carga do modelo. Erros
vistos: "laadpalen" → "loading docks", "netcongestie" → "network congestion".
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from typing import Protocol

import httpx

from .estado import Estado
from .novidade import Novidade

URL_PADRAO = "http://localhost:11434"
MODELO_PADRAO = "gemma4:e2b"
PROMPT = (
    "Translate these Dutch news headlines into natural English, one translation per headline, "
    "in the same order. Keep names of people, places, shops and events as they are.\n\n"
)
ESQUEMA = {
    "type": "object",
    "properties": {"en": {"type": "array", "items": {"type": "string"}}},
    "required": ["en"],
}


class ErroDeTraducao(Exception):
    """O Ollama não traduziu (inacessível, lento demais ou resposta inutilizável)."""


class Tradutor(Protocol):
    modelo: str

    def traduzir(self, titulos: Sequence[str]) -> list[str]: ...


class Ollama:
    def __init__(
        self,
        http: httpx.Client,
        url: str = URL_PADRAO,
        modelo: str = MODELO_PADRAO,
        timeout: float = 300,
    ) -> None:
        self.http, self.url, self.modelo, self.timeout = http, url.rstrip("/"), modelo, timeout

    @classmethod
    def do_ambiente(cls, http: httpx.Client) -> Ollama:
        return cls(
            http,
            url=os.environ.get("OLLAMA_URL", URL_PADRAO),
            modelo=os.environ.get("PERSONALNEWSLETTER_TRADUCAO", MODELO_PADRAO),
        )

    def traduzir(self, titulos: Sequence[str]) -> list[str]:
        if not titulos:
            return []
        lista = "\n".join(f"{i}. {t}" for i, t in enumerate(titulos, start=1))
        corpo = {
            "model": self.modelo,
            "messages": [{"role": "user", "content": PROMPT + lista}],
            "format": ESQUEMA,
            "stream": False,
            "think": False,
            "keep_alive": 0,  # um modelo carregado por vez no Pi (pibot e EmailTriage usam outro)
            "options": {"temperature": 0},
        }
        try:
            r = self.http.post(f"{self.url}/api/chat", json=corpo, timeout=self.timeout)
        except httpx.TransportError as e:
            raise ErroDeTraducao(f"Ollama em {self.url}: {type(e).__name__}") from e
        if r.status_code != 200:
            raise ErroDeTraducao(f"Ollama: HTTP {r.status_code}: {r.text[:200]}")
        try:
            traducoes = json.loads(r.json()["message"]["content"])["en"]
        except (ValueError, KeyError, TypeError):
            raise ErroDeTraducao("Ollama: resposta sem a lista `en`") from None
        if len(traducoes) != len(titulos) or not all(isinstance(t, str) for t in traducoes):
            raise ErroDeTraducao(f"Ollama: {len(traducoes)} traduções para {len(titulos)} títulos")
        return [t.strip() or o for t, o in zip(traducoes, titulos, strict=True)]


def traduzir_holandes(
    novidades: Sequence[Novidade],
    tradutor: Tradutor,
    estado: Estado,
    agora: datetime,
    *,
    somente_leitura: bool = False,  # dry-run: usa o cache mas não grava
) -> list[Novidade]:
    """As mesmas Novidades, com `noticia.titulo_traduzido` nas que estão em holandês."""
    originais = list(
        dict.fromkeys(n.titulo for n in novidades if n.noticia and n.noticia.idioma == "nl")
    )
    if not originais:
        return list(novidades)
    prontas = estado.traducoes_em_cache(tradutor.modelo, originais)
    faltam = [t for t in originais if t not in prontas]
    if faltam:
        novas = dict(zip(faltam, tradutor.traduzir(faltam), strict=True))
        if not somente_leitura:
            estado.guardar_traducoes(tradutor.modelo, novas, agora)
        prontas.update(novas)
    return [
        replace(n, noticia=replace(n.noticia, titulo_traduzido=prontas[n.titulo]))
        if n.noticia and n.titulo in prontas
        else n
        for n in novidades
    ]
