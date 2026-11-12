# Fixture do Filtro de Milhas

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
