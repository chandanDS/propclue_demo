#!/usr/bin/env bash
# Deploy this Streamlit app to PropFTX's shared Google Cloud VM as demo.propclue.com.
# Run from the repository root on a Mac signed in to gcloud:
#
#   CLOUDSDK_ACTIVE_CONFIG_NAME=propftx bash deploy/gcp/deploy-demo.sh
#   ... --reload-seed   also replaces the hosted catalogue with seed/propclue_catalogue.sql.gz
#
# Ships the committed HEAD, never the working tree. Local runs are untouched: they keep
# reading the Postgres on your own machine.
#
# On the VM:
#   - The app runs as its own system user under systemd, bound to 127.0.0.1:8601, with the
#     same sandbox as the PropClue API. No Docker.
#   - It reads a copy of the seed in database propclue_demo_catalogue, through a role that
#     is read-only there. Accounts, favourites and saved comparisons go to propclue_demo_app.
#     PropClue's live propcluev1 is never touched.
#   - Settings live in /etc/propclue-demo/app.env (root only), never in git.
#   - nginx serves it on 443 with the propclue.com Cloudflare origin certificate and
#     origin-pull checks. The firewall only admits Cloudflare.
set -euo pipefail

PROJECT="${PROJECT:-propftx-prod-508711}"
VM="${VM:-shared-prod-vm1}"
ZONE="${ZONE:-asia-south1-a}"
G=(--zone="$ZONE" --tunnel-through-iap --project="$PROJECT" --quiet)
RELOAD_SEED=0
[ "${1:-}" = "--reload-seed" ] && RELOAD_SEED=1

cd "$(dirname "$0")/../.."
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Uncommitted changes. Commit them first: the VM runs what is in git." >&2; exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
echo ">> packaging $(git rev-parse --short HEAD)"
git archive --format=tar.gz -o "$WORK/app.tgz" HEAD
git rev-parse HEAD > "$WORK/commit"
echo "$RELOAD_SEED" > "$WORK/reload-seed"
# The seed comes from pg_dump 17; the VM runs PostgreSQL 16, which has no transaction_timeout.
gzcat seed/propclue_catalogue.sql.gz | grep -v '^SET transaction_timeout' | gzip > "$WORK/seed.sql.gz"
cp deploy/gcp/install-demo.sh deploy/gcp/propclue-demo.nginx.conf "$WORK/"

echo ">> copying to $VM"
gcloud compute ssh "$VM" "${G[@]}" --command='sudo rm -rf /tmp/pcdemo && mkdir -m 700 /tmp/pcdemo'
gcloud compute scp "$WORK"/* "$VM:/tmp/pcdemo/" "${G[@]}"
echo ">> installing"
gcloud compute ssh "$VM" "${G[@]}" --command='sudo bash /tmp/pcdemo/install-demo.sh'
