#!/usr/bin/env bash
# Builds the chatbot container with Cloud Build and deploys it to Cloud Run.
# Free-tier settings: scale to zero, at most 1 instance, CPU only during requests.
source "$(dirname "$0")/lib.sh"
step "Letting Cloud Build build the container"
# New projects build with the default compute service account, which needs this role.
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role=roles/run.builder --condition=None >/dev/null && ok "build account can build" || true

step "Deploying $CHATBOT_SERVICE to Cloud Run ($REGION)"
gcloud run deploy "$CHATBOT_SERVICE" \
  --source "$ROOT/chatbot" \
  --region "$REGION" \
  --service-account "$SA_CHATBOT" \
  --min-instances 0 --max-instances 1 \
  --memory 512Mi --cpu 1 --concurrency 20 --timeout 300 \
  --session-affinity \
  --allow-unauthenticated \
  --set-env-vars "PROJECT_ID=$PROJECT_ID,BQ_LOCATION=$BQ_LOCATION,GEMINI_MODEL=$GEMINI_MODEL,EMBED_MODEL=$EMBED_MODEL,EMBED_DIM=$EMBED_DIM,MAX_QUESTIONS_PER_SESSION=$MAX_QUESTIONS_PER_SESSION,MAX_BYTES_PER_QUERY=$MAX_BYTES_PER_QUERY" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest,APP_PASSCODE=app-passcode:latest" \
  --quiet

step "Free-tier housekeeping"
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location="$REGION" --policy="$ROOT/scripts/ar_cleanup.json" --no-dry-run --quiet >/dev/null \
  && ok "Artifact Registry keeps only the 2 newest images"
for b in "run-sources-${PROJECT_ID}-${REGION}" "${PROJECT_ID}_cloudbuild"; do
  if gcloud storage buckets describe "gs://$b" >/dev/null 2>&1; then
    gcloud storage buckets update "gs://$b" --lifecycle-file="$ROOT/scripts/build_bucket_lifecycle.json" >/dev/null
    ok "gs://$b deletes build uploads after 7 days"
  fi
done
URL=$(gcloud run services describe "$CHATBOT_SERVICE" --region "$REGION" --format='value(status.url)')
echo -e "\nChatbot is live: $URL  (passcode = APP_PASSCODE from your .env)"
