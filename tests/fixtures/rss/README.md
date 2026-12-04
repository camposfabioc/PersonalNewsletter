# Fixtures de RSS/Atom

Feeds reais gravados em 12/11/2026 (~17:40 Amsterdam), sem edição:

| Arquivo | URL | Formato |
|---|---|---|
| `arstechnica_ai.xml` | https://arstechnica.com/ai/feed/ | RSS 2.0, `+0000`, categorias |
| `simonwillison_atom.xml` | https://simonwillison.net/atom/everything/ | Atom, ISO 8601, tags |
| `hnrss_llm.xml` | https://hnrss.org/newest?q=LLM+OR+Claude+OR+OpenAI+OR+Anthropic&points=150 | RSS 2.0; o link é o artigo, não o HN |
| `passageiro_transferencia.xml` | https://passageirodeprimeira.com/categorias/promocoes/transferencia-de-pontos/feed/ | RSS 2.0 WordPress (rodapé "O post … apareceu primeiro em") |
| `esa_topnews.xml` | https://www.esa.int/rssfeed/TopNews | RSS 2.0, guid não é URL |
| `ed_eindhoven.xml` | https://www.ed.nl/eindhoven/rss.xml | RSS 2.0, `GMT`, holandês |
| `deepmind.xml` | https://deepmind.google/blog/rss.xml | RSS 2.0, 100 itens desde 12/2025 |

`casos.xml` é escrito à mão: data `-0300` e `+0100`, entradas sem data/link/título, link com
`utm_*` e fragmento, entidades HTML, categoria em branco e um "The post-" que não é rodapé.

Para regravar: `curl -sL -A "personalnewsletter/0.1 (+uso pessoal)" -o <arquivo> <url>` e ajustar
os valores esperados em `tests/test_rss.py` a partir do arquivo novo.
