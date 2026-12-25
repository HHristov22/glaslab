#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="${1:-${GOOGLE_CLOUD_PROJECT:-}}"
if [[ -z "$project" ]]; then read -rp "Project ID: " project; fi
if ! [[ "$project" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]]; then
  echo "Невалиден Project ID." >&2
  exit 1
fi
export CLOUDSDK_CORE_PROJECT="$project"
region=europe-west1
gcloud projects describe "$project" --format='value(name,projectId)'
echo "GlasLab ще публикува публично API без ключ в $project ($region). Възможни са разходи."
read -rp "Въведи Project ID за потвърждение: " confirm
if [[ "$confirm" != "$project" ]]; then
  echo "Project ID не съвпада. Публикуването е отменено." >&2
  exit 1
fi
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com iam.googleapis.com
runtime="glaslab-runtime@$project.iam.gserviceaccount.com"
builder="glaslab-build@$project.iam.gserviceaccount.com"
for account in "$runtime" "$builder"; do
  gcloud iam service-accounts describe "$account" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "${account%%@*}"
done
# New service accounts can take time to appear in IAM.
retry_iam() {
  local delay
  for delay in 5 10 20 30; do
    "$@" && return 0
    sleep "$delay"
  done
  "$@"
}
retry_iam gcloud projects add-iam-policy-binding "$project" --member="serviceAccount:$builder" --role=roles/run.builder --condition=None --quiet >/dev/null
gcloud run deploy glaslab --source=. --region="$region" --quiet \
  --build-service-account="projects/$project/serviceAccounts/$builder" \
  --service-account="$runtime" --remove-secrets=GLASLAB_API_KEYS \
  --cpu=1 --memory=2Gi --concurrency=1 --min=0 --max=1 --timeout=300 \
  --cpu-throttling --no-cpu-boost --allow-unauthenticated
url=$(gcloud run services describe glaslab --region="$region" --format='value(status.url)')
[[ "$url" == https://*.run.app ]]
curl -fsS --retry 3 "$url/health" | python3 -c 'import json,sys; data=json.load(sys.stdin); assert data["status"]=="ok" and data["voices"]==6'
curl -fsS "$url/v1/voices" | python3 -c 'import json,sys; assert [v["id"] for v in json.load(sys.stdin)]==["yavor", "niki", "ivo", "lora", "vera", "siyana"]'
curl -fsS -H 'Content-Type: application/json' -d '{"voice":"ivo","text":"Здравей от Гласлаб!","format":"mp3"}' "$url/v1/speech" |
  python3 -c 'import sys; audio=sys.stdin.buffer.read(); assert len(audio)>1000 and audio.startswith((b"ID3",b"\xff"))'
printf '\nGlasLab API без ключ — %s\n' "$url"
