"""Fontes: cada módulo busca conteúdo externo e devolve Novidades candidatas."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

USER_AGENT = "PersonalNewsletter/0.1 (+uso pessoal)"


class Ritmo:
    """Garante um intervalo mínimo entre requisições (limites de uso das APIs)."""

    def __init__(
        self,
        intervalo: float = 1.0,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self.intervalo, self.relogio, self.dormir = intervalo, relogio, dormir
        self._ultima: float | None = None

    def esperar(self) -> None:
        if self._ultima is not None:
            falta = self._ultima + self.intervalo - self.relogio()
            if falta > 0:
                self.dormir(falta)
        self._ultima = self.relogio()


class ErroDeFonte(Exception):
    """Uma Fonte não respondeu ou respondeu algo inutilizável. Não derruba a Edição."""


def cliente_http() -> httpx.Client:
    # HTTP/2: o Portal do Bitcoin (Cloudflare) responde 403 a clientes HTTP/1.1.
    return httpx.Client(
        timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True, http2=True
    )


def buscar(
    http: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    *,
    corpo: Any = None,
    cabecalhos: dict[str, str] | None = None,
    tentativas: int = 3,
    dormir: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET (ou POST com `corpo` em JSON) com novas tentativas em 429/5xx/falha de rede (espera
    1 s, 2 s…); 4xx falha na hora."""
    erro = ""
    for tentativa in range(1, tentativas + 1):
        try:
            if corpo is None:
                resposta = http.get(url, params=params, headers=cabecalhos)
            else:
                resposta = http.post(url, params=params, json=corpo, headers=cabecalhos)
        except httpx.TransportError as e:
            erro = f"falha de rede ({type(e).__name__})"
        else:
            if resposta.status_code == 429 or resposta.status_code >= 500:
                erro = f"HTTP {resposta.status_code}"
            elif resposta.status_code >= 400:
                raise ErroDeFonte(f"{url}: HTTP {resposta.status_code}")
            else:
                return resposta
        if tentativa < tentativas:
            dormir(float(tentativa))
    raise ErroDeFonte(f"{url}: {erro} após {tentativas} tentativas")


def buscar_json(
    http: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    *,
    corpo: Any = None,
    cabecalhos: dict[str, str] | None = None,
    tentativas: int = 3,
    dormir: Callable[[float], None] = time.sleep,
) -> Any:
    resposta = buscar(
        http, url, params, corpo=corpo, cabecalhos=cabecalhos, tentativas=tentativas, dormir=dormir
    )
    try:
        return resposta.json()
    except ValueError:
        raise ErroDeFonte(f"{url}: resposta não é JSON") from None
