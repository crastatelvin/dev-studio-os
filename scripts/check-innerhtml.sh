#!/usr/bin/env bash
# DS-security: ban dangerouslySetInnerHTML outside an explicit allowlist.
set -euo pipefail
hits=$(grep -rn --include='*.ts' --include='*.tsx' 'dangerouslySetInnerHTML' \
  packages apps 2>/dev/null | grep -v 'scripts/check-innerhtml.sh' || true)
if [ -n "$hits" ]; then
  echo "FAIL: dangerouslySetInnerHTML is banned (untrusted log/diff content must render as inert text):"
  echo "$hits"
  exit 1
fi
echo "PASS: no dangerouslySetInnerHTML"
