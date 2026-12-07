"""Listing-bound upload authorization, content checks and signed asset delivery."""
import json
import logging
import struct
import uuid
from io import BytesIO
from pathlib import PureWindowsPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import select

from portfolio_editor import DOCUMENTS, PortfolioListing
from . import asset_storage, listing_review
from .asset_storage import LOCAL_BUCKET
from .builder_common import the_builder
from .deps import db, optional_user, role
from .models import ListingAsset, ListingPublication, ListingRevision

router = APIRouter()
PREFIX = "/api/listing-assets/"
MEDIA = ("photos", "floor_plans", "brochure", "model_3d")
MAX_SIZE = 25 * 1024 * 1024
log = logging.getLogger(__name__)


def validate_file(filename, content, kind):
    ext = PureWindowsPath(filename).suffix.lower()
    mime = None
    if ext in (".jpg", ".jpeg") and content.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif ext == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif ext == ".webp" and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        mime = "image/webp"
    elif ext == ".pdf" and content.startswith(b"%PDF-"):
        mime = "application/pdf"
    if kind == "model_3d":
        # GLB packages geometry/textures in one object, avoiding missing sidecars
        # and external-resource requests from uploaded models.
        try:
            if ext == ".gltf":
                metadata = json.loads(content)
                validate_model_json(metadata)
                return "model/gltf+json"
            magic, version, size = struct.unpack("<4sII", content[:12])
            chunk_size, chunk_type = struct.unpack("<I4s", content[12:20])
            metadata = json.loads(content[20:20 + chunk_size])
            if ext != ".glb" or magic != b"glTF" or version != 2 or size != len(content) or chunk_type != b"JSON":
                raise ValueError()
            chunks = 12
            while chunks < len(content):
                length, _ = struct.unpack("<I4s", content[chunks:chunks + 8])
                if length % 4 or chunks + 8 + length > len(content):
                    raise ValueError()
                chunks += 8 + length
            if chunks != len(content) or metadata.get("asset", {}).get("version") != "2.0":
                raise ValueError()
            validate_model_json(metadata)
            return "model/gltf-binary"
        except (ValueError, TypeError, AttributeError, struct.error, UnicodeError, RecursionError):
            raise HTTPException(400, "Upload a valid GLB or self-contained glTF 2.0 model with embedded textures and buffers. External files are not supported.")
    allowed = (mime and (kind != "photos" or mime.startswith("image/"))
               and (kind != "brochure" or mime == "application/pdf"))
    if not allowed:
        raise HTTPException(400, "Use JPEG, PNG or WebP photos; PDF or images for plans/documents; PDF brochures; GLB models. The file contents must match its extension.")
    if mime.startswith("image/"):
        from PIL import Image, UnidentifiedImageError
        try:
            with Image.open(BytesIO(content)) as image:
                if image.width * image.height > 40_000_000:
                    raise ValueError("Image is too large to decode")
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(400, "Upload an intact JPEG, PNG or WebP image with at most 40 million pixels.")
    return mime


