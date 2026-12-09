#!/usr/bin/env bash
set -euo pipefail

: "${POSTGRES_BACKUP_URL:?Set POSTGRES_BACKUP_URL to a libpq PostgreSQL URL}"
: "${BACKUP_DIR:?Set BACKUP_DIR to a protected backup directory}"

umask 077
install -d -m 700 "$BACKUP_DIR"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="${BACKUP_DIR%/}/bluknowledge-${timestamp}.dump"

pg_dump "$POSTGRES_BACKUP_URL" --format=custom --no-owner --no-acl --file="$target"
chmod 600 "$target"
shasum -a 256 "$target" > "${target}.sha256"
chmod 600 "${target}.sha256"
pg_restore --list "$target" >/dev/null
printf '%s\n' "$target"
