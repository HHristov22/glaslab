# Deploy GlasLab to Google Cloud Run

## Deploy or update the service

1. Create a dedicated Google Cloud project with billing enabled, or select the existing project for an update.
2. Select the same project in Cloud Shell and use **⋮ → Upload** to upload `glaslab-public-v0.1.0.zip`.
3. Run this command from the directory containing the archive.

```bash
dir=$(mktemp -d) && unzip -q glaslab-public-v0.1.0.zip -d "$dir" && bash "$dir/scripts/cloud-run.sh"
```

Check the project ID shown by the script and enter it to confirm. Wait for the script to verify the public URL, retrieve the voice list without a key, and generate a test recording. If a permissions error occurs immediately after the script creates the service accounts, wait a few minutes and run the command again.

## Resources and costs

The script deploys or updates the `glaslab` service in Belgium (`europe-west1`). It sets a maximum of one instance with 1 vCPU, 2 GiB of RAM, and one concurrent request. The service can scale to zero when idle, so the first request after a break may take longer.

The project owner pays for builds, storage, network traffic, and processing. Set up spending notifications under **Billing → Budgets & alerts**. Budget alerts do not cap spending.

## Public access

Anyone with the service URL can use the [API](api.md) without an account or API key. During an update, the script removes the `GLASLAB_API_KEYS` secret binding from the new revision. The secret itself remains in Secret Manager.

All users share a limit of 20 synthesis requests per minute per instance. The counter resets on restart. The application has no monthly quota.

Keep [batch job](api.md#batch-requests) URLs private. Anyone with a job URL can download or delete its results for up to 15 minutes after completion. A restart clears the results. Use `POST /v1/speech` to receive a recording directly.
