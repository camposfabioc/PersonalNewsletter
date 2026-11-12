#!/usr/bin/env bash
# Wrapper de cron da Edição. No Pi, crontab do usuário:
#   0 8 * * *  $HOME/FabioNewsletter/deploy/rodar.sh
# Argumentos extras vão para `fabionewsletter edition` (ex.: --dry-run, --forcar).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

ESTADO_LOG="${FABIONEWSLETTER_LOG_DIR:-$HOME/.local/state/fabionewsletter}"
LOG="$ESTADO_LOG/edicao.log"
mkdir -p "$ESTADO_LOG" data

# Rotação sem root: o logrotate roda como o usuário, com estado próprio.
sed "s|@LOG@|$LOG|" deploy/logrotate.conf > "$ESTADO_LOG/logrotate.conf"
/usr/sbin/logrotate -s "$ESTADO_LOG/logrotate.state" "$ESTADO_LOG/logrotate.conf" || true

# Uma execução por vez (cron + manual ao mesmo tempo mandaria a Edição duas vezes).
exec 9>"$ESTADO_LOG/rodar.lock"
if ! flock -n 9; then
    echo "$(date -Is) já existe uma execução em andamento; saindo" >> "$LOG"
    exit 0
fi

{
    echo "=== $(date -Is) edition $* ==="
    # A CLI lê .env, config/assuntos.yaml e data/estado.sqlite relativos a este diretório.
    .venv/bin/fabionewsletter edition "$@"
} >> "$LOG" 2>&1
