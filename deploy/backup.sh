#!/usr/bin/env bash
# Consistente SQLite-back-up (veilig terwijl de app draait), 14 dagen bewaard.
set -euo pipefail
DIR=/opt/woordvondst/backups
mkdir -p "$DIR"
FILE="$DIR/woordvondst-$(date +%F).sqlite"
/opt/woordvondst/venv/bin/flask --app woordvondst backup "$FILE"
gzip -f "$FILE"
find "$DIR" -name 'woordvondst-*.sqlite.gz' -mtime +14 -delete
