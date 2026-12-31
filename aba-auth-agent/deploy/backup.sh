#!/bin/bash
# Copy the database and the accounts file to the encrypted backup bucket.
# Needs BACKUP_BUCKET (from /etc/lumen/backup.env). Fails loudly rather than upload a bad copy.
set -euo pipefail
umask 077

data=${LUMEN_DATA:-/var/lib/lumen}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

mkdir "$work/lumen"
# .backup takes a consistent copy even while the app is writing
sqlite3 "$data/aba_auth.db" ".timeout 10000" ".backup '$work/lumen/aba_auth.db'"
[ "$(sqlite3 "$work/lumen/aba_auth.db" 'PRAGMA integrity_check')" = ok ]
cp "$data/auth_config.yaml" "$work/lumen/"
tar -C "$work" -czf "$work/backup.tar.gz" lumen

name="lumen-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
aws s3 cp --only-show-errors --sse aws:kms "$work/backup.tar.gz" "s3://$BACKUP_BUCKET/backups/$name"
echo "Backed up to s3://$BACKUP_BUCKET/backups/$name"
