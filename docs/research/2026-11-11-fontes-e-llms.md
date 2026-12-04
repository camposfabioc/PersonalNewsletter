# Pesquisa de fontes de dados para o PersonalNewsletter (Pi 5 -> Telegram)

Data da pesquisa: 2026-11-11. Legenda: **[testado]** = chamei o endpoint hoje e funcionou; **[doc]** = confirmado em documentação oficial; **[não verificado]** = só fontes de terceiros ou não consegui confirmar.

Os itens marcados [testado] foram chamados a partir de um servidor (não do Pi). O IP residencial do Pi tende a ser tratado melhor que o desta máquina.

---

## 1. Resultados esportivos (Spurs, Chelsea, São Paulo FC)

| Opção | O que entrega | Custo / limites | Auth | Risco | Veredito |
|---|---|---|---|---|---|
| **ESPN JSON não oficial** (`site.api.espn.com`) | Calendário por time em **todas as competições**, placar, status, gols (`keyEvents`) e **texto de recap pronto** (`article.headline`/`description`) | Grátis; sem limite publicado (use 1–2 req por time por dia) | Nenhuma | Não oficial, sem SLA. Pode mudar sem aviso, mas é estável há anos | **Fonte principal** |
| TheSportsDB (key `123`) | Eventos, ligas | Grátis com 30 req/min. `eventslast` no free devolve **1 evento, só jogos em casa** | Key pública | Baixo | Só como fallback |
| football-data.org | PL, CL, **Brasileirão Série A** grátis | Grátis com 10 req/min e placar com atraso. **Libertadores, Sul-Americana, Copa do Brasil, FA Cup e Paulistão não estão no free** | Token grátis | Baixo (oficial) | Fallback para PL e Brasileirão |
| API-Football (api-sports.io) | Cobertura completa, inclusive Brasil | Free com 100 req/dia e 10/min. Há relatos de que o free **limita as temporadas acessíveis** [não verificado] | Key | Baixo | Testar antes de usar. Se a temporada atual não vier, descartar |
| balldontlie | NBA | Free com 5 req/min e dados "Basic". Pago a partir de US$9,99/mês | Key | Baixo | Desnecessário, a ESPN já cobre |
| nba_api / `cdn.nba.com` | Placar ao vivo e calendário oficiais | Grátis | Nenhuma | Daqui retornou **403** (bloqueio Akamai/bot). `stats.nba.com` bloqueia IPs de nuvem | Não usar; frágil |
| Sofascore / FotMob | Muito completos | Grátis | Nenhuma | Daqui retornaram **403/404** (anti-bot). Viola ToS | Evitar |

### Como fica com a ESPN [testado]

- **Spurs:** `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/sa/schedule`
- **Chelsea, todas as competições:** `.../sports/soccer/all/teams/363/schedule` (trouxe Premier League, Carabao Cup e amistosos)
- **São Paulo, todas as competições:** `.../sports/soccer/all/teams/2026/schedule` (trouxe Série A, Paulistão, Sul-Americana e Copa do Brasil)
- **Próximos jogos:** acrescente `?fixture=true`
- **Detalhe e recap:** `.../sports/{basketball/nba|soccer/all}/summary?event={id}`. Campos úteis:
  - `article.headline` + `article.description`: recap pronto em inglês. Veio preenchido para Spurs e Chelsea.
  - `header.competitions[0].competitors`: placar.
  - `keyEvents[]` com `scoringPlay=true`: gols com minuto e autor. É o que dá para usar no futebol brasileiro.
- Também há recap no scoreboard da NBA, em `events[].competitions[0].headlines[]` com `type="Recap"`.
- Lacuna: nos jogos do Brasileirão **não veio `article`**, nem com `lang=pt&region=br`. Para o SPFC, monte a frase por template a partir de `keyEvents`, por exemplo "SPFC 2x1 Bahia (Calleri 34', Lucas 80')". Não precisa de LLM.
- Em 2026-27 o Chelsea **não aparece** nos endpoints de UCL, UEL ou UECL da ESPN, o que sugere que não está em competição europeia. Confirme. Use o endpoint `all` para não depender disso.

**Recomendação:** ESPN como fonte única, com regras determinísticas. O recap em inglês pode ir direto para o digest, ou passar por uma tradução opcional com o LLM local. Como fallback, use football-data.org (PL e Série A) e TheSportsDB.

---

## 2. Lançamentos musicais de artistas/DJs

