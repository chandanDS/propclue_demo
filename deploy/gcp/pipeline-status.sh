#!/usr/bin/env bash
# Print the server's pipeline status as JSON: what the Data pipelines dashboard shows.
#
#   CLOUDSDK_ACTIVE_CONFIG_NAME=propftx bash deploy/gcp/pipeline-status.sh > status.json
#
# Read-only. Runs `python -m pipelines status` as the app user with the app's settings.
set -euo pipefail
PROJECT="${PROJECT:-propftx-prod-508711}"
VM="${VM:-shared-prod-vm1}"
ZONE="${ZONE:-asia-south1-a}"
gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap --project="$PROJECT" --quiet --command \
  'sudo runuser -u propclue-demo -- bash -c "set -a; . /etc/propclue-demo/app.env; set +a; cd /opt/propclue-demo/app; venv/bin/python -m pipelines status"' \
  2>/dev/null
