#!/bin/bash
# Fetch the Anthropic API key from Secrets Manager into a file only root can read. Prints nothing.
set -euo pipefail
umask 077
set -a
# shellcheck source=/dev/null
. /etc/lumen/aws.env
set +a
key=$(aws secretsmanager get-secret-value --secret-id "$API_KEY_SECRET" --query SecretString --output text)
[ -n "$key" ]
printf 'ANTHROPIC_API_KEY=%s\n' "$key" > /etc/lumen/lumen.env.new
mv /etc/lumen/lumen.env.new /etc/lumen/lumen.env
