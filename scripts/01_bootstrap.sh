#!/usr/bin/env bash
# =====================================================================
# Creates every piece of GCP infrastructure. Idempotent: run it again any
# time; things that already exist are left alone.
#   APIs, bucket (+ lifecycle), service accounts, IAM roles,
#   BigQuery datasets/tables/permissions, Dataform repository + workspace.
# =====================================================================
source "$(dirname "$0")/lib.sh"
gcloud config set project "$PROJECT_ID" >/dev/null

step "1/7 Enabling APIs (takes a minute the first time)"
gcloud services enable \
  bigquery.googleapis.com bigquerystorage.googleapis.com dataform.googleapis.com \
  storage.googleapis.com run.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com secretmanager.googleapis.com iam.googleapis.com \
  iamcredentials.googleapis.com cloudresourcemanager.googleapis.com
ok "APIs enabled"

step "2/7 Landing bucket gs://$BUCKET"
if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" \
    --default-storage-class=STANDARD --uniform-bucket-level-access \
    --public-access-prevention --soft-delete-duration=0
fi
gcloud storage buckets update "gs://$BUCKET" --lifecycle-file="$ROOT/scripts/lifecycle.json" >/dev/null
ok "bucket ready (landing/ files auto-delete after 30 days, no soft delete)"

step "3/7 Service accounts"
make_sa() {
  local name=$1 desc=$2
  if ! gcloud iam service-accounts describe "$name@$PROJECT_ID.iam.gserviceaccount.com" >/dev/null 2>&1; then
    gcloud iam service-accounts create "$name" --display-name="$desc"
  fi
  ok "$name"
}
make_sa sa-dataform "Runs the Dataform pipeline"
make_sa sa-runner   "Runs local tools: extractor, AI jobs, pipeline trigger"
make_sa sa-chatbot  "Chatbot on Cloud Run (reads semantic only)"
sleep 5   # new service accounts take a few seconds to become usable

step "4/7 Project-level roles"
bind() { gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="$1" --role="$2" --condition=None >/dev/null; ok "$2 -> ${1#*:}"; }
bind "serviceAccount:$SA_DATAFORM" roles/bigquery.dataEditor
bind "serviceAccount:$SA_DATAFORM" roles/bigquery.jobUser
bind "serviceAccount:$SA_RUNNER"   roles/bigquery.jobUser
bind "serviceAccount:$SA_RUNNER"   roles/bigquery.dataViewer
bind "serviceAccount:$SA_RUNNER"   roles/dataform.editor
bind "serviceAccount:$SA_CHATBOT"  roles/bigquery.jobUser

gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$SA_DATAFORM" --role=roles/storage.objectViewer >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$SA_RUNNER" --role=roles/storage.objectAdmin >/dev/null
ok "bucket: sa-dataform can read, sa-runner can read/write"

step "5/7 Who may act as whom"
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
# Make sure the Dataform service agent exists (Google's own account that runs Dataform).
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://serviceusage.googleapis.com/v1beta1/projects/${PROJECT_ID}/services/dataform.googleapis.com:generateServiceIdentity" >/dev/null
sleep 5
DF_AGENT="service-${PROJECT_NUMBER}@gcp-sa-dataform.iam.gserviceaccount.com"
act_as() { gcloud iam service-accounts add-iam-policy-binding "$1" --member="$2" --role="$3" >/dev/null; ok "${2#*:} has $3 on ${1%%@*}"; }
act_as "$SA_DATAFORM" "serviceAccount:$DF_AGENT"  roles/iam.serviceAccountTokenCreator
act_as "$SA_DATAFORM" "serviceAccount:$DF_AGENT"  roles/iam.serviceAccountUser
act_as "$SA_DATAFORM" "serviceAccount:$SA_RUNNER" roles/iam.serviceAccountUser
act_as "$SA_RUNNER"   "user:$OWNER_EMAIL"         roles/iam.serviceAccountTokenCreator
act_as "$SA_CHATBOT"  "user:$OWNER_EMAIL"         roles/iam.serviceAccountTokenCreator
act_as "$SA_CHATBOT"  "user:$OWNER_EMAIL"         roles/iam.serviceAccountUser

step "6/7 BigQuery datasets, Python-owned tables and permissions"
python3 "$ROOT/scripts/render_config.py"
(cd "$ROOT" && python3 -m ops.setup_bq)

step "7/7 Dataform repository and workspace"
(cd "$ROOT" && python3 -c "from ops.dataform_runner import ensure_repository, sync_workspace; ensure_repository(); sync_workspace()")

echo -e "\nBootstrap finished. Next: scripts/02_secrets.sh"
