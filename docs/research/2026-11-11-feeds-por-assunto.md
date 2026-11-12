# Feeds por assunto: pesquisa e teste (2026-11-11)

Contexto: newsletter diária no Telegram, rodando num Raspberry Pi 5 (8 GB, Ollama, Python). O leitor é brasileiro e mora em Eindhoven. A coleta deve ser determinística (RSS/Atom/JSON, grátis, sem login), e o LLM só entra quando for indispensável.

**Como testei:** baixei cada URL em 2026-11-11 (~17:00 UTC) com `urllib` + `feedparser 6.0.14` e um User-Agent de navegador. Para cada uma, anotei o status HTTP, o número de itens, as datas do item mais novo e do mais antigo, os campos presentes e o idioma.

- **[testado]**: a URL respondeu hoje com itens recentes.
- **[não verificado]**: não consegui testar (exige chave, estava bloqueada ou fora do ar).
- **itens/dia**: estimativa, calculada como número de itens dividido pelo intervalo de datas da janela atual do feed. Serve só como ordem de grandeza.
- **S/R** (sinal/ruído): 1 = muito ruído, 5 = quase tudo útil para o tema.

> Observação geral: alguns sites (pontospravoar.com, AEROIN, dichtbij.nl) devolvem 403 ou redirecionam em loop quando o User-Agent é "Mozilla/5.0" simples. Use um UA completo de navegador, por exemplo `Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36`.

---

## 1. Espaço (foco: Lua / Artemis)

| Feed | URL | Idioma | Itens/dia | S/R | Campos | Status | Notas |
|---|---|---|---|---|---|---|---|
| NASA Artemis | `https://www.nasa.gov/missions/artemis/feed/` | en | ~0,4 | 5 | title, summary, content, date, author, tags | [testado] | Melhor fonte oficial para a Lua. Exemplos: "NASA Shares Plans to Accelerate Artemis, Return to Moon", "Artemis III SLS Core Stage Joins Boosters at Kennedy". |
| NASA geral | `https://www.nasa.gov/feed/` | en | ~8,6 | 2 | title, summary, content, date, tags | [testado] | `/news-release/feed/` devolve o **mesmo conteúdo** (inclui APOD, Terra etc.). Usar só com filtro de palavras (moon, lunar, Artemis, SLS, Orion, HLS, Gateway, CLPS). |
| NASA Humans in Space | `https://www.nasa.gov/humans-in-space/feed/` | en | ~0,5 | 3 | idem | [testado] | ISS, astronautas, alguns itens de Artemis. Opcional. |
| ESA Top News | `https://www.esa.int/rssfeed/TopNews` | en | ~0,3 | 4 | title, summary (curto), date | [testado] | Baixo volume, alto sinal. Sem autor nem tags. |
| ESA Human Spaceflight | `https://www.esa.int/rssfeed/Our_Activities/Human_and_Robotic_Exploration` → **404**; o que funciona é `https://www.esa.int/rssfeed/Our_Activities/Human_Spaceflight` | en | ~0,4 | 4 | idem | [testado] | Ex.: "One geology step closer to the Moon". `Space_Science` e `Operations` deram 404. |
| NASASpaceflight | `https://www.nasaspaceflight.com/feed/` | en | ~1,3 | 5 | title, summary, content, date, author, tags | [testado] | Independente e técnico. Ex.: "Isaacman lays out SLS path to the 2030s", "NASA's Moon Base plan gains a PROMISE". Feed de categoria Artemis = 404. |
| Space.com tag Moon | `https://www.space.com/feeds/tag/moon` (também `/feeds/tag/artemis`) | en | ~1,1 | 4 | completo + imagem (media_content) | [testado] | O feed geral `/feeds/all` (~10/dia, S/R 2) traz reviews de telescópios e "photo of the day". Os feeds por tag são bem melhores. |
| Spaceflight Now | `https://spaceflightnow.com/feed/` | en | ~1,2 | 4 | completo | [testado] | Foco em lançamentos. A categoria `/category/moon/feed/` existe, mas veio vazia. |
| SpaceNews | `https://spacenews.com/feed/` | en | ~1 | 2 | title, summary, date, author, tags | [testado] | Hoje o feed está cheio de press releases ("Moog Marks 25 Years…"). Baixa prioridade. |
| Ars Technica Space | `https://arstechnica.com/space/feed/` | en | ~1,1 | 4 | completo | [testado] | Boa análise (política, militar, lançadores). |
| Universe Today | `https://www.universetoday.com/feed/` | en | ~3,4 | 3 | summary longo | [testado] | Mais astrofísica do que Lua. `/category/moon/feed` devolve o feed geral, ou seja, a categoria não funciona. |

