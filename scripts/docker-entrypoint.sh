#!/bin/sh
# Entrypoint de la imatge (ADR 0011). Un sol procés i un sol worker: APScheduler i SQLite (WAL) viuen dins el procés.
set -eu

DATA_DIR="${DADA_DATA_DIR:-/data}"
mkdir -p "$DATA_DIR/cache"

# `--no-access-log`: els registres d'accés duen les URL amb la clau d'accés (?k=) i les IP; no es conserven (RGPD, minimització).
# `--proxy-headers`: darrere de Railway, `request.client` ha de ser la IP real per al límit de ritme.
set -- python -m uvicorn dada.main:app \
    --app-dir /app/backend/src \
    --host 0.0.0.0 --port "${PORT:-8000}" \
    --workers 1 \
    --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}" \
    --no-server-header --no-access-log

if [ "$(id -u)" = "0" ]; then
    # Els volums de Railway es munten com a root. Si podem deixar-los a l'usuari `dada`, baixem privilegis; si no, seguim com a root (avís).
    # UID/GID reals de l'usuari `dada` (el grup de sistema que crea `useradd --user-group` no té GID 10001).
    if chown -R dada:dada "$DATA_DIR" 2>/dev/null && command -v setpriv >/dev/null 2>&1; then
        exec setpriv --reuid="$(id -u dada)" --regid="$(id -g dada)" --clear-groups "$@"
    fi
    echo "AVÍS: no s'ha pogut baixar privilegis; l'app corre com a root." >&2
fi
exec "$@"
