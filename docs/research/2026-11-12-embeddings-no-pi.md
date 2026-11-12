# Embeddings no Pi (passo 2.4)

Medido em 12/11/2026, 18:43, no Raspberry Pi 5 (8 GB, Debian 13, load 0,3, 58 °C), Ollama com
`OLLAMA_KEEP_ALIVE=120s`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`. Script:
`scripts/bench_embeddings.py`; entrada: os 556 títulos das fixtures de `tests/fixtures/filtro/`,
com o prefixo de tarefa `task: clustering | query: `.

## Modelo

`embeddinggemma:300m-qat-q8_0`: 338 MB em disco, vetores de 768 dimensões já normalizados
(norma 1), roda 100% em CPU.

## Resultados

- Carga a frio + 1 título: **2,4 s** (carga do modelo: 2,36 s).
- Memória do Ollama (RSS de servidor + runner): **62 MB parado → 663 MB carregado** (pico 706 MB)
  → 63 MB depois de descarregar. O `ollama ps` informa 610 MB.
- 556 títulos em lotes de 32: **29 s (19/s)**.

| lote | títulos | segundos | títulos/s |
|---|---|---|---|
| 1 | 64 | 20,37 | 3,1 |
| 8 | 64 | 4,37 | 14,6 |
| 32 | 128 | 5,49 | 23,3 |
| 64 | 256 | 10,91 | 23,5 |

Lote de 32 já está no platô; é o padrão do cliente (`embeddings.LOTE`).

## Sanidade

Mesma história em Fontes diferentes ("NASA unveils $10 billion in moon base contracts" × "NASA's
Moon Base plan gains a PROMISE"): similaridade **0,95**. Assuntos diferentes (base lunar × "Smiles
oferece bônus na compra de milhas"): **0,55**. O piso é alto (comum nesse tipo de modelo); o
limiar de agrupamento é calibrado no passo 2.5.

## Consequências

- Volume esperado: a primeira coleta trouxe 417 candidatas de 30 feeds (com o histórico dos
  feeds); por dia, na ordem de 100–200 títulos novos. Com cache por texto, a Edição calcula só os
  novos: ~2,4 s de carga + ~5–10 s de cálculo, com ~600 MB de RAM nesse intervalo (de 5,3 GB
  disponíveis), e o modelo sai da memória na hora (`keep_alive: 0`).
- O Ollama mantém um modelo por vez: se coincidir com o EmailTriage (`qwen2.5:3b`), um espera o
  outro e o Ollama troca de modelo (alguns segundos). Sem disputa de RAM.
- Cache: 768 × 4 bytes = 3 KB por título; com retenção de 30 dias sem uso, na ordem de 10–20 MB.
