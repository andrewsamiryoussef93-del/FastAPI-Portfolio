#!/usr/bin/env sh
# Run on the VPS in the project directory (e.g. ~/portfolio):
#   chmod +x vps-deploy-letsencrypt.sh && ./vps-deploy-letsencrypt.sh
set -eu

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

ENV_FILE="$ROOT/.env"
LINE='LETSENCRYPT_ROOT=/etc/letsencrypt'

if [ ! -f "$ENV_FILE" ]; then
  echo "No .env found at $ENV_FILE — create it first (copy from .env.example)." >&2
  exit 1
fi

if grep -q '^LETSENCRYPT_ROOT=' "$ENV_FILE" 2>/dev/null; then
  if grep -q '^LETSENCRYPT_ROOT=/etc/letsencrypt' "$ENV_FILE"; then
    echo "LETSENCRYPT_ROOT is already set to /etc/letsencrypt."
  else
    sed -i.bak "s|^LETSENCRYPT_ROOT=.*|$LINE|" "$ENV_FILE" && rm -f "$ENV_FILE.bak"
    echo "LETSENCRYPT_ROOT updated to /etc/letsencrypt."
  fi
else
  printf '\n%s\n' "$LINE" >> "$ENV_FILE"
  echo "LETSENCRYPT_ROOT added to .env."
fi

mkdir -p static certbot/www
chmod -R 755 static 2>/dev/null || true

echo "Restarting containers..."
docker compose up -d --build

echo "Nginx config test (in container):"
docker compose exec -T nginx nginx -t

echo "Done. Test with: curl -sI https://andrew.co.nl/ | head -5"