**Recomendação:** NASA Artemis + ESA TopNews + ESA Human Spaceflight + NASASpaceflight + Space.com tag Moon. Juntos dão cerca de 3–4 itens/dia, já focados. A NASA geral só deve entrar com filtro por palavra-chave.

---

## 2. Milhas (brasileiro morando no exterior)

### Feeds

| Feed | URL | Idioma | Itens/dia | S/R* | Status | Notas |
|---|---|---|---|---|---|---|
| Passageiro de Primeira (geral) | `https://passageirodeprimeira.com/feed/` | pt-BR | ~25 | 2 | [testado] | **Melhor opção para filtrar:** cada item traz `tags` com a subcategoria (ver abaixo). |
| PdP – Transferência de pontos | `https://passageirodeprimeira.com/categorias/promocoes/transferencia-de-pontos/feed/` | pt-BR | ~1,5 | 4 | [testado] | Quase tudo é bônus de transferência. Exceção: itens de ALL Accor (hotel). |
| PdP – Compra de pontos | `https://passageirodeprimeira.com/categorias/promocoes/compra-de-pontos/feed/` | pt-BR | ~0,5 | 5 | [testado] | "Azul Fidelidade oferece até 320% de bônus na compra de pontos". |
| PdP – Passagens Aéreas | `https://passageirodeprimeira.com/categorias/promocoes/passagens-aereas/feed/` | pt-BR | ~2,7 | 4 | [testado] | Mistura passagens com milhas e em dinheiro (R$). Filtrar por "milhas/pontos/Avios". |
| Pontos pra Voar (geral) | `https://pontospravoar.com/feed/` | pt-BR | ~22 | 2 | [testado] | Exige UA completo (com UA simples, dá 403). As tags são inconsistentes (bônus de transferência às vezes vem marcado só como "Publicidade"). |
| PPV – Emissões com Pontos | `https://pontospravoar.com/category/emissoes-com-pontos/feed/` | pt-BR | ~2 | 5 | [testado] | Só passagens com milhas ("Alerta PPV! Passagens para a Europa a partir de 57.850 pontos Azul Fidelidade + taxas"). |
| PPV – Radar PPV | `https://pontospravoar.com/category/radar-ppv/feed/` | pt-BR | ~0,6 | 4 | [testado] | Resumo diário de promoções de acúmulo e transferência. Bom como "um item por dia". |
| Melhores Destinos – Milhas e Cartões | `https://www.melhoresdestinos.com.br/milhas/feed` | pt-BR | baixo (~0,5) | 3 | [testado] | Muito "peça o cartão X e ganhe pontos" (inútil para quem mora fora). Tem bônus de transferência e passagens "por X milhas o trecho". |
| Melhores Destinos (geral) | `https://www.melhoresdestinos.com.br/feed` | pt-BR | ~15 | 1 | [testado] | Quase só passagens em R$ saindo do Brasil e hotéis. Sem tags na maioria dos itens. Não recomendo. |
| Mestre das Milhas | `https://www.mestredasmilhas.com/feed/` | pt-BR | ~2 | 1 | [testado] | Só artigos genéricos ("Como avaliar um cartão…"), nenhuma promoção. Descartar. |
| AEROIN | `https://aeroin.net/feed/` | pt-BR | – | – | [não verificado] | Proteção Sucuri: 307/404 e loop www↔sem-www. É notícia de aviação, não de milhas. Descartar. |
| Esfera / Livelo | – | – | – | – | [testado: não há feed] | `esfera.com.vc/feed` devolve HTML; `livelo.com.br/feed` = 404. As promoções delas chegam pelos blogs acima. |

\* S/R medido em relação ao interesse do leitor (bônus de transferência, compra barata de pontos, passagens com milhas).

### Taxonomia do Passageiro de Primeira (campo `tags` do RSS, 2º termo)