| Opção | "Novo desde a data X"? | Custo / limites | Auth | Risco | Veredito |
|---|---|---|---|---|---|
| **Deezer API pública** | `GET api.deezer.com/artist/{id}/albums` traz `release_date` e `record_type` (album/single/ep), **ordenado do mais recente** [testado] | Grátis. Limite histórico de cerca de 50 req/5 s [não verificado] | **Nenhuma** | Baixo. Catálogo forte em eletrônica e Brasil | **Fonte principal** |
| **MusicBrainz** | `ws/2/release-group?artist={mbid}&type=album\|single\|ep` com `first-release-date` [testado] | Grátis, **1 req/s**, exige User-Agent identificável | Nenhuma | Baixo (aberto, CC0) | Complemento. Lento para atualizar lançamentos de DJs underground |
| ListenBrainz "fresh releases" | Lançamentos recentes, globais ou do usuário | Grátis | Token só para o feed pessoal | Baixo | Opcional |
| Spotify Web API | `artists/{id}/albums` ainda existe, mas desde **fev/2026** o modo Development exige **dono com Premium**, 5 usuários, busca com no máximo 10 resultados, e removeu `new-releases`, `GET /albums` em lote, top-tracks e outros [doc] | Grátis, mas exige Premium | OAuth client credentials | Médio. A API fica mais restrita a cada ano | Só se você já tem Premium; não dependa dela |
| Last.fm | Não tem data de lançamento confiável (top albums/tracks) | Grátis | Key | Baixo | Não serve para lançamentos |
| Bandcamp | Sem API pública. Há rotas do RSSHub para Bandcamp (tag/weekly) [não verificado para artistas] | Grátis | Nenhuma | Scraping | Só para artistas exclusivos do Bandcamp |
| Beatport API v4 | Fechada a parceiros. O acesso "normal" não é concedido [não verificado oficialmente] | Pago/parceiro | OAuth | Alto | Descartar |

**Recomendação:** Deezer, guardando o maior `release_date` visto por artista em SQLite. MusicBrainz cobre quem não está na Deezer. Tudo determinístico e sem chave.

---

## 3. Anúncios de shows e DJ sets (São Paulo)

| Opção | O que entrega | Custo / limites | Auth | Risco | Veredito |
|---|---|---|---|---|---|
| Bandsintown API | `rest.bandsintown.com/artists/{nome}/events?app_id=...`: eventos futuros por artista com cidade e venue | Grátis | `app_id` **concedido sob pedido** (escrever para o suporte, descrever o uso e aceitar os termos). Os termos proíbem scraping e redistribuição | Médio: depende de aprovação | **Peça o app_id**. É a melhor fonte por artista, se aprovarem |
| Resident Advisor (GraphQL `ra.co/graphql`, não oficial) | Eventos por **área (São Paulo)**, por artista e por clube, com line-up | Grátis | Nenhuma | Não oficial. Vários scrapers do Apify usam o endpoint e foram atualizados em 2026. Pode quebrar e ToS é cinzento | **Melhor fonte para DJs/eletrônica em SP**. Uma consulta por dia na área de SP, filtrada pelos seus DJs |
| Songkick API | Teve boa cobertura | Não concede novas chaves para hobby; há relatos de cobrança de US$500/mês [não verificado oficialmente] | n/a | n/a | Descartar |
| Ticketmaster Discovery API | Eventos e on-sales | 5.000 chamadas/dia, 5 req/s [doc] | Key grátis self-service | Baixo | Cobertura do **Brasil não confirmada** (o FAQ fala em "25+ mercados"). Teste com `countryCode=BR`; provavelmente fraco para SP |
| Sympla API | `api.sympla.com.br/public/v3/events` | Grátis | Token **de organizador**: só lista os seus próprios eventos | n/a | Não serve para descobrir eventos de terceiros |
| Eventim Brasil | Sem API pública | n/a | n/a | Scraping | Descartar, ou fazer scraping leve de busca por artista |
| setlist.fm API | Só setlists **passados**, não anúncios | Grátis para uso não comercial (cerca de 2 req/s, comunidade) | Key | Baixo | Não serve para anúncios |
| Instagram dos artistas/casas (seção 4) | Muitos anúncios no Brasil saem **primeiro no IG** | ver seção 4 | | | Complemento importante |

