# FabioNewsletter

Toda manhã, uma **Edição** curta no Telegram com as Novidades dos Assuntos que o leitor
acompanha (Esportes, Shows, AI, Milhas, Games, Espaço, Eindhoven), no lugar do feed do Instagram.

- Especificação: [spec.md](spec.md) · Vocabulário: [GLOSSARY.md](GLOSSARY.md)
- Plano: [plan.md](plan.md) · Checklist: [todo.md](todo.md)
- Decisões: [docs/adr/](docs/adr/) · Pesquisa: [docs/research/](docs/research/)

## Desenvolvimento

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest            # suíte padrão (sem chamadas externas)
.venv/bin/pytest -m live    # smoke tests contra as Fontes reais
.venv/bin/ruff check .
```
