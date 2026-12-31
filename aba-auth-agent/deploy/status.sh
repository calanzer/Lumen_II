#!/bin/bash
# Whether Lumen is healthy. Never prints log lines as they are: see errors.sh.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

backup_failed=0
if [ "${1:-no}" = yes ]; then systemctl start lumen-backup || backup_failed=1; fi

echo "Lumen: $(systemctl is-active lumen), restarted $(systemctl show lumen -p NRestarts --value) times by itself"
if curl -fs -m 10 http://127.0.0.1:8000/api/health >/dev/null; then echo "Answers: yes"; else echo "Answers: no"; fi
echo "Version: $(git log -1 --format='%h %cs')"
echo "Web server: $(systemctl is-active nginx)"
echo "Last backup: $(systemctl show lumen-backup -p Result --value), $(systemctl show lumen-backup -p ExecMainExitTimestamp --value)"
echo "Disk: $(df -h --output=pcent,avail / | tail -n 1 | awk '{print $1 " used, " $2 " free"}')"
for certificate in /etc/letsencrypt/live/*/cert.pem; do
    [ -e "$certificate" ] && echo "Certificate until: $(openssl x509 -enddate -noout -in "$certificate" | cut -d= -f2)"
done
if [ -e /var/run/reboot-required ]; then echo "Restart needed: yes, tonight at 10:00 UTC"; fi
exit "$backup_failed"
