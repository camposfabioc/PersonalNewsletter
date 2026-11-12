# Agrupamento de notícias: calibração (passo 2.5)

12/11/2026. Embeddings `embeddinggemma:300m-qat-q8_0` no Pi; 405 títulos do acervo (coleta real
de 12/11); 40 pares rotulados à mão (22 mesma história, 18 histórias diferentes mas vizinhas),
em `tests/fixtures/agrupamento/pares.json` com os vetores.

## Prompt e texto

| variante | mesma história | diferentes | melhor limiar | acertos |
|---|---|---|---|---|
| `task: clustering`, título | 0,874–0,979 | 0,855–0,941 | 0,924 | 31/40 |
| **`task: sentence similarity`, título** | 0,613–0,932 | 0,539–0,783 | 0,745 | 35/40 |
| clustering, título + 200 caracteres do resumo | 0,878–0,974 | 0,786–0,940 | 0,903 | 32/40 |
| similarity, título + resumo | 0,690–0,923 | 0,572–0,806 | 0,690 | 34/40 |

O prompt de agrupamento achata tudo perto de 1; o de similaridade de frases espalha. O resumo
não ajudou.

## Regra

Só a similaridade não separa bem: "Romancing SaGa 3 release date moved up" × "Romancing SaGa 3
Will Launch Earlier" dá 0,61, abaixo de pares diferentes. O que esses pares têm são **nomes
raros em comum**. Jaccard das palavras ponderado por IDF (corpus = o acervo):

- mesma história se similaridade ≥ **0,80**, ou similaridade ≥ **0,60** e palavras raras em comum
  ≥ **0,20**.
- Resultado: **34/40, nenhum par diferente agrupado.** O par diferente mais parecido ("Switch 2
  US sales soar thanks to Zelda" × "Ocarina remake sells in huge numbers") dá 0,783; por isso 0,80
  e não 0,79 (que daria 36/40 com margem de 0,007).
- Ficam separados (aparecem duas vezes): Gemini Robotics 2.5 (DeepMind × Ars, 0,685), Claude Code
  expondo segredos (HN × Ars, 0,729), Ocarina 5 milhões (0,753), busca de astronautas da NASA
  (0,687), Square Enix (0,794), caminhada espacial (0,791, mas entra no grupo por outro par).

## O que a Edição real mostrou

- **Títulos de molde** ("X coming to PS5, Switch on November 26", Gematsu) juntaram 7 jogos
  diferentes num grupo. Regra: **dois itens do mesmo veículo nunca se juntam diretamente**.
- **Milhas** é todo de molde: "Azul 120% de bônus com Itaú e C6" × "… com Nubank" dá 0,968
  (promoções diferentes). Agrupamento desligado (`agrupar: false`); a repetição exata de link
  continua saindo.
- O mesmo link vindo de duas Fontes (o HN apontando para o post da Anthropic) já cai na dedup
  exata; agora conta como cobertura (importância 2).
- Sábado simulado (14/11) com o acervo real: 6 grupos em Games (Black Friday da Nintendo em 3
  veículos, PS5 100 milhões, Romancing SaGa 3, Station to Station, Skyrim, Intergalactic) e
  Fable 5.2 em AI, todos corretos.
