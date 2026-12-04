"""Embeddings de texto (passo 2.4): Ollama com `embeddinggemma` no Pi, cache no SQLite.

Serve ao agrupamento de notícias (2.5): a mesma história em Fontes diferentes, inclusive em
idiomas diferentes, dá vetores parecidos. Cada texto é calculado uma vez por modelo; o cache
guarda o vetor em float32 (768 × 4 bytes) e é apagado depois de `RETENCAO` sem uso.

O modelo sai da RAM logo depois de cada chamada (`keep_alive: 0`): o Ollama do Pi mantém um
modelo carregado por vez e o EmailTriage usa outro. Medições em
docs/research/2026-11-12-embeddings-no-pi.md.
"""

from __future__ import annotations

import hashlib
import math
import os
from array import array
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Protocol

import httpx

from .estado import Estado

URL_PADRAO = "http://localhost:11434"
MODELO_PADRAO = "embeddinggemma:300m-qat-q8_0"
# Prompt de tarefa do EmbeddingGemma (o modelo foi treinado com esses prefixos). O de similaridade
# de frases separou melhor "mesma história" de "história vizinha" que o de agrupamento
# (docs/research/2026-11-12-agrupamento.md).
PREFIXO = "task: sentence similarity | query: "
LOTE = 32
RETENCAO = timedelta(days=30)

Vetor = tuple[float, ...]


class ErroDeEmbedding(Exception):
    """O Ollama não respondeu ou respondeu algo inutilizável."""


class Calculador(Protocol):
    modelo: str

    def calcular(self, textos: Sequence[str]) -> list[Vetor]: ...


class Ollama:
    def __init__(
        self,
        http: httpx.Client,
        url: str = URL_PADRAO,
        modelo: str = MODELO_PADRAO,
        timeout: float = 120,
    ) -> None:
        self.http, self.url, self.modelo, self.timeout = http, url.rstrip("/"), modelo, timeout

    @classmethod
    def do_ambiente(cls, http: httpx.Client) -> Ollama:
        return cls(
            http,
            url=os.environ.get("OLLAMA_URL", URL_PADRAO),
            modelo=os.environ.get("PERSONALNEWSLETTER_EMBEDDINGS", MODELO_PADRAO),
        )

    def calcular(self, textos: Sequence[str]) -> list[Vetor]:
        if not textos:
            return []
        corpo = {"model": self.modelo, "input": list(textos), "keep_alive": 0}
        try:
            r = self.http.post(f"{self.url}/api/embed", json=corpo, timeout=self.timeout)
        except httpx.TransportError as e:
            raise ErroDeEmbedding(f"Ollama em {self.url} inacessível ({type(e).__name__})") from e
        if r.status_code != 200:
            raise ErroDeEmbedding(f"Ollama: HTTP {r.status_code}: {r.text[:200]}")
        try:
            vetores = r.json()["embeddings"]
        except (ValueError, KeyError):
            raise ErroDeEmbedding("Ollama: resposta sem `embeddings`") from None
        if len(vetores) != len(textos) or len({len(v) for v in vetores}) != 1:
            raise ErroDeEmbedding(
                f"Ollama: {len(vetores)} vetores para {len(textos)} textos, ou dimensões diferentes"
            )
        return [tuple(float(x) for x in v) for v in vetores]


class Embeddings:
    """Vetores com cache: só o que nunca foi calculado vai ao Ollama, em lotes."""

    def __init__(
        self,
        calculador: Calculador,
        estado: Estado,
        prefixo: str = PREFIXO,
        lote: int = LOTE,
        *,
        somente_leitura: bool = False,  # dry-run: usa o cache mas não grava nada
    ) -> None:
        self.calculador, self.estado, self.prefixo, self.lote = calculador, estado, prefixo, lote
        self.somente_leitura = somente_leitura

    def vetores(self, textos: Sequence[str], agora: datetime) -> list[Vetor]:
        """Um vetor por texto, na mesma ordem."""
        modelo = self.calculador.modelo
        prompts = [self.prefixo + t for t in textos]
        chaves = [_hash(p) for p in prompts]
        prontos = {
            h: _de_bytes(b)
            for h, b in self.estado.embeddings_em_cache(
                modelo, set(chaves), agora, marcar_uso=not self.somente_leitura
            ).items()
        }

        faltam = list(
            {h: p for h, p in zip(chaves, prompts, strict=True) if h not in prontos}.items()
        )
        for i in range(0, len(faltam), self.lote):
            lote = faltam[i : i + self.lote]
            novos = self.calculador.calcular([p for _, p in lote])
            calculados = {h: v for (h, _), v in zip(lote, novos, strict=True)}
            if not self.somente_leitura:
                self.estado.guardar_embeddings(
                    modelo, {h: _para_bytes(v) for h, v in calculados.items()}, agora
                )
            # o que volta do cache passou por float32; o recém-calculado também passa
            prontos.update({h: _de_bytes(_para_bytes(v)) for h, v in calculados.items()})
        return [prontos[h] for h in chaves]


def similaridade(a: Vetor, b: Vetor) -> float:
    """Cosseno entre dois vetores (1 = mesmo sentido, 0 = sem relação)."""
    produto = sum(x * y for x, y in zip(a, b, strict=True))
    normas = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return produto / normas if normas else 0.0


def _hash(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def _para_bytes(v: Vetor) -> bytes:
    return array("f", v).tobytes()


def _de_bytes(b: bytes) -> Vetor:
    a = array("f")
    a.frombytes(b)
    return tuple(a)