**Recomendação:**
1. RA GraphQL para a área de São Paulo, filtrando pelos DJs da sua lista.
2. Bandsintown, se aprovarem o app_id, filtrando por `venue.country == "Brazil"`.
3. Feed do Instagram das casas e produtoras (D-Edge, Warung, Time Warp BR etc.) via RSSHub.

---

## 4. Instagram sem a API oficial

| Opção | Estado em nov/2026 | Custo | Auth | Risco de ban / limites | Veredito |
|---|---|---|---|---|---|
| **RSSHub self-hosted** `/instagram/user/{username}` | **Mantido ativamente**: correções em 21/10, 27/10 e 05/11/2026 (consulta GraphQL de visitante, carrosséis e vídeos). Posts de usuário funcionam **sem cookie**; stories, highlights e hashtags exigem `INSTAGRAM_COOKIE` [doc: código-fonte] | Grátis (Docker; recomendam Redis) | Nenhuma para posts | Baixo sem login: o máximo é 429 temporário no IP. Com cookie, a conta corre risco | **Recomendado**. Use 1x/dia, poucas dezenas de perfis, com intervalo entre requisições |
| RSS-Bridge `InstagramBridge` | Mantido (fixes em ago e out/2026). Aceita `session_id`/`ds_user_id` opcionais | Grátis | Opcional | Igual ao RSSHub | Alternativa ao RSSHub |
| instaloader | v4.16 (26/10/2026), ativo. Sem login sofre limite agressivo e 401; com login os limites são "MUITO mais fortes" e há `challenge_required` | Grátis | Opcional | Médio a alto se logado (use conta descartável) | Usar só se RSSHub falhar |
| Apify Instagram scrapers | Funcionam, com proxies deles | ~US$1,50–2,70 por 1.000 resultados, crédito grátis de ~US$5/mês [não verificado no site oficial] | Token Apify | Nenhum para você | **Plano B pago**: 30 perfis × 3 posts/dia ≈ 2,7 mil resultados/mês, cabe no crédito grátis |
| Visualizadores (imginn, picuki…) | Picuki **deixou de ser viewer de IG em 2025**. imginn instável, com captcha | Grátis | n/a | Quebram sem aviso | Descartar |
| Graph API **Business Discovery** | **Funciona** para ler mídia recente (caption, timestamp, permalink, media_url, like/comment count) de **outras contas Business/Creator** [doc] | Grátis | Sua própria conta IG profissional + app Meta (Facebook Login com Página vinculada, ou Instagram Login). Em modo dev, uso próprio dispensa App Review | **Zero risco de ToS**. Limitações: contas pessoais e com restrição de idade não aparecem, sem legenda dos filhos de carrossel, rate limit por uso (BUC) | **Melhor opção "limpa"**. A maioria dos artistas, clubes e casas de show tem conta profissional |

**IP residencial ajuda?** Sim. O Instagram bloqueia ou desafia faixas de datacenter com muito mais rigor, e a maioria dos relatos de `challenge_required`/401 vem de IP de nuvem ou login a partir de IP novo. No Pi, sem login e com baixa frequência, o risco é pequeno. O pior caso é 429 por algumas horas, sem ban de conta. Nunca use sua conta pessoal para scraping.

**Texto das imagens (flyers):**
- Primeiro use a **caption**, que costuma trazer data, local e link de ingressos, e extraia com regex de datas em pt-BR.
- Para o flyer: `tesseract-ocr` + `tesseract-ocr-por` (apt, aarch64). Leva cerca de 1–3 s por imagem no Pi 5; é razoável para texto grande e ruim para fontes estilizadas.
- O gemma4:e2b é multimodal (aceita imagem), mas é lento no Pi. Reserve para posts sem caption útil.

**Recomendação:** Business Discovery para todas as contas profissionais, porque é oficial e estável. RSSHub sem cookie no Pi para o resto, com Apify como contingência. Classifique os posts por regras primeiro, por exemplo palavras-chave como "ingressos", "line-up", "lançamento", "out now" e datas.

---

## 5. LLM barato ou grátis (resumos curtos em pt-BR + feedback -> JSON)

### (a) Local no Pi 5 (Ollama)

