#!/usr/bin/env bash
# Consistente SQLite-back-up (online backup-API, veilig terwijl de app draait), 14 dagen bewaard.
# Werkt zowel via de systemd-timer als handmatig: sudo -u woordvondst /opt/woordvondst/app/deploy/backup.sh
set -euo pipefail
cd /
DB="${WOORDVONDST_DB:-/opt/woordvondst/data/woordvondst.sqlite}"
DIR=/opt/woordvondst/backups
mkdir -p "$DIR"
FILE="$DIR/woordvondst-$(date +%F).sqlite"
rm -f "$FILE"
sqlite3 "$DB" ".backup '$FILE'"
sqlite3 "$FILE" "PRAGMA integrity_check;" | grep -qx ok
gzip -f "$FILE"
find "$DIR" -name 'woordvondst-*.sqlite.gz' -mtime +14 -delete
echo "Back-up: $FILE.gz ($(du -h "$FILE.gz" | cut -f1))"
