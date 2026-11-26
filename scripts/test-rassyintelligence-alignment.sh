#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d /tmp/qwencode-alignment.XXXXXX)"
trap 'rm -rf -- "$tmp"' EXIT

python3 "$root/scripts/configure-qwencode-rassyintelligence.py" \
  --home "$tmp/home" --base-url http://127.0.0.1:8844/v1 --quiet

grep -F 'export OPENAI_MODEL="rassy-code"' "$root/bin/qwencode" >/dev/null
grep -F 'QWENCODE_RASSYINTELLIGENCE_API_KEY' "$root/bin/qwencode" >/dev/null
grep -F 'QWENCODE_RASSYINTELLIGENCE_BASE_URL' "$root/bin/qwencode" >/dev/null
grep -F '/data/apps/rassyintel/.env' "$root/bin/qwencode" >/dev/null
grep -F 'runtime/qwen-code/node/bin' "$root/bin/qwen" >/dev/null
grep -F 'runtime/qwen-code-v0.28.4' "$root/bin/qwen" >/dev/null
if grep -F '/home/ianras/.nvm' "$root/bin/qwen" >/dev/null; then
  echo 'Qwen launcher still depends on a user-home runtime' >&2
  exit 1
fi
"$root/bin/qwen" --version | grep -F '0.28.4' >/dev/null
grep -F 'QWENCODE_RASSYINTELLIGENCE_API_KEY' "$tmp/home/settings.json" >/dev/null
grep -F '"id": "rassy-code"' "$tmp/home/settings.json" >/dev/null
grep -F '"wireApi": "chat-completions"' "$tmp/home/settings.json" >/dev/null
grep -F '"network": "closed"' "$tmp/home/settings.json" >/dev/null
test -f "$tmp/home/skills/hermes-handoff/SKILL.md"
if grep -Eq 'rassy-(intelligence|fast|utility|quick)|QWENCODE_PARALLEL_API_KEY|/data/rassyintelligence/\.env' \
  "$root/bin/qwencode" "$root/config/qwencode/rassyintelligence-models.json" "$tmp/home/settings.json"; then
  echo 'retired route, integration, or credential path remains in managed Qwen configuration' >&2
  exit 1
fi

printf '%s\n' 'Qwen Code RassyIntelligence alignment checks passed.'