Para incluir: `Transferência de pontos`, `Compra de pontos`, `Passagens Aéreas` (exigindo "milhas/pontos/Avios" no título).
Para excluir: `Compre e pontue` (pontos por real gasto em loja), `Varejo`, `Hotéis`, `Universidade das Milhas` (curso), `Dicas e Tutoriais`, `Notícias`, `Outros`.
Ambíguas: `Clube de pontos` (assinatura que às vezes dá milheiro barato) e `Publicidade` (mistura cupom de hotel com bônus de transferência).

### Exemplos reais de títulos (feeds de hoje)

**Queremos:**
- "LATAM Pass oferece 25% de bônus nas transferências de pontos Itaú e Credicard" (PdP)
- "Azul Friday! Transfira pontos do Inter Loop para o Azul Fidelidade com até 120% de bônus" (PPV)
- "Azul Friday! Ganhe até 130% de bônus na transferência de pontos Livelo para o Azul Fidelidade" (MD)
- "Azul Fidelidade oferece até 320% de bônus na compra de pontos" (PdP)
- "Smiles oferece até 70% de bônus na transferência de pontos + cupom para compra de milhas" (PPV)
- "Trecho para Frankfurt a partir de 64 mil milhas LATAM Pass + taxas" (PdP)
- "Alerta PPV! Passagens para a Europa a partir de 57.850 pontos Azul Fidelidade + taxas" (PPV)
- "Executiva da LATAM para Bogotá por R$ 2.556 ou 38 mil Avios Privilege Club + taxas" (PdP)

**Não queremos:**
- "Azul Fidelidade oferece até 15 pontos por real gasto no Magalu – incluindo Smartphones" (comprar produto)
- "11×1 na Livelo! Até 14 pontos por real gasto em diversos parceiros"
- "Acumule pontos Esfera comprando produtos de tecnologia na Blackíssima"
- "11/11! Mercado Livre oferece cupom de até R$150 de desconto em compras"
- "Garanta 10% OFF na sua próxima reserva com o nosso cupom exclusivo da Hoteis.com"
- "Muito bom! Peça o cartão Azul Itaú e ganhe até 80.000 pontos bônus" (cartão brasileiro)
- "Black Friday! Ganhe até 30% de bônus ao transferir pontos Azul para ALL Accor" (hotel)
- "Mundo Avios com 60% OFF na Black da UDM" (curso)

### Dá para filtrar sem LLM? Sim, com boa precisão

Testei a regra abaixo nos 71 títulos de hoje (PdP + PPV + MD Milhas). Ela manteve 22. Não houve nenhum falso positivo claro de "comprar produto". O único caso discutível é "Clube Livelo Premium – Milheiro a partir de R$ 24,17", que é compra de pontos via assinatura.

```python
INCLUIR = r"(b[ôo]nus\b.*transfer|transf(er|ir)\w*\b.*b[ôo]nus|passagens com (pontos|milhas)|desconto .*resgate|" \
          r"compra de (pontos|milhas|avios)|na compra de|milheiro|" \
          r"\d[\d.,]*\s*(mil\s+)?(milhas|pontos|avios)\b.*(\+\s*taxas|o trecho|ida e volta)|" \
          r"a partir de [\d.,]+\s*(mil\s+)?(milhas|pontos|avios)|resgate|emiss)"
EXCLUIR = r"(por real|compre e pontue|mercado livre|magalu|netshoes|smartphone|hot[ée]is|hospedage|seguro viagem|" \
          r"pe[çc]a o cart[ãa]o|abra a conta|cashback|ALL Accor|Universidade das Milhas|Mundo Avios|Miss[ãa]o|pointsback)"
```

Recomendações:
1. Use os feeds de categoria do PdP e do PPV como base, porque já vêm com menos ruído. Aplique a regex também ao feed geral do PPV, já que as tags dele não são confiáveis.
2. A mesma promoção aparece em 2–3 blogs: faça deduplicação por embedding (ver seção 8).
3. Opcional: dê prioridade a passagens com destino ou origem na Europa (Europa, Amsterdã, Lisboa, Paris, Frankfurt, Madri…), porque muitos alertas são de voos domésticos no Brasil.

---

## 3. Eindhoven (notícias locais)

