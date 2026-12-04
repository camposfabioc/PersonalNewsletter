# PersonalNewsletter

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
ssh-keygen -t ed25519 -N "" -f ~/.ssh/personalnewsletter_deploy
cat >> ~/.ssh/config <<'EOF'
Host github-personalnewsletter
    HostName github.com
    User git
    IdentityFile ~/.ssh/personalnewsletter_deploy
    IdentitiesOnly yes
EOF
git clone github-personalnewsletter:camposfabioc/PersonalNewsletter.git ~/PersonalNewsletter
# copiar o .env do PC (scp .env pi:~/PersonalNewsletter/.env && chmod 600)
~/PersonalNewsletter/deploy/atualizar.sh
( crontab -l
  echo '0 8 * * *     $HOME/PersonalNewsletter/deploy/rodar.sh'           # Edição
  echo '40 */3 * * *  $HOME/PersonalNewsletter/deploy/rodar.sh collect'   # acervo
) | crontab -
```

Depois de cada push: `~/PersonalNewsletter/deploy/atualizar.sh`. Logs em
`~/.local/state/personalnewsletter/{edition,collect}.log` (rotação semanal pelo próprio wrapper);
estado e acervo em `~/PersonalNewsletter/data/estado.sqlite`.
