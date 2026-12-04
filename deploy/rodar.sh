#!/usr/bin/env bash
# Wrapper de cron. No Pi, crontab do usuário:
#   0 8 * * *     $HOME/PersonalNewsletter/deploy/rodar.sh            # Edição
#   40 */3 * * *  $HOME/PersonalNewsletter/deploy/rodar.sh collect    # coleta para o acervo
# Sem subcomando é `edition`; argumentos extras vão para o subcomando (ex.: --dry-run).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMANDO=edition
if [[ "${1:-}" == "edition" || "${1:-}" == "collect" ]]; then
    COMANDO=$1
    shift
fi

ESTADO_LOG="${PERSONALNEWSLETTER_LOG_DIR:-$HOME/.local/state/personalnewsletter}"
LOG="$ESTADO_LOG/$COMANDO.log"
mkdir -p "$ESTADO_LOG" data

# Rotação sem root: o logrotate roda como o usuário, com estado próprio.
sed "s|@LOG@|$ESTADO_LOG/*.log|" deploy/logrotate.conf > "$ESTADO_LOG/logrotate.conf"
/usr/sbin/logrotate -s "$ESTADO_LOG/logrotate.state" "$ESTADO_LOG/logrotate.conf" || true

# Uma execução por vez. A Edição espera a coleta terminar; a coleta pula a rodada se algo
# já estiver rodando (a próxima vem em 3 horas e a Edição coleta de novo de qualquer jeito).
exec 9>"$ESTADO_LOG/rodar.lock"
if [[ "$COMANDO" == "edition" ]]; then ESPERA=(-w 600); else ESPERA=(-n); fi
if ! flock "${ESPERA[@]}" 9; then
    echo "$(date -Is) $COMANDO: outra execução em andamento; saindo" >> "$LOG"
    exit 0
fi

{
    echo "=== $(date -Is) $COMANDO $* ==="
    # A CLI lê .env, config/assuntos.yaml e data/estado.sqlite relativos a este diretório.
    .venv/bin/personalnewsletter "$COMANDO" "$@"
} >> "$LOG" 2>&1