| Fonte | URL | Idioma | Itens/dia | S/R | Status | Notas |
|---|---|---|---|---|---|---|
| Eindhovens Dagblad (ED) – Eindhoven | `https://www.ed.nl/eindhoven/rss.xml` | nl | alto (30 itens em ~10 h ≈ 50+/dia) | 3 | [testado] | Cobre a região toda (Best, Helmond, Cranendonck, Waalre…). Sem tags. Tem imagem. Para pegar só a cidade, filtre "Eindhoven" no título ou resumo. Algumas matérias são pagas (ED Plus). `ed.nl/rss.xml` = 404. |
| Gemeente Eindhoven – Nieuws | `https://www.eindhoven.nl/nieuws/rss` | nl | ~0,1 | 5 | [testado] | Oficial: obras, GLOW, netcongestie. Resumo longo (~2,8k caracteres). |
| Gemeente Eindhoven (rss.xml) | `https://www.eindhoven.nl/rss.xml` | nl | – | – | [testado: parado] | Último item de 2026-03-20. Não usar. |
| Studio040 | sem RSS | nl / en | – | – | [testado: não existe] | `/rss`, `/feed`, `/rss.xml` e sitemaps devolvem HTML de erro (site Nuxt que carrega o conteúdo via CMS headless Prepr no navegador). **eindhovennews.com agora redireciona para `studio040.nl/internationals`** (seção em inglês). O robots.txt bloqueia bots de IA (GPTBot, Claude-Web etc.). Só dá para pegar com navegador headless (RSSHub/RSS-Bridge com rota própria) ou chamando a API do CMS, o que é frágil. |
| DutchNews – busca "eindhoven" | `https://www.dutchnews.nl/?s=eindhoven&feed=rss2` | en | ~0,5 | 4 | [testado] | Truque do WordPress: um feed de busca. `/tag/eindhoven/feed/` devolve HTML. |
| DutchNews (geral) | `https://www.dutchnews.nl/feed/` | en | ~10 | 3 | [testado] | Notícias nacionais em inglês. Bom como "Holanda em 3 linhas". |
| NL Times | `https://nltimes.nl/rss` (301 → `/rssfeed2`) | en | ~15 | 3 | [testado] | **pubDate fora do padrão** ("11 November 2026 - 17:50"): o feedparser não interpreta a data, então é preciso um parser próprio. O parâmetro `?search=` é ignorado. |
| Omroep Brabant | `https://www.omroepbrabant.nl/rss` | nl | ~3 | 2 | [testado] | Província inteira. Resumo muito longo (~4,7k). `/rss/eindhoven` devolve o mesmo feed geral. |
| dichtbij.nl | `https://www.dichtbij.nl/eindhoven/rss` | nl | – | – | [não verificado] | 403. |

**Recomendação:** ED Eindhoven (filtrado por "Eindhoven") + Gemeente + DutchNews (busca) para ter algo em inglês. Como a maior parte do conteúdo está em holandês, há duas saídas: traduzir/resumir com LLM só os 3–5 itens escolhidos, ou mostrar o título em NL com uma tradução curta.

---

## 4. Notícias de IA

| Feed | URL | Idioma | Itens/dia | S/R | Status | Notas |
|---|---|---|---|---|---|---|
| Anthropic News (comunitário) | `https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml` | en | ~0,1–0,3 | 5 | [testado] | **A Anthropic não tem RSS oficial** (`/rss.xml` e `/news/rss.xml` = 404). Este feed é gerado por scraping num repositório do GitHub e estava atualizado (item de 10/11). Há também o `feed_anthropic_engineering.xml`. Alternativas: rota RSSHub `/anthropic/news`, ou ler o `https://www.anthropic.com/sitemap.xml` (tem lastmod). |
| OpenAI News | `https://openai.com/news/rss.xml` | en | ~1 | 4 | [testado] | Pesado: 840 KB e 1.380 itens (histórico desde 2015). Filtre por data. Resumo curto. |
| Google DeepMind | `https://deepmind.google/blog/rss.xml` | en | ~0,3–1 | 5 | [testado] | 100 itens, resumo curto, imagem. |
| Simon Willison (tudo) | `https://simonwillison.net/atom/everything/` | en | ~2,4 | 5 | [testado] | Excelente curadoria. Para menos volume, use `/atom/entries/` (~0,3/dia, só posts longos). |
| Hacker News (hnrss) com filtro | `https://hnrss.org/newest?q=LLM+OR+Claude+OR+OpenAI+OR+Anthropic&points=150` | en | ~2 | 4 | [testado] | Com `points=100` e o termo "AI", sobe para ~5,5/dia e cai o S/R. Deu 502 uma vez (instável): implemente retry. O `/frontpage?q=` também funciona, mas traz vagas de emprego ("is hiring"). |
| The Verge AI | `https://www.theverge.com/rss/ai-artificial-intelligence/index.xml` | en | ~9 | 3 | [testado] | Mais produto e consumidor. |
| Ars Technica AI | `https://arstechnica.com/ai/feed/` | en | ~1,7 | 4 | [testado] | Boa análise crítica. |
| Latent Space / AINews | `https://www.latent.space/feed` | en | ~1,6 | 4 | [testado] | Os itens "[AINews]" são resumos diários prontos. |
| Import AI | `https://importai.substack.com/feed` | en | ~0,1 (semanal) | 5 | [testado] | |
| Hugging Face Blog | `https://huggingface.co/blog/feed.xml` | en | ~0,4 | 3 | [testado] | **Sem summary** e com 904 itens. Só tem título e data. |
| Google AI (blog.google) | `https://blog.google/technology/ai/rss/` | en | ~0,4 | 2 | [testado] | Marketing de produto. Opcional. |

