# Relatos de jogos do São Paulo em português

Data: 2026-11-12. Pergunta: há uma Fonte de relato de jogo em português, já que a ESPN só tem
recap (em inglês) para NBA e futebol inglês?

## O que foi testado

| Fonte | URL | Resultado |
|---|---|---|
| ESPN Brasil (mesma API) | `.../summary?event=…&lang=pt&region=br` | Status traduzido, mas **some** o `article` (recap) até da Premier League; `news` traz notícias gerais. Não serve. |
| ge.globo, feed do time | `https://ge.globo.com/rss/ge/futebol/times/sao-paulo/` | 100 itens (~18 dias). Muito material em volta do jogo ("Atuações do São Paulo: …", coletivas, análise), mas **o relato do jogo não entra no feed**. |
| ge.globo, feeds por campeonato | `/rss/ge/futebol/brasileirao-serie-a/`, `/rss/ge/sp/futebol/` | Também sem o relato. |
| **Gazeta Esportiva, feed do time** | `https://www.gazetaesportiva.com/times/sao-paulo/feed/` | 50 itens (~7 dias). **Relato publicado minutos após o apito** ("São Paulo e Corinthians empatam clássico com chances perdidas, gol anulado e expulsão", 23:30 BRT), com parágrafo de resumo. **Escolhida.** |
| Site oficial (saopaulofc.net) | `/feed` | Só 10 itens (~2 dias). Insuficiente. |
| Lance! | `/sao-paulo/rss`, `/feed` | 410 / 404. |
| UOL Esporte | `rss.uol.com.br/feed/esporte.xml` | Sem itens. |
| ESPN Brasil RSS | `espn.com.br/espn/rss/futebol/news` | 404. |
| Terra | `terra.com.br/esportes/futebol/rss.xml` | 10 itens gerais. |

## Como o relato é escolhido (determinístico)

Matéria publicada entre 80 min e 6 h depois do início do jogo, cujo título cita os dois times
(nome da ESPN, nome curto ou apelido: Inter, Vasco, Bragantino…) e não é acessória (melhores
momentos, fotos, atuações, base "sub-17", escalação, "perde trio", arbitragem…). Vence a mais
cedo. Sem relato, o jogo fica com os gols, como antes.

## Riscos

- O feed da Gazeta guarda ~7 dias; a Edição diária lê poucas horas depois do jogo, sem problema.
- Título fora do padrão (ex.: só o apelido do adversário não mapeado) → sem relato, sem erro.
- O ge.globo tem "Atuações do São Paulo: <resumo>" depois de todo jogo; pode ser uma segunda
  Fonte se a Gazeta falhar com frequência.
