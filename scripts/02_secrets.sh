#!/usr/bin/env bash
# Stores the Gemini API key and the chatbot passcode in Secret Manager
# (reads them from .env) and lets only the chatbot read them.
source "$(dirname "$0")/lib.sh"
[[ -f "$ROOT/.env" ]] || { echo "Create .env first: cp .env.example .env"; exit 1; }
set -a; source "$ROOT/.env"; set +a

put_secret() {
  local name=$1 value=$2
  [[ -n "$value" ]] || { echo "  $name is empty in .env"; exit 1; }
  if ! gcloud secrets describe "$name" >/dev/null 2>&1; then
    gcloud secrets create "$name" --replication-policy=automatic >/dev/null
  fi
  printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  # Keep only the newest version enabled (free tier = 6 active versions).
  for v in $(gcloud secrets versions list "$name" --filter="state=ENABLED" --format="value(name)" --sort-by=~createTime | tail -n +2); do
    gcloud secrets versions destroy "$v" --secret="$name" --quiet >/dev/null
  done
  gcloud secrets add-iam-policy-binding "$name" \
    --member="serviceAccount:$SA_CHATBOT" --role=roles/secretmanager.secretAccessor >/dev/null
  ok "$name stored (chatbot can read it)"
}
step "Secrets"
put_secret gemini-api-key "$GEMINI_API_KEY"
put_secret app-passcode   "$APP_PASSCODE"