**Recomendação:** Simon Willison + hnrss (points≥150) + Anthropic (comunitário) + OpenAI + DeepMind + Ars AI. São cerca de 6–8 itens/dia, e a deduplicação por embedding agrupa o mesmo anúncio vindo de várias fontes.

---

## 5. Games: lançamentos

### APIs estruturadas ("jogo X sai na data Y")

| Fonte | Endpoint | Custo / autenticação | Status | Notas |
|---|---|---|---|---|
| **IGDB** (Twitch) | `POST https://api.igdb.com/v4/release_dates` (body Apicalypse, ex.: `fields game.name,date,platform.name,region; where date > <unix> & date < <unix>; sort date asc; limit 500;`) | **Grátis.** Requer conta Twitch com **2FA ativado**, uma app registrada no Twitch Developer Console (client type "Confidential", redirect `localhost`) e um token obtido com `POST https://id.twitch.tv/oauth2/token?client_id=…&client_secret=…&grant_type=client_credentials`. O token vale cerca de 60 dias. Envie os headers `Client-ID` e `Authorization: Bearer`. Limite de 4 req/s e 8 requisições simultâneas. Pode fazer cache local. | [testado parcial] | Sem chave, a API responde "Authorization Failure" (endpoint vivo). É a **melhor fonte estruturada**: data, plataforma, região, `hypes` e `follows` para ranquear. Fonte: https://api-docs.igdb.com/ |
| RAWG | `https://api.rawg.io/api/games?dates=2026-11-11,2026-12-31&key=…` | Chave grátis (historicamente cerca de 20k req/mês, com atribuição obrigatória) | [não verificado] | **Hoje toda a rawg.io devolvia HTTP 522 (Cloudflare: origem fora do ar).** Não dependa dela. |
| Steam | `https://store.steampowered.com/api/featuredcategories?cc=NL` (chave `coming_soon`) + `https://store.steampowered.com/api/appdetails?appids=<id>&filters=release_date` | Sem chave | [testado] | Funciona, mas a lista "coming_soon" é aleatória (jogos indie pequenos), e muitos têm `"date":"Coming soon"` sem data. Também existe `search/results/?filter=popularcomingsoon&json=1`, que traz só nome e logo. Útil só para jogos de uma wishlist (via appid). |

### Feeds de notícias

