#!/usr/bin/env bash
# Run later by a cloud administrator. Never run by the app or during startup.
set -euo pipefail
: "${PROJECT:?Set PROJECT to the GCP project ID}"
: "${BUCKET:?Set BUCKET to a globally unique private bucket name}"
: "${VM_SERVICE_ACCOUNT:?Set VM_SERVICE_ACCOUNT to the API VM service account email}"
REGION="${REGION:-asia-south1}"

gcloud services enable storage.googleapis.com iamcredentials.googleapis.com --project="$PROJECT"
if ! gcloud storage buckets describe "gs://$BUCKET" --project="$PROJECT" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" --project="$PROJECT" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention --soft-delete-duration=7d
else
  gcloud storage buckets update "gs://$BUCKET" --project="$PROJECT" \
    --uniform-bucket-level-access --public-access-prevention --soft-delete-duration=7d
fi
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --project="$PROJECT" \
  --member="serviceAccount:$VM_SERVICE_ACCOUNT" --role=roles/storage.objectUser
# VM ADC uses IAM signBlob to sign download links without a downloaded key.
gcloud iam service-accounts add-iam-policy-binding "$VM_SERVICE_ACCOUNT" --project="$PROJECT" \
  --member="serviceAccount:$VM_SERVICE_ACCOUNT" --role=roles/iam.serviceAccountTokenCreator
printf '\nAdd these lines to /etc/propclue-demo/assets.env on the VM:\n'
printf 'PROPCLUE_ASSETS_BUCKET=%s\nPROPCLUE_ASSETS_SIGNER_EMAIL=%s\n' "$BUCKET" "$VM_SERVICE_ACCOUNT"
