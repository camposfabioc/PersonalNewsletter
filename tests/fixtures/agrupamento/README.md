# Calibração do agrupamento

`pares.json`: 40 pares de títulos reais (12/11/2026) rotulados `S` (mesma história) ou `D`
(histórias diferentes), os vetores de cada título (embeddinggemma no Pi, prompt de similaridade,
4 casas decimais) e o corpus de 405 títulos do acervo usado para a raridade das palavras.

Para regravar (outro modelo ou prompt): calcular os vetores com o mesmo `PREFIXO` de
`embeddings.py`; o teste confere que o prefixo da fixture é o atual. Análise em
docs/research/2026-11-12-agrupamento.md.