| Feed | URL | Idioma | Itens/dia | S/R (lançamentos) | Status | Notas |
|---|---|---|---|---|---|---|
| **Gematsu – Release Dates** | `https://www.gematsu.com/tag/release-dates/feed` | en | ~3,7 | 5 | [testado] | Títulos quase padronizados: "Don't Fret launches December 8", "Crystals of Irm delayed to January 21, 2027". Com a regex `(.+?) (launches\|delayed to\|coming to .* on) (.+)`, dá para extrair jogo + data sem LLM. As tags trazem a plataforma (PC, PS5, Switch 2…). |
| Gematsu (geral) | `https://www.gematsu.com/feed` | en | ~18 | 3 | [testado] | 8 de 20 títulos hoje eram de data de lançamento. |
| Eurogamer | `https://www.eurogamer.net/feed` | en | ~10 | 2 | [testado] | Resumo bom (~550 caracteres). |
| Rock Paper Shotgun | `https://www.rockpapershotgun.com/feed` | en | ~8 | 2 | [testado] | Foco em PC. |
| VGC | `https://www.videogameschronicle.com/feed/` | en | alto | 2 | [testado] | |
| PC Gamer | `https://www.pcgamer.com/rss/` | en | ~25 | 1 | [testado] | 2,2 MB por fetch, muito hardware e review. |
| IGN | `https://feeds.feedburner.com/ign/all` | en | ~33 | 1 | [testado] | Mistura filmes, séries e quadrinhos. Não recomendo. |

**Recomendação:** IGDB (calendário dos próximos 7–30 dias, filtrado por `hypes` ou plataformas do leitor) + Gematsu Release Dates (anúncios e adiamentos). Ambos funcionam sem LLM.

---

## 6. Shows na Holanda (DJs e bandas específicos)

| Fonte | Como | Custo / autenticação | Status | Notas |
|---|---|---|---|---|
| **Resident Advisor** (GraphQL não oficial) | `POST https://ra.co/graphql` com headers `Content-Type: application/json`, `Referer: https://ra.co/events/nl/all` e UA de navegador | Sem chave | **[testado]** | Funciona hoje. Áreas: `areas(searchTerm:"Eindhoven")` → id **177** (Eindhoven); **176** = Holanda toda; 29 = Amsterdam, 174 = Rotterdam, 175 = Utrecht, 178 = Haia. **Por área:** `eventListings(filters:{areas:{eq:176}, listingDate:{gte:"2026-11-11",lte:"2026-12-31"}}, pageSize:…)` devolveu 682 eventos na NL e 12 em Eindhoven (ex.: "Winson All Day – Klokgebouw", "WE ARE BACK – Effenaar"). **Por artista:** `artist(slug:"jorisvoorn"){ events(limit:10, type:LATEST){ title date venue{ name area{ name country{ urlCode } } } } }` deu, por exemplo, "Joris Voorn, Nicky Elisabeth – TivoliVredenburg, Utrecht, 2026-12-04". Depois é só filtrar `country.urlCode == "NL"`. O slug é o da URL `ra.co/dj/<slug>`. API não oficial: pode mudar ou bloquear. Use pouco tráfego (1 consulta por artista por dia) e faça cache. Ótimo para eletrônica, fraco para rock e pop. |
| Bandsintown | `GET https://rest.bandsintown.com/artists/{nome}/events?app_id=…` | O `app_id` é **pessoal e concedido por aprovação**. Não há cadastro self-service: é preciso aceitar os termos e ter consentimento por escrito da Bandsintown. Para quem não é artista, há um formulário em que a empresa decide se a pessoa se qualifica. | [testado: sem acesso] | Com um app_id inventado, a API devolve 403 ("explicit deny"). Não tentei usar app_ids públicos de terceiros. Fontes: https://help.artists.bandsintown.com/en/articles/9186477-api-documentation e o formulário "Artist Request – Bandsintown Events API". |
| Ticketmaster Discovery API | `GET https://app.ticketmaster.com/discovery/v2/events.json?countryCode=NL&keyword=<artista>&apikey=…` | Chave grátis com cadastro em developer.ticketmaster.com. Limite padrão de 5.000 chamadas/dia e 5 req/s. | [não verificado] | Sem chave, devolve 401 (endpoint vivo). A cobertura é "global", e a Ticketmaster vende na NL (ticketmaster.nl: Ziggo Dome, AFAS Live etc.). Não confirmei a cobertura real da NL sem chave. Bom para shows grandes e pouco útil para clubes. Fonte: https://developer.ticketmaster.com/products-and-docs/apis/getting-started/ |
| Songkick API | `api.songkick.com/api/3.0/...?apikey=` | Novas chaves praticamente indisponíveis para hobby (relatos de cobrança de US$ 500+/mês). | [não verificado] | Sem chave, devolve 401. Descartar. |
| **Podiuminfo – notícias de shows** | `https://www.festivalinfo.nl/rss/PodiuminfoNewsRSS.xml` | Sem chave | **[testado]** | nl, ~5/dia. Ótimo para anúncios: "The Dead South kondigt concerten aan in 013, De Oosterpoort…", "Fall Out Boy komt … naar Amsterdam". Basta filtrar pelo nome do artista no título, sem LLM. |
| Podiuminfo – agenda | `https://www.festivalinfo.nl/rss/PodiuminfoConcertRSS.xml` | Sem chave | [testado] | Só traz os ~20 shows do **dia** ("11/11 : Overmono – Gashouder, Amsterdam"), sem resumo. Não serve para antecedência. |
| Festivalinfo – notícias / agenda | `https://www.festivalinfo.nl/rss/FestivalinfoNewsRSS.xml`, `…/FestivalinfoFestivalRSS.xml` | Sem chave | [testado] | Line-ups de festivais ("Allerlaatste Helldorado in Eindhoven met o.a. Amenra…"). ~1,6/dia. |
| Paylogic / Partyflock / Effenaar | – | – | [testado: sem RSS] | `partyflock.nl/rss` e `effenaar.nl/rss` = 404. O Paylogic não tem API pública de descoberta. |

