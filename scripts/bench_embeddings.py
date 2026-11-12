"""Benchmark de embeddings no Ollama (passo 2.4). Só biblioteca padrão, para rodar no Pi sem venv:

    python3 bench_embeddings.py titulos.json [modelo] [url]

`titulos.json` é uma lista de strings (ex.: os títulos de tests/fixtures/filtro/*.json).
Mede: carga a frio, vazão por tamanho de lote e memória do Ollama com o modelo carregado.
No fim descarrega o modelo (keep_alive 0) e imprime uma tabela em Markdown.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

PREFIXO = "task: sentence similarity | query: "


def embed(url: str, modelo: str, textos: list[str], keep_alive) -> dict:
    corpo = json.dumps({"model": modelo, "input": textos, "keep_alive": keep_alive}).encode()
    req = urllib.request.Request(
        f"{url}/api/embed", data=corpo, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def rss_ollama_mb() -> float:
    """Soma do RSS de todos os processos do Ollama (servidor + runner do modelo)."""
    total = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                if b"ollama" not in f.read():
                    continue
            with open(f"/proc/{pid}/status") as f:
                for linha in f:
                    if linha.startswith("VmRSS:"):
                        total += int(linha.split()[1])
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return total / 1024


def main() -> None:
    with open(sys.argv[1]) as f:
        titulos = [PREFIXO + t for t in json.load(f)]
    modelo = sys.argv[2] if len(sys.argv) > 2 else "embeddinggemma:300m-qat-q8_0"
    url = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:11434"

    embed(url, modelo, ["aquecer o disco"], 0)  # garante que começa descarregado
    time.sleep(2)
    rss_antes = rss_ollama_mb()

    t = time.perf_counter()
    r = embed(url, modelo, titulos[:1], "5m")
    frio = time.perf_counter() - t
    carga = r.get("load_duration", 0) / 1e9
    rss_carregado = rss_ollama_mb()
    ps = subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout.strip()

    linhas = []
    for lote in (1, 8, 32, 64):
        amostra = titulos[: max(64, lote * 4)]
        t = time.perf_counter()
        for i in range(0, len(amostra), lote):
            embed(url, modelo, amostra[i : i + lote], "5m")
        dt = time.perf_counter() - t
        linhas.append((lote, len(amostra), dt, len(amostra) / dt))

    t = time.perf_counter()
    for i in range(0, len(titulos), 32):
        embed(url, modelo, titulos[i : i + 32], "5m")
    todos = time.perf_counter() - t
    rss_pico = rss_ollama_mb()

    embed(url, modelo, ["descarregar"], 0)
    time.sleep(2)
    rss_depois = rss_ollama_mb()

    print(f"modelo: {modelo}\n")
    print(f"- carga a frio + 1 título: {frio:.2f} s (carga do modelo: {carga:.2f} s)")
    print(
        f"- RSS do Ollama: {rss_antes:.0f} MB parado → {rss_carregado:.0f} MB carregado "
        f"(pico {rss_pico:.0f} MB) → {rss_depois:.0f} MB depois de descarregar"
    )
    print(f"- {len(titulos)} títulos em lotes de 32: {todos:.1f} s ({len(titulos) / todos:.1f}/s)")
    print(f"\n`ollama ps` carregado:\n```\n{ps}\n```\n")
    print("| lote | títulos | segundos | títulos/s |\n|---|---|---|---|")
    for lote, n, dt, vazao in linhas:
        print(f"| {lote} | {n} | {dt:.2f} | {vazao:.1f} |")


if __name__ == "__main__":
    main()
