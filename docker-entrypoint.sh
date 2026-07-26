#!/bin/sh
set -eu

# Railway Volumes are mounted at runtime and can be owned by root. The image
# intentionally starts as root so it can prepare /data reliably before SQLite
# opens the database. The application itself does not execute shell commands.
DB_PATH="${DB_PATH:-/data/dostino.sqlite3}"
BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
DB_DIR="$(dirname "$DB_PATH")"

mkdir -p "$DB_DIR" "$BACKUP_DIR" /app/data
chmod 0770 "$DB_DIR" "$BACKUP_DIR" 2>/dev/null || true

# Fail early with a clear log message instead of timing out at Railway's
# network healthcheck when the mounted storage is not writable.
probe="$DB_DIR/.dostino-write-test-$$"
if ! (umask 077 && : > "$probe") 2>/dev/null; then
  echo "FATAL: database directory is not writable: $DB_DIR" >&2
  echo "Mount the Railway Volume at /data or change DB_PATH to a writable path." >&2
  exit 78
fi
rm -f "$probe"

export PORT="${PORT:-8080}"
exec "$@"