| Modelo (tag Ollama) | Por quê | Expectativa no Pi 5 |
|---|---|---|
| `gemma4:e2b` (já instalado) | Multilíngue forte e geração mais nova; você mediu 10–12 tok/s | **Padrão** para resumos e classificação |
| `gemma4:e4b` | Melhor qualidade em pt-BR | ~metade da velocidade [estimativa]. Bom para jobs noturnos |
| `qwen3.5:2b` / `qwen3.5:4b` | Família Qwen nova, boa em JSON. Tem variantes `-mtp` (multi-token prediction, mais rápidas) | 2B deve superar o qwen2.5:3b em velocidade [não medido]. Desligue o modo de raciocínio (`think: false`) |
| `ministral-3:3b`, `granite4:3b`/`1b`, `qwen3:1.7b` | Alternativas pequenas | Testar se o e2b falhar |
| `qwen2.5:3b` (já instalado) | Mais antigo e mais lento (5,7 tok/s) | Aposentar |

Não achei benchmark independente de pt-BR + JSON para esses modelos no Pi. **Monte um eval próprio** com cerca de 20 feedbacks reais e esquema fixo, e compare `gemma4:e2b` × `qwen3.5:2b` × `gemma4:e4b`.

**Decodificação com restrição (é isso que torna o modelo pequeno confiável):**
- **Ollama structured outputs:** `format` aceita um **JSON Schema** completo (desde v0.5), por exemplo `format=MinhaClassePydantic.model_json_schema()`. A saída é sempre JSON válido no esquema. Use `temperature: 0` e repita o esquema no prompt.
- **llama.cpp:** gramáticas **GBNF** (`--grammar-file`) ou `--json-schema`/`response_format` no `llama-server`. Útil se você trocar o Ollama pelo llama.cpp puro, que costuma render um pouco mais por token no ARM.
- **Para classificar feedback, use `enum` no esquema**, por exemplo `{"acao": "add|remove|mais|menos", "categoria": "esporte|musica|show|instagram", "alvo": str}`. Valide com Pydantic e aplique a mudança por código. O LLM só propõe, nunca altera estado direto.

### (b) APIs baratas

| Provedor | Modelo / limite | Custo | Observações |
|---|---|---|---|
| **Anthropic Claude Haiku 5.5** | `claude-haiku-5-5` | **US$0,10 / 1M tokens de entrada, US$0,50 / 1M de saída** (prompts até 100K). Batch API com 50% de desconto | Structured outputs nativo (`output_config.format`). 30 resumos/dia de ~1K tokens custam **< US$0,05/mês** [doc: tabela de modelos da Anthropic, cache de 03/11/2026] |
| Google Gemini (AI Studio free) | Free tier restrito a Flash/Flash-Lite desde abr/2026. Fontes citam cerca de 500 req/dia para Flash-Lite (3.5/3.1) e 20 req/dia para Flash 3.6/3.8 | Grátis | Google não publica mais os limites por modelo (veja no console). **Os dados do free podem ser usados para treino** [não verificado oficialmente] |
| Groq | `openai/gpt-oss-20b`, `gpt-oss-120b`, `qwen/qwen3.8-27b`: 30 RPM, 1K RPD, 200K tokens/dia (tabela da doc, que se diz base do plano Developer) | Free com limites | Muito rápido. Os limites do plano Free exato só aparecem no console [parcialmente verificado] |
| OpenRouter `:free` | 20 RPM. **50 req/dia** sem créditos, **1.000/dia** após comprar ≥ US$10 [doc] | Grátis | Os modelos free mudam com frequência |
| Cerebras | **Acabou o free tier permanente** (meados de 2026). Agora é trial de crédito único com cartão [não verificado oficialmente] | Pago | Descartar |
| Mistral "Experiment" | ~1 req/s, 500K TPM, ~1B tokens/mês. Exige telefone e opt-in de uso dos dados para treino [não verificado oficialmente] | Grátis | Boa opção grátis para pt-BR |

### (c) "JEV da typesafe" -> é o **Jev, da TypeSafe AI** (identificado)

- Modelo **proprietário** da TypeSafe AI (SF), em **early access desde 15/09/2026** (lista de espera, console em `console.typesafe.ai`, docs em `docs.typesafe.ai`). Chamado de "System One model".
- É **discriminativo**: **não gera texto**. Devolve decisões tipadas (classificação, roteamento, scoring, extração) com probabilidades calibradas, em 70–500 ms.
- Preço: **US$0,042 por 1M tokens de entrada; saída grátis**. Sem free tier mencionado. Suporte a português **não informado**.
- Encaixe: **não serve para os resumos**. Serve para **classificar o feedback** e para triagem (por exemplo, "esse post do IG é anúncio de show?"), se você conseguir acesso.
- Não confundir com o **TypeLLM** (open source, Apache 2.0, "inspirado no Jev", roda sobre SGLang). É pesado para o Pi.
- Os outros candidatos que considerei, como **BAML, Instructor, Outlines e DSPy**, são bibliotecas de saída tipada, não modelos. Para o seu caso, **Pydantic + `format` do Ollama** resolve sem dependência extra. Instructor é a opção leve se quiser retries automáticos.