**Recomendação:** lista de artistas do leitor → RA GraphQL (eletrônica, por artista e país NL) + Podiuminfo/Festivalinfo RSS (anúncios, com filtro pelo nome) + Ticketmaster com chave grátis (shows grandes). Peça o app_id da Bandsintown só se o resto não bastar.

---

## 7. RSSHub e RSS-Bridge, explicados de forma simples

**O que é o RSSHub:** um programa que **cria feeds RSS para sites que não têm feed**. Ele visita a página (ou a API escondida do site), pega os títulos e links e devolve um RSS normal. Cada site tem uma "rota" escrita pela comunidade, por exemplo `/anthropic/news`, `/steam/...`, `/nasa/...` ou `/nltimes/...`. Seu programa em Python continua lendo RSS como sempre; só o endereço muda para o seu RSSHub.

- **Rodar em casa (Docker no Pi 5):** imagem oficial `diygod/rsshub` (também em `ghcr.io/diygod/rsshub`), com suporte a **linux/arm64** (o arm/v7 de 32 bits foi abandonado em abr/2025). Para rodar, basta `docker run -d --name rsshub -p 1200:1200 diygod/rsshub` e abrir `http://<ip-do-pi>:1200`.
- **Tamanho:** a imagem `latest` ocupa ~136 MB (arm64, comprimida). A `chromium-bundled` ocupa ~394 MB e inclui um navegador para sites que só funcionam com JavaScript.
- **Memória:** a documentação não informa. Por ser um processo Node.js, espere algo como 150–300 MB na versão leve (estimativa minha). Com Chromium ou Browserless, cada página aberta pode somar centenas de MB. Num Pi de 8 GB, a versão leve cabe folgada. Meça com `docker stats`.
- **Opcional:** o `docker-compose.yml` oficial adiciona Redis (cache) e Browserless (navegador separado). O cache é ajustado com `CACHE_EXPIRE`.
- **Atenção:** a instância pública `rsshub.app` devolveu 403 no teste. Rode a sua. Não há rota pronta para Studio040, ED, Resident Advisor ou Gematsu.

**RSS-Bridge (alternativa):** faz a mesma coisa, mas é escrito em PHP, mais simples e mais leve. Tem menos rotas ("bridges") e um modo genérico (CSS selectors) para montar um feed de qualquer página. A imagem `rssbridge/rss-bridge` tem ~95 MB em arm64 (também há arm de 32 bits), e o consumo é de poucas dezenas de MB. É boa para 1–2 sites específicos. Para sites em JavaScript puro, como o Studio040, nenhum dos dois funciona sem navegador headless.

**Na prática:** como quase tudo nesta lista já tem RSS ou API, o RSSHub é **opcional**. Ele só vale a pena se você quiser Studio040 ou outro site sem feed.

---

## 8. Embeddings locais (Ollama, CPU do Pi 5) para dedup e relevância

Tamanhos tirados de ollama.com/library em 2026-11-11.

