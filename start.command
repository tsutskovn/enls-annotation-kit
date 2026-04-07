#!/usr/bin/env bash
# Двойной клик на Mac — откроет диалог с выбором person1 / person2
set -euo pipefail

cd "$(dirname "$0")"

PERSON=$(osascript <<'EOF'
set choices to {"person1", "person2"}
set result to choose from list choices with prompt "Кто ты?" default items {"person1"}
if result is false then error number -128
item 1 of result
EOF
)

./start.sh "$PERSON"
