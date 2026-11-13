#!/usr/bin/env bash
# Atualiza o deploy no Pi: código novo + dependências + checagem rápida.
#   ~/FabioNewsletter/deploy/atualizar.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

git pull --ff-only
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -e .

# Valida o YAML e as Fontes sem enviar nem gravar nada.
.venv/bin/fabionewsletter edition --dry-run --forcar > /dev/null
# O serviço do bot (deploy/fabionewsletter-bot.service) só vê código novo ao reiniciar.
if systemctl --user is-enabled --quiet fabionewsletter-bot 2>/dev/null; then
    systemctl --user restart fabionewsletter-bot
fi
echo "ok: $(git log -1 --format='%h %s')"
