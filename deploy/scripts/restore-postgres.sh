#!/usr/bin/env bash
set -euo pipefail

: "${TARGET_DATABASE_URL:?Set TARGET_DATABASE_URL to an isolated recovery database}"
: "${1:?Pass the custom-format backup path as the first argument}"

backup_path="$1"
if [[ "${CONFIRM_RESTORE:-}" != "RESTORE_ISOLATED_DATABASE" ]]; then
  echo "Refusing restore: set CONFIRM_RESTORE=RESTORE_ISOLATED_DATABASE" >&2
  exit 2
fi
if [[ ! -r "$backup_path" ]]; then
  echo "Backup is not readable: $backup_path" >&2
  exit 2
fi

pg_restore --list "$backup_path" >/dev/null
pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error \
  --dbname="$TARGET_DATABASE_URL" "$backup_path"

psql "$TARGET_DATABASE_URL" --set=ON_ERROR_STOP=1 --tuples-only --command \
  "SELECT version_num FROM alembic_version; SELECT count(*) FROM documents; SELECT count(*) FROM document_chunks; SELECT count(*) FROM conversations;"
