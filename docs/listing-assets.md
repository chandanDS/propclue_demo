# Private listing uploads (React + Python)

Implemented locally. No GCP resources have been created or changed; deployment requires a cloud administrator with credentials.

The React listing editor now uploads to a listing file library. Save a new draft before uploading. Each file is stored once, can be reused after reopening the editor, and can be selected or removed from the draft. Save the selections, then submit for staff review. Photos replace catalogue photos only after approval. All approved floor plans, brochures, documents and models have download links on the buyer project page. T91 also renders uploaded photos in the card strip and full carousel, image/PDF floor plans in Details, and the builder model in the 3D view. There is no sample-model fallback.

## Storage and access

- Private GCS objects; only metadata is stored in `listing_assets` in the application database. Existing database-backed documents remain readable; new documents use GCS.
- Stable `/api/listing-assets/{uuid}` references are saved in draft/revision JSON, never expiring signed URLs. The API checks access before redirecting to a generation-pinned V4 signed GET URL valid for five minutes. Treat those URLs as temporary bearer links; an issued link remains valid until expiry even if listing visibility changes.
- Upload/delete require an authenticated builder, ownership of the exact portfolio listing, and a confirmed catalogue claim when applicable. Sharing the same builder company is insufficient. Administrators can read review files but cannot upload or delete through these endpoints.
- Owners and staff can read draft files. Buyers and anonymous visitors can read only files referenced by the currently visible approved version. An unpublished replacement is private.
- Deletion is blocked while an asset is referenced by the latest approved revision (even hidden) or a pending review. Remove it from the draft, submit and approve the replacement, then delete the old object. Draft-only deletion also removes its stored draft reference. GCS failures leave metadata intact so the delete can be retried.
- Random object names are scoped to listing/account, with trusted MIME types. Uploads use create-only generation preconditions; deletes and signed reads use the recorded generation. SDK checksum verification is enabled by default.
- 25 MB means 25 MiB (26,214,400 bytes), checked against actual file bytes. Images are also decoded and verified (at most 40 million pixels). Empty files, wrong extensions/content signatures, SVG, executables and unsupported categories are rejected. Photos: JPEG/PNG/WebP; plans and documents: those images or PDF; brochures: PDF. Models: GLB or self-contained glTF 2.0, with embedded buffers/textures and external resource URLs rejected. Export OBJ/FBX/USDZ or multi-file glTF packages to GLB before uploading. This is type/size validation, not malware scanning.
- The nginx configuration already limits request bodies to 26 MiB for multipart overhead. Keep that limit for any alternate reverse proxy. The API reads at most 25 MiB plus one byte from the spooled upload; do not expose an unlimited multipart endpoint directly to the internet.

## Deployment administrator setup

1. Choose a dedicated bucket and the service account attached to the API VM. Run `deploy/gcp/configure-assets.sh` from an authenticated shell:

   ```bash
   PROJECT=your-project BUCKET=your-private-bucket \
   VM_SERVICE_ACCOUNT=api-vm@your-project.iam.gserviceaccount.com \
   bash deploy/gcp/configure-assets.sh
   ```

   This creates/configures uniform bucket access, enforced public access prevention and seven-day soft delete. It grants object access on that bucket and self-signing permission on the service account. Do not add `allUsers` or `allAuthenticatedUsers`. Use a dedicated bucket: enabling these protections on a bucket serving a public website would change that website's access.

2. Ensure the VM uses that service account with the `cloud-platform` OAuth scope. If its access scope is narrower, the cloud administrator must update the VM scope. Enable the IAM Credentials API (the script does this). The API uses Application Default Credentials; no key file is required on GCE.

3. Create `/etc/propclue-demo/assets.env` on the VM:

   ```dotenv
   PROPCLUE_ASSETS_BUCKET=your-private-bucket
   PROPCLUE_ASSETS_SIGNER_EMAIL=api-vm@your-project.iam.gserviceaccount.com
   ```

   Set owner `root:propclue-demo` and mode `640`. The deployment service loads this optional file after `app.env`; it survives redeploys. Restart `propclue-demo-api` after setting it. Install the updated requirements and deploy the updated API and web build together. `init_db` creates the new metadata table at API startup; existing listing tables are unchanged.

4. Smoke test: owning builder uploads a small PDF and image; reopening the editor shows both. Another builder cannot upload/read/delete them. Staff can open them during review. Buyers cannot access them before approval, can after approval, and cannot access replacement files while pending. Confirm an unsigned object URL returns access denied. Remove an unused draft file and verify its deletion. Keep database backups and bucket soft delete; do not configure age-based lifecycle deletion for referenced objects.

## Local development without credentials

The rest of the app runs normally. Uploading a valid file returns a clear storage-not-configured message when `PROPCLUE_ASSETS_BUCKET` is absent. No bytes are silently saved to temporary local storage as a replacement for GCS. UI and security integration tests mock only the GCS adapter and use an isolated SQLite database:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest tests.test_listing_assets tests.test_listing_review tests.test_buyer_listing_overlay tests.test_buyer_controls tests.test_project_claims
cd web
npm run build
```

For an authorized developer who later receives cloud access, use ADC with an impersonated service account or provide a signer email for IAM signing. Keep credentials outside the repository and never put them in React/Vite environment variables.

GCS references: [signed URLs](https://docs.cloud.google.com/storage/docs/access-control/signed-urls), [public access prevention](https://docs.cloud.google.com/storage/docs/public-access-prevention).

## T91 model and plan previews

The browser loads models and inline floor plans through the same-origin `/api/listing-assets/{id}/content` endpoint. The API checks current publication/ownership access and streams the recorded GCS generation. This avoids public bucket access and GCS CORS configuration. The local model-viewer bundle supports orbit/pinch/zoom, multiple uploaded models and retry/download when a model cannot load. Draco, Basis and Meshopt decoder files are copied from the locked npm dependencies during `npm run dev` / `npm run build` and served by the app. Buyers continue seeing the last approved media until a replacement is approved. No cloud credentials were used for local validation.