**Ranking final para o projeto:**
1. **Sem LLM:** placares e recaps (ESPN), lançamentos (Deezer), eventos (RA/Bandsintown) e posts (RSSHub/Business Discovery) por regras e templates.
2. **Local:** `gemma4:e2b` com JSON Schema para classificar feedback e resumir captions.
3. **Nuvem barata:** Claude Haiku 5.5 como fallback de qualidade, com custo desprezível.
4. **Opcional:** Jev, se sair da lista de espera, para classificar.

---

## Fontes

- ESPN: testado nos endpoints acima; padrões em https://gist.github.com/akeaswaran/b48b02f1c94f873c6655e7129910fc3b
- football-data.org: https://www.football-data.org/coverage e https://www.football-data.org/pricing
- TheSportsDB: https://www.thesportsdb.com/documentation
- API-Football: https://www.api-football.com/news/post/how-to-get-started-with-api-football-the-complete-beginners-guide e https://www.api-football.com/pricing
- balldontlie: https://www.balldontlie.io/
- Spotify fev/2026: https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide e https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security
- Deezer: https://developers.deezer.com/api (testado)
- MusicBrainz: https://musicbrainz.org/doc/MusicBrainz_API (testado)
- Bandsintown: https://help.artists.bandsintown.com/en/articles/9186477-api-documentation, https://help.artists.bandsintown.com/en/articles/7053475-api-and-app-id e https://corp.bandsintown.com/data-applications-terms
- Songkick: https://www.change.org/p/grant-the-songkick-export2excel-app-access-to-the-songkick-database-again e https://data.jambase.com/compare/songkick
- Ticketmaster: https://developer.ticketmaster.com/products-and-docs/apis/getting-started/ e https://developer.ticketmaster.com/support/faq/
- Resident Advisor (não oficial): https://apify.com/automation-lab/resident-advisor-events-scraper
- Sympla: https://tabnews.com.br/FernandoBueno/integracao-de-eventos-do-sympla
- setlist.fm: https://www.setlist.fm/help/api-terms
- Beatport: https://groups.google.com/g/beatport-api/c/sU8TCHEOpuY e https://pypi.org/project/beets-beatport4/0.2.1/
- RSSHub Instagram (código e commits): https://github.com/DIYgod/RSSHub/tree/master/lib/routes/instagram
- RSS-Bridge: https://github.com/RSS-Bridge/rss-bridge/blob/master/bridges/InstagramBridge.php
- instaloader: https://github.com/instaloader/instaloader/releases e https://instaloader.github.io/troubleshooting.html
- Business Discovery: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery
- Apify IG: https://apify.com/apify/instagram-post-scraper e https://www.socialcrawl.dev/blog/best-instagram-data-apis-2026
- Picuki/imginn: https://www.techrounder.com/guides/pickuki-explained-what-it-was-and-why-it-mattered
- Ollama library: https://ollama.com/library/gemma4 e https://ollama.com/library/qwen3.5
- Ollama structured outputs: https://ollama.com/blog/structured-outputs
- llama.cpp GBNF: https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md
- Claude: https://platform.claude.com/docs/en/about-claude/pricing
- Gemini: https://aistudio.google.com/docs/rate-limits e https://agentdeals.dev/gemini-api-pricing-changes
- Groq: https://console.groq.com/docs/rate-limits
- OpenRouter: https://openrouter.ai/docs/api/reference/limits
- Cerebras: https://www.usagepricing.com/blueprint/activity/cerebras-2026-07-21-free-tier-credit-trial
- Mistral: https://www.activepieces.com/blog/mistral-api-free-tier-limits-models-credits-2026.md
- Jev / TypeSafe: https://typesafe.ai/, https://typesafe.ai/blog/introducing-system-one-models-and-jev, https://fortune.com/2026/10/08/jev-an-ai-for-making-quick-decisions-has-been-a-viral-hit-in-silicon-valley-but-openai-is-hot-on-its-heels/ e https://www.everydev.ai/tools/typellm
