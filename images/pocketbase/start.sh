#!/bin/sh
set -e

if [ -n "$PB_ENCRYPTION_KEY" ]; then
    PB_ENCRYPTION_KEY=$(printf '%s' "$PB_ENCRYPTION_KEY" | cut -c1-32)
    export PB_ENCRYPTION_KEY
    set -- --encryptionEnv=PB_ENCRYPTION_KEY "$@"
fi

if [ -n "$PB_ADMIN_EMAIL" ] && [ -n "$PB_ADMIN_PASSWORD" ] && [ ! -e /pb/pb_data/.admin ]; then
    /pb/pocketbase superuser upsert "$PB_ADMIN_EMAIL" "$PB_ADMIN_PASSWORD" "$@"
    touch /pb/pb_data/.admin
fi

exec /pb/pocketbase serve --http=0.0.0.0:8080 "$@"
