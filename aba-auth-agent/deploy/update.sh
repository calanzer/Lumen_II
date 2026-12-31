#!/bin/bash
# Install the latest version from GitHub:  sudo /opt/lumen/aba-auth-agent/deploy/update.sh
set -euo pipefail

main() {
    cd "$(dirname "$0")/.."
    systemctl start lumen-backup   # a fresh copy first; stops here if it fails
    local before
    before=$(git rev-parse --short HEAD)
    git pull --ff-only
    deploy/build.sh
    deploy/api-key.sh
    install -m 644 deploy/lumen.service deploy/lumen-backup.service deploy/lumen-backup.timer /etc/systemd/system/
    systemctl daemon-reload
    systemctl restart lumen
    for _ in $(seq 20); do
        if curl -fs http://127.0.0.1:8000/api/health >/dev/null; then
            echo "Updated from $before to $(git rev-parse --short HEAD)."
            return
        fi
        sleep 1
    done
    echo "Lumen did not start. See: journalctl -u lumen -n 50" >&2
    echo "To go back: git -C /opt/lumen checkout $before, then run deploy/build.sh and restart lumen." >&2
    exit 1
}

# Read whole before running, because the pull can replace this file
main
exit
