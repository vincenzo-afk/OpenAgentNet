#!/usr/bin/env bash
# Makes the passwords of the local message server once, in infra/docker/.env. Compose reads them from there.
set -euo pipefail
file="$(cd "$(dirname "$0")/.." && pwd)/infra/docker/.env"
[ -f "$file" ] && { echo "$file is there already"; exit 0; }
umask 077
api="a$(openssl rand -hex 16)"
{ echo "NATS_API_PASSWORD=$api"; echo "NATS_SYS_PASSWORD=a$(openssl rand -hex 16)"; echo "NATS_URL=nats://api:$api@nats:4222"; } > "$file"
echo "Made $file"
