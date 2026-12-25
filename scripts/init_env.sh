#!/usr/bin/env bash
# Generate CSPRNG secrets for .env (D-0.5).
set -euo pipefail
if [ -f .env ]; then
  echo ".env already exists — refusing to overwrite." >&2
  exit 1
fi
cp .env.example .env
hmac=$(openssl rand -hex 32)
chain=$(openssl rand -hex 32)
sed -i "s|^STUDIO_HMAC_SECRET=.*|STUDIO_HMAC_SECRET=${hmac}|" .env
sed -i "s|^STUDIO_AUDIT_CHAIN_KEY=.*|STUDIO_AUDIT_CHAIN_KEY=${chain}|" .env
chmod 600 .env
echo "Wrote .env with fresh secrets (mode 600)."
