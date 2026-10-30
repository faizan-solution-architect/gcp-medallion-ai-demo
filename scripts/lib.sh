#!/usr/bin/env bash
# Shared helpers for every script: loads config.env and stops on the first error.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ ! -f "$ROOT/config.env" ]]; then
  echo "config.env not found. Run:  cp config.env.example config.env  and fill it in." >&2
  exit 1
fi
set -a
# shellcheck disable=SC1091
source "$ROOT/config.env"
set +a
SA_DATAFORM="sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com"
SA_RUNNER="sa-runner@${PROJECT_ID}.iam.gserviceaccount.com"
SA_CHATBOT="sa-chatbot@${PROJECT_ID}.iam.gserviceaccount.com"
step() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }
ok()   { printf "    \033[32m✓\033[0m %s\n" "$*"; }
