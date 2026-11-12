# Determinístico primeiro; LLM só onde é inevitável

A montagem da Edição é determinística: coleta por APIs/RSS, Filtros de termos, frases por template, e um modelo de embedding local (não gerativo) para agrupar a mesma notícia de várias Fontes, medir importância e aprender com os botões de Feedback. Um LLM gerativo só entra em dois pontos: traduzir títulos em holandês para inglês e interpretar Feedback em texto livre, cuja interpretação o leitor sempre confirma antes de virar Preferência. A escada é: modelo local no Pi (gemma4:e2b com saída presa a JSON Schema) → Claude Haiku se o modelo local falhar no conjunto de testes. O objetivo é custo ~zero, previsibilidade e funcionar offline no Pi.

## Considered Options

- LLM resumindo/classificando todo o conteúdo: mais flexível, mas lento no Pi (~5–12 tokens/s) e imprevisível.
- API na nuvem para tudo: barato, mas desnecessário para o que regras e embeddings resolvem.
- Jev (TypeSafe AI): candidato para classificar Feedback, em lista de espera; experimento opcional.
