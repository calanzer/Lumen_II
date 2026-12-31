#!/bin/bash
# Put a backup back:  sudo deploy/restore.sh lumen-20270101T090000Z.tar.gz
# Lists the newest backups when run without a name. The data being replaced is kept beside it.
set -euo pipefail
umask 077
set -a
# shellcheck source=/dev/null
. /etc/lumen/backup.env
set +a

if [ $# -ne 1 ]; then
    aws s3 ls "s3://$BACKUP_BUCKET/backups/" | tail -n 15
    exit
fi

data=/var/lib/lumen
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/backups/$1" "$work/backup.tar.gz"
tar -C "$work" -xzf "$work/backup.tar.gz"
[ "$(sqlite3 "$work/lumen/aba_auth.db" 'PRAGMA integrity_check')" = ok ]

systemctl stop lumen
old="$data/before-restore-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$old"
for file in aba_auth.db aba_auth.db-wal aba_auth.db-shm auth_config.yaml; do
    if [ -e "$data/$file" ]; then mv "$data/$file" "$old/"; fi
done
cp "$work"/lumen/* "$data/"
chown -R lumen:lumen "$data"
systemctl start lumen
echo "Restored $1. The data it replaced is in $old."
