"""Fontes: cada módulo busca conteúdo externo e devolve Novidades candidatas."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

USER_AGENT = "FabioNewsletter/0.1 (+uso pessoal)"


class ErroDeFonte(Exception):
    """Uma Fonte não respondeu ou respondeu algo inutilizável. Não derruba a Edição."""


def cliente_http() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def buscar_json(
    http: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    *,
    tentativas: int = 3,
    dormir: Callable[[float], None] = time.sleep,
) -> Any:
    """GET com novas tentativas em 429/5xx/falha de rede (espera 1 s, 2 s…)."""
    erro = ""
    for tentativa in range(1, tentativas + 1):
        try:
            resposta = http.get(url, params=params)
        except httpx.TransportError as e:
            erro = f"falha de rede ({type(e).__name__})"
        else:
            if resposta.status_code == 429 or resposta.status_code >= 500:
                erro = f"HTTP {resposta.status_code}"
            elif resposta.status_code >= 400:
                raise ErroDeFonte(f"{url}: HTTP {resposta.status_code}")
            else:
                try:
                    return resposta.json()
                except ValueError:
                    raise ErroDeFonte(f"{url}: resposta não é JSON") from None
        if tentativa < tentativas:
            dormir(float(tentativa))
    raise ErroDeFonte(f"{url}: {erro} após {tentativas} tentativas")
