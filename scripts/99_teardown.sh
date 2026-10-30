#!/usr/bin/env bash
# Removes EVERYTHING this project created (not the project itself).
# For a data-only reset use:  python -m ops.reset
source "$(dirname "$0")/lib.sh"
read -r -p "Delete chatbot, Dataform repo, datasets, bucket, secrets and service accounts in $PROJECT_ID? Type 'teardown': " ans
[[ "$ans" == "teardown" ]] || { echo "Cancelled."; exit 1; }
gcloud run services delete "$CHATBOT_SERVICE" --region "$REGION" --quiet 2>/dev/null && ok "Cloud Run service" || true
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet 2>/dev/null && ok "Artifact Registry repo" || true
(cd "$ROOT" && python3 - <<'PY'
from google.cloud import dataform_v1 as df
from common.config import settings
s = settings()
try:
    df.DataformClient().delete_repository(request={"name": s.dataform_repo_path, "force": True})
    print("    ✓ Dataform repository")
except Exception as exc:
    print(f"    (Dataform repository: {exc})")
PY
)
for ds in bronze silver gold semantic ai ops dq_assertions; do
  bq rm -r -f -d "$PROJECT_ID:$ds" 2>/dev/null && ok "dataset $ds" || true
done
gcloud storage rm -r "gs://$BUCKET" --quiet 2>/dev/null && ok "bucket" || true
for s in gemini-api-key app-passcode; do gcloud secrets delete "$s" --quiet 2>/dev/null && ok "secret $s" || true; done
for sa in "$SA_DATAFORM" "$SA_RUNNER" "$SA_CHATBOT"; do
  gcloud iam service-accounts delete "$sa" --quiet 2>/dev/null && ok "${sa%%@*}" || true
done
echo -e "\nTeardown complete. Re-create everything with scripts/01_bootstrap.sh"
