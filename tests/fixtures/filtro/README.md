# Fixtures dos Filtros

Itens reais rotulados `manter`/`descartar` com as decisões do leitor de 12/11/2026. O teste
(`tests/test_filtro.py`) aplica o Filtro da Fonte (pelo campo `fonte`) e o do Assunto, e lista
cada item que mudou de lado com o termo responsável.

- `ai.json`: 147 itens de 3 semanas (Anthropic, OpenAI, DeepMind, Simon Willison, hnrss, Ars AI).
  Entram modelos e produtos, pesquisa, segurança e incidentes, gadgets; saem negócios,
  sociedade/regulação, casos de clientes e posts técnicos fora de AI.
- `espaco.json`: 67 itens de 3 semanas (NASA Artemis, ESA, NASASpaceflight, Space.com,
  Spaceflight Now). Lua e voo tripulado; fora Marte, asteroides, telescópios, lançamentos
  comerciais/militares e política espacial.
- `games.json`: 180 itens (Gematsu, Eurogamer, VGC, Push Square, Nintendo Life). Entram anúncios
  e trailers, reviews, vendas e marcos, ofertas, hardware; saem negócios e estúdios, regulação,
  AI e polêmicas, atualizações e DLC, prêmios, rumores, guias, opinião e curiosidades. Limite
  conhecido: crítica sem a palavra "review" no título não é reconhecida. Conferido também em 100
  notícias nunca vistas do Rock Paper Shotgun: passaram 14, quase todas anúncios e lançamentos.
- `milhas.json`: abaixo.

Os itens ambíguos têm `motivo` começando com "ambíguo".

## Milhas

`milhas.json`: 162 itens únicos (título, tags, resumo cortado em 200 caracteres) dos feeds abaixo,
baixados em 12/11/2026, cada um com o rótulo `manter`/`descartar` e, quando ajuda, o `motivo`.

- Passageiro de Primeira: geral, transferência de pontos, compra de pontos, passagens aéreas
- Pontos pra Voar: geral, emissões com pontos, Radar PPV
- (Melhores Destinos respondeu 403 e ficou de fora)

Rótulos seguem as decisões do leitor (12/11): fora hotéis (inclusive ALL Accor), voos nacionais,
Radar PPV e ofertas de assinatura/cadastro; dentro compra de pontos com desconto/bônus (Clube
Livelo incluso), bônus de transferência, passagens internacionais com pontos e descontos no
resgate. Passagem paga em reais, acúmulo em compras, guias, cursos e notícias de companhias saem.

Dois itens ficam `manter` sem certeza (sem pista de que o trecho é nacional); estão com `motivo`.

Ao mudar os termos em `config/assuntos.yaml`, `tests/test_filtro.py` lista cada item que mudou
de lado e o termo responsável.
