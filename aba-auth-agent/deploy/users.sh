#!/bin/bash
# Behind the lumen-users command in aws.yaml:  users.sh <action> <username> <name> <role>
# A temporary password goes to Parameter Store for the owner and is never printed here, because
# this output is visible to whoever ran the command.
set -euo pipefail
action=$1 username=$2 name=$3 role=$4

args=("$action")
[ "$action" = list-users ] || args+=("$username")
case $action in
    add-user)
        [ "$name" = - ] && name=$username
        args+=(--name "$name" --role "$role") ;;
    set-role) args+=("$role") ;;
esac

output=$("${LUMEN_USERS:-/usr/local/bin/lumen-users}" "${args[@]}" 2>&1) || { echo "$output"; exit 1; }
password=$(sed -n 's/^Temporary password for .*: //p' <<<"$output")
if [ -z "$password" ]; then
    echo "$output"
    exit
fi

set -a
# shellcheck source=/dev/null
. "${LUMEN_AWS_ENV:-/etc/lumen/aws.env}"
set +a
# From a file, so the password isn't in the process list
file=$(umask 077 && mktemp)
trap 'rm -f "$file"' EXIT
printf '%s' "$password" > "$file"
aws ssm put-parameter --name /lumen/temporary-password --type SecureString --overwrite \
    --value "file://$file" >/dev/null
echo "Done: $action $username. The temporary password is in Parameter Store, under /lumen/temporary-password."
