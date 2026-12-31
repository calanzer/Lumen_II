#!/bin/bash
# Set up Lumen on a new Ubuntu 24.04 server made with aws.yaml. Safe to run again.
#   sudo /opt/lumen/aba-auth-agent/deploy/install.sh app.example.com you@example.com
set -euo pipefail

if [ $# -ne 2 ] || [ "$(id -u)" -ne 0 ]; then
    echo "Usage: sudo $0 <domain> <email for certificate notices>" >&2
    exit 1
fi
domain=$1 email=$2
here=$(cd "$(dirname "$0")" && pwd)
if [ "$here" != /opt/lumen/aba-auth-agent/deploy ]; then
    echo "Lumen must be in /opt/lumen. This copy is in $here." >&2
    exit 1
fi
if [ ! -s /etc/lumen/backup.env ]; then
    echo "/etc/lumen/backup.env is missing. The server should be made with deploy/aws.yaml." >&2
    exit 1
fi

echo "== System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -qy python3-venv nginx certbot python3-certbot-nginx sqlite3 curl xz-utils unattended-upgrades
command -v aws >/dev/null || snap install aws-cli --classic
# Security updates install themselves; restart for them at night (10:00 UTC) when needed
cat > /etc/apt/apt.conf.d/52lumen <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "10:00";
CONF

node=v24.24.0
node_sha256=1d72b6c0f94bed300f455af7a57c373b1b899cf6768c51176b336a200db5de31
if [ "$(node --version 2>/dev/null || true)" != "$node" ]; then
    echo "== Node $node"
    archive=$(mktemp)
    curl -fsSL "https://nodejs.org/dist/$node/node-$node-linux-arm64.tar.xz" -o "$archive"
    echo "$node_sha256  $archive" | sha256sum --check --quiet
    tar -xJf "$archive" -C /usr/local --strip-components=1 --exclude='*.md' --exclude=LICENSE
    rm "$archive"
fi

echo "== Lumen"
id lumen >/dev/null 2>&1 || useradd --system --home-dir /var/lib/lumen --shell /usr/sbin/nologin lumen
install -d -m 700 -o lumen -g lumen /var/lib/lumen
"$here/build.sh"

if [ ! -s /etc/lumen/lumen.env ]; then
    read -rsp "Paste the Anthropic API key (it won't show), then press Enter: " key
    echo
    [ -n "$key" ] || { echo "No key entered." >&2; exit 1; }
    (umask 077 && printf 'ANTHROPIC_API_KEY=%s\n' "$key" > /etc/lumen/lumen.env)
fi

cat > /usr/local/bin/lumen-users <<'WRAPPER'
#!/bin/bash
# Manage who can sign in:  sudo lumen-users --help
set -euo pipefail
umask 077
cd /opt/lumen/aba-auth-agent
exec runuser -u lumen -- env ABA_PRODUCTION=1 ABA_DB_PATH=/var/lib/lumen/aba_auth.db \
    ABA_AUTH_CONFIG=/var/lib/lumen/auth_config.yaml PYTHONDONTWRITEBYTECODE=1 .venv/bin/python manage.py "$@"
WRAPPER
chmod 755 /usr/local/bin/lumen-users

install -m 644 "$here"/lumen.service "$here"/lumen-backup.service "$here"/lumen-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable lumen lumen-backup.timer
systemctl restart lumen
systemctl start lumen-backup.timer

echo "== Web server and certificate"
sed "s/DOMAIN/$domain/" "$here/nginx.conf" > /etc/nginx/sites-available/lumen
ln -sf /etc/nginx/sites-available/lumen /etc/nginx/sites-enabled/lumen
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx
certbot --nginx --non-interactive --agree-tos --redirect --keep-until-expiring -m "$email" -d "$domain"

echo
echo "Lumen is running at https://$domain"
echo "Next, add yourself:  sudo lumen-users add-user <username> --name \"Your Name\" --role admin"
