"""Private GCS objects. No credentials, public ACLs or filesystem fallback."""
import os
from datetime import timedelta
from urllib.parse import quote

from fastapi import HTTPException


def bucket_name():
    value = os.getenv("PROPCLUE_ASSETS_BUCKET", "").strip()
    if not value:
        raise HTTPException(503, "File storage is not configured. Ask the deployment administrator to connect the GCS bucket.")
    return value


def client():
    from google.cloud import storage
    return storage.Client()


def upload(bucket, name, content, mime):
    blob = client().bucket(bucket).blob(name)
    blob.cache_control = "private, no-store"
    blob.upload_from_string(content, content_type=mime, if_generation_match=0, timeout=60)
    return str(blob.generation)


def delete(asset):
    from google.api_core.exceptions import NotFound
    try:
        client().bucket(asset.bucket).blob(asset.object_name, generation=int(asset.generation)).delete(
            if_generation_match=int(asset.generation), timeout=30)
    except NotFound:
        pass  # A retried delete after an interrupted database commit is safe.


def open_reader(asset):
    return client().bucket(asset.bucket).blob(asset.object_name, generation=int(asset.generation)).open(
        "rb", chunk_size=1024 * 1024, timeout=30, if_generation_match=int(asset.generation))


def signed_url(asset):
    storage = client()
    blob = storage.bucket(asset.bucket).blob(asset.object_name, generation=int(asset.generation))
    kwargs = {}
    credentials = storage._credentials
    # Attached VM credentials sign through IAM signBlob; local ADC can use an
    # impersonated signer email. Service-account files also work without this.
    email = os.getenv("PROPCLUE_ASSETS_SIGNER_EMAIL") or getattr(credentials, "service_account_email", None)
    if not hasattr(credentials, "sign_bytes"):
        from google.auth.transport.requests import Request
        credentials.refresh(Request())
        email = os.getenv("PROPCLUE_ASSETS_SIGNER_EMAIL") or getattr(credentials, "service_account_email", email)
        if not email or email == "default":
            raise HTTPException(503, "File URL signing is not configured. Set the storage signer service account.")
        kwargs = {"service_account_email": email, "access_token": credentials.token}
    # Only validated raster photos render inline. Everything else downloads.
    disposition = "inline" if asset.kind == "photos" else "attachment"
    return blob.generate_signed_url(version="v4", expiration=timedelta(minutes=5), method="GET",
        generation=asset.generation, response_type=asset.content_type,
        response_disposition=f"{disposition}; filename*=UTF-8''{quote(asset.filename, safe='')}", **kwargs)