| Modelo (tag Ollama) | Parâmetros | Download | Multilíngue (pt/en/nl) | Contexto | Velocidade estimada no Pi 5** | Observação |
|---|---|---|---|---|---|---|
| `embeddinggemma:300m-qat-q8_0` (ou `-q4_0`, 239 MB) | 300M | 338 MB (bf16: 622 MB) | Sim (100+ idiomas) | 2k | ~10–20 textos/s | **Melhor custo-benefício**: multilíngue, pequeno, quantizado. Suporta dimensões menores (MRL: 768→256/128). |
| `qwen3-embedding:0.6b` | 0,6B | 639 MB (q8) | Sim (100+) | 32k | ~5–10/s | Qualidade alta em benchmarks multilíngues. Aceita instrução na query (bom para "relevância para o leitor X"). |
| `bge-m3` | 567M | 1,2 GB (fp16) | Sim (100+) | 8k | ~4–8/s | Referência clássica multilíngue. Mais pesado (fp16). |
| `granite-embedding:278m` | 278M | 563 MB | Sim (12 idiomas, inclui pt e nl) | 512 | ~10–15/s | Licença Apache, IBM. |
| `paraphrase-multilingual` | 278M | 563 MB | Sim (50+) | 128 tokens | ~15–25/s | Antigo, contexto curto. Só título + 1 frase. |
| `snowflake-arctic-embed2` | 568M | 1,2 GB | Sim | 8k | ~4–8/s | Alternativa ao bge-m3. |
| `nomic-embed-text-v2-moe` | 475M (MoE) | 958 MB | Sim (~100) | 512 | ~8–15/s | O v1 abaixo é só inglês. |
| `nomic-embed-text` (v1.5) | 137M | 274 MB | **Fraco** (treinado em inglês) | 8k | ~25–40/s | Evitar para NL e PT. |
| `multilingual-e5` | – | – | Sim | 512 | – | **Não está na biblioteca oficial do Ollama.** Só existe via uploads da comunidade ou GGUF manual. |

\*\* **Estimativa, não medida.** Não achei benchmark publicado de embeddings no Pi 5, e esta máquina de pesquisa é x86. As estimativas valem para textos curtos (título + resumo, ~100 tokens) num Cortex-A76 de 4 núcleos com o modelo já carregado. Com ~300–500 itens/dia, **qualquer modelo da tabela processa tudo em 1–2 minutos**, então velocidade não é o gargalo. Para medir: chame `POST /api/embed` com `input` em lote (lista de 32 textos) e cronometre com o modelo já carregado (`keep_alive`).

**Recomendação:** `embeddinggemma:300m-qat-q8_0` como padrão e `qwen3-embedding:0.6b` se quiser mais qualidade.
- **Deduplicação:** similaridade de cosseno ≥ ~0,85–0,90 entre título + resumo dentro de uma janela de 48 h. Calibre com exemplos reais, como a mesma promoção de milhas vinda de PdP, PPV e MD.
- **Relevância:** calcule a similaridade com um "perfil" (frases de exemplo do que o leitor quer, por exemplo os títulos "queremos" da seção 2) e use limiar ou ranking. O LLM fica só para resumir ou traduzir os poucos itens finais.

---

## Fontes consultadas
- Feeds listados acima (fetch direto em 2026-11-11).
- IGDB API docs: https://api-docs.igdb.com/
- Ticketmaster Getting Started: https://developer.ticketmaster.com/products-and-docs/apis/getting-started/
- Bandsintown API docs: https://help.artists.bandsintown.com/en/articles/9186477-api-documentation · FAQ para quem não é artista: https://help.artists.bandsintown.com/en/articles/3372745-can-i-have-access-to-the-api-and-an-api-key-if-i-m-not-an-artist · Termos: https://corp.bandsintown.com/data-applications-terms
- Songkick (status das chaves, fontes secundárias): https://publicapis.io/songkick-api · https://www.change.org/p/grant-the-songkick-export2excel-app-access-to-the-songkick-database-again
- RSSHub deploy: https://docs.rsshub.app/deploy/ · Docker Hub `diygod/rsshub`, `rssbridge/rss-bridge` (tags e arquiteturas via API do Hub)
- Feeds comunitários da Anthropic: https://github.com/Olshansk/rss-feeds
- Ollama library: https://ollama.com/library/embeddinggemma · /qwen3-embedding · /bge-m3 · /granite-embedding · /paraphrase-multilingual · /snowflake-arctic-embed2 · /nomic-embed-text-v2-moe · /nomic-embed-text
