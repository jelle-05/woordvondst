#!/usr/bin/env bash
# Consistente SQLite-back-up van je eigen gegevens (kaarten, voortgang, levels): online backup-API, veilig
# terwijl de app draait. Het woordenboek (woordenboek.sqlite) zit er bewust niet in: dat is herbouwbaar met
# 'flask import-wiktionary'. Zo blijft een back-up klein (< 1 MB) en worden ze 60 dagen bewaard.
# De pc haalt ze dagelijks op met deploy/pull-backups.ps1.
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
find "$DIR" -name 'woordvondst-*.sqlite.gz' -mtime +60 -delete
echo "Back-up: $FILE.gz ($(du -h "$FILE.gz" | cut -f1))"