def validate_model_json(metadata):
    if metadata.get("asset", {}).get("version") != "2.0":
        raise ValueError()
    def visit(value, depth=0):
        if depth > 100:
            raise ValueError()
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "uri" and (not isinstance(child, str) or not child.startswith((
                        "data:application/octet-stream;base64,", "data:application/gltf-buffer;base64,",
                        "data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,"))):
                    raise ValueError()
                visit(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                visit(child, depth + 1)
    visit(metadata)


def metadata(asset):
    return {"id": asset.id, "name": asset.filename, "url": PREFIX + asset.id,
            "kind": asset.kind, "size": asset.size, "content_type": asset.content_type}


def owned(session, user, listing_id):
    if user.role != "builder":
        raise HTTPException(403, "Only the builder who owns the listing can change its files.")
    from .builder_work import _own_listing
    builder = the_builder(session, user, None)
    return _own_listing(session, builder, listing_id)


def refs(data):
    return set((data.get("documents") or {}).values()) | {
        url for key in MEDIA for url in (data.get(key) or [])}


def validate_refs(session, data, listing_id, owner_id):
    if not isinstance(data.get("documents") or {}, dict):
        raise HTTPException(400, "Choose a document file for each document type.")
    for kind in MEDIA:
        urls = data.get(kind) or []
        if not isinstance(urls, list) or len(urls) > 100:
            raise HTTPException(400, "Choose up to 100 uploaded files per media category.")
        for url in urls:
            asset = session.get(ListingAsset, url.removeprefix(PREFIX)) if isinstance(url, str) and url.startswith(PREFIX) else None
            if not asset or asset.listing_id != listing_id or asset.owner_id != owner_id or asset.kind != kind:
                raise HTTPException(400, "Choose files uploaded to this listing by your account.")
    for kind, url in (data.get("documents") or {}).items():
        if isinstance(url, str) and url.startswith(PREFIX):
            asset = session.get(ListingAsset, url.removeprefix(PREFIX))
            if not asset or asset.listing_id != listing_id or asset.owner_id != owner_id or asset.kind != kind:
                raise HTTPException(400, "Choose documents uploaded to this listing by your account.")


@router.get("/builder/listings/{listing_id}/assets")
def assets(listing_id: int, user=Depends(role("builder")), session=Depends(db)):
    owned(session, user, listing_id)
    return {"items": [metadata(a) for a in session.scalars(select(ListingAsset).where(
        ListingAsset.listing_id == listing_id, ListingAsset.owner_id == user.id).order_by(ListingAsset.created_at))]}


@router.post("/builder/listings/{listing_id}/assets")
def upload(listing_id: int, kind: str = Form(...), file: UploadFile = File(...),
           user=Depends(role("builder")), session=Depends(db)):
    owned(session, user, listing_id)  # Authorize before reading bytes or calling storage.
    if kind not in (*MEDIA, *DOCUMENTS):
        raise HTTPException(400, "Choose a supported file category.")
    try:
        content = file.file.read(MAX_SIZE + 1)
    finally:
        file.file.close()
    if not content or len(content) > MAX_SIZE:
        raise HTTPException(400, "Upload a non-empty file up to 25 MB.")
    filename = PureWindowsPath(file.filename or "file").name[:200]
    mime = validate_file(filename, content, kind)
    bucket = asset_storage.bucket_name()
    asset_id = str(uuid.uuid4())
    object_name = f"listings/{listing_id}/{user.id}/{asset_id}"
    try:
        generation = asset_storage.upload(bucket, object_name, content, mime)
    except Exception:
        log.exception("GCS asset upload failed")
        raise HTTPException(503, "File storage is unavailable. Your file was not attached; try again later.")
    asset = ListingAsset(id=asset_id, listing_id=listing_id, owner_id=user.id, kind=kind,
        filename=filename, content_type=mime, size=len(content), bucket=bucket,
        object_name=object_name, generation=generation)
    try:
        session.add(asset)
        session.commit()
    except Exception:
        session.rollback()
        try:
            asset_storage.delete(asset)
        except Exception:
            log.exception("Failed to clean up uncommitted asset %s", asset_id)
        raise
    return metadata(asset)


@router.delete("/builder/listings/{listing_id}/assets/{asset_id}")
def delete(listing_id: int, asset_id: str, user=Depends(role("builder")), session=Depends(db)):
    item = owned(session, user, listing_id)
    asset = session.get(ListingAsset, asset_id)
    if not asset or asset.listing_id != listing_id or asset.owner_id != user.id:
        raise HTTPException(404, "File not found.")
    url = PREFIX + asset.id
    protected = set(session.scalars(select(ListingPublication.approved_revision_id).where(
        ListingPublication.approved_revision_id.is_not(None))))
    for revision in session.scalars(select(ListingRevision).where(ListingRevision.listing_id == listing_id)):
        if (revision.id in protected or revision.status == "pending") and url in refs(json.loads(revision.data_json)):
            raise HTTPException(409, "This file is used by an approved listing or pending review. Remove it from the draft and have that change reviewed before deleting it.")
    try:
        asset_storage.delete(asset)
    except Exception:
        log.exception("GCS asset deletion failed")
        raise HTTPException(503, "File storage is unavailable. Try deleting the file again later.")
    data = json.loads(item.data_json)
    for key in MEDIA:
        data[key] = [u for u in data.get(key, []) if u != url]
    data["documents"] = {k: v for k, v in (data.get("documents") or {}).items() if v != url}
    session.delete(asset)
    listing_review.save_draft(session, item, data, False, user)
    return {"deleted": True}


def readable(asset_id, user, session):
    asset = session.get(ListingAsset, asset_id)
    if not asset:
        raise HTTPException(404, "File not found.")
    allowed = bool(user and user.role == "admin")
    if user and user.role == "builder" and asset.owner_id == user.id:
        try:
            owned(session, user, asset.listing_id)
            allowed = True
        except HTTPException:
            pass
    if not allowed:
        allowed = any(p["visible"] and p["data"] and PREFIX + asset.id in refs(p["data"])
                      for p in listing_review.public_rows())
    if not allowed:
        raise HTTPException(404, "File not found.")
    return asset


@router.get("/listing-assets/{asset_id}")
def download(asset_id: str, user=Depends(optional_user), session=Depends(db)):
    asset = readable(asset_id, user, session)
    if asset.bucket == LOCAL_BUCKET:
        path = asset_storage.local_path(asset.object_name)
        if not path.is_file():
            raise HTTPException(404, "File not found.")
        return FileResponse(path, media_type=asset.content_type, filename=asset.filename,
            content_disposition_type="inline" if asset.kind == "photos" else "attachment",
            headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})
    try:
        url = asset_storage.signed_url(asset)
    except HTTPException:
        raise
    except Exception:
        log.exception("GCS asset URL signing failed")
        raise HTTPException(503, "File storage is unavailable. Try opening the file again later.")
    return RedirectResponse(url, status_code=307, headers={"Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})


@router.get("/listing-assets/{asset_id}/content")
def model_content(asset_id: str, user=Depends(optional_user), session=Depends(db)):
    """Same-origin model/plan previews; no GCS CORS or public bucket needed."""
    from fastapi.responses import StreamingResponse
    asset = readable(asset_id, user, session)
    if asset.kind not in ("model_3d", "floor_plans"):
        raise HTTPException(404, "Preview not found.")
    stream = None
    try:
        stream = asset_storage.open_reader(asset)
        first = stream.read(1024 * 1024)
    except Exception:
        if stream:
            stream.close()
        raise HTTPException(503, "The file preview is unavailable right now. Try again later.")
    def chunks():
        try:
            yield first
            while chunk := stream.read(1024 * 1024):
                yield chunk
        finally:
            stream.close()
    return StreamingResponse(chunks(), media_type=asset.content_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
