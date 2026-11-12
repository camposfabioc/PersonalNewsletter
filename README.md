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

## Deploy no Pi

Uma vez (deploy key só de leitura, cadastrada em Settings → Deploy keys do repo):

```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/fabionewsletter_deploy
cat >> ~/.ssh/config <<'EOF'
Host github-fabionewsletter
    HostName github.com
    User git
    IdentityFile ~/.ssh/fabionewsletter_deploy
    IdentitiesOnly yes
EOF
git clone github-fabionewsletter:camposfabioc/FabioNewsletter.git ~/FabioNewsletter
# copiar o .env do PC (scp .env pi:~/FabioNewsletter/.env && chmod 600)
~/FabioNewsletter/deploy/atualizar.sh
( crontab -l
  echo '0 8 * * *     $HOME/FabioNewsletter/deploy/rodar.sh'           # Edição
  echo '40 */3 * * *  $HOME/FabioNewsletter/deploy/rodar.sh collect'   # acervo
) | crontab -
```

Depois de cada push: `~/FabioNewsletter/deploy/atualizar.sh`. Logs em
`~/.local/state/fabionewsletter/{edition,collect}.log` (rotação semanal pelo próprio wrapper);
estado e acervo em `~/FabioNewsletter/data/estado.sqlite`.
