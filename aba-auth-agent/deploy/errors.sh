#!/bin/bash
# What has gone wrong lately, without client data:  errors.sh <hours>
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
since="-${1:-24}h"

echo "== Lumen"
journalctl -u lumen --since "$since" -o json --no-pager | python3 -I "$here/safe_errors.py"

echo "== Service starts, stops and crashes"
# Written by systemd itself, not by Lumen
journalctl _PID=1 -u lumen --since "$since" -o short-iso --no-pager -q | tail -n 15

echo "== Backups"
# The backup script and the tools it uses never print what is in the database
journalctl -u lumen-backup --since "$since" -o short-iso --no-pager -q | tail -n 10

echo "== Web server"
# Only counts of known problems: whole lines hold addresses and record ids
journalctl -u nginx --since "$since" -p warning -o cat --no-pager -q | grep -c . | sed 's/^/service warnings: /'
cat /var/log/nginx/error.log 2>/dev/null |
    grep -oE 'connect\(\) failed|upstream timed out|upstream prematurely closed|too large body|limiting requests|SSL_do_handshake\(\) failed' |
    sort | uniq -c

echo "== Out of memory"
journalctl -k --since "$since" -o cat --no-pager -q | grep -c 'Out of memory' | sed 's/^/processes killed: /'
exit 0
