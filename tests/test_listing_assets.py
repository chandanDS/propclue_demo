"""Real HTTP/DB ownership and review integration; only the GCS boundary is mocked."""
import json
import struct
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import auth
from api import deps
from api.main import app
from api.models import ListingAsset
from database import User
from tests import test_listing_review
from tests.test_listing_review import HEADERS


class ListingAssetTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_listing_review.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, self.other = self.fixture.clients
        self.storage = Mock()
        self.storage.bucket_name.return_value = "test-private-bucket"
        self.storage.upload.return_value = "1234"
        self.storage.signed_url.return_value = "https://storage.googleapis.com/private/object?signature=test"
        self.patch = patch("api.listing_assets.asset_storage", self.storage)
        self.patch.start()
        self.item = self.builder.post("/api/builder/listings", json={"data": self.fixture.data}, headers=HEADERS).json()
        self.path = f"/api/builder/listings/{self.item['id']}/assets"

    def tearDown(self):
        self.patch.stop()
        self.fixture.tearDown()

    def upload(self, kind="brochure", content=b"%PDF-1.4\ntest", filename="brochure.pdf", client=None, path=None):
        return (client or self.builder).post(path or self.path, data={"kind": kind},
            files={"file": (filename, content, "application/octet-stream")}, headers=HEADERS)

    def save(self, data, submit=False):
        return self.builder.put(f"/api/builder/listings/{self.item['id']}",
            json={"data": data, "status": "Active" if submit else "Draft"}, headers=HEADERS)

    def test_upload_persists_metadata_and_private_access(self):
        uploaded = self.upload(filename="C:\\fakepath\\brochure.pdf")
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        asset = uploaded.json()
        self.assertEqual(asset["name"], "brochure.pdf")
        self.assertEqual(self.storage.upload.call_args.args[3], "application/pdf")
        self.assertEqual(self.builder.get(self.path).json()["items"], [asset])
        with self.fixture.factory() as session:
            row = session.get(ListingAsset, asset["id"])
            self.assertEqual(row.generation, "1234")
            self.assertEqual(row.owner_id, 1)
            self.assertEqual(row.listing_id, self.item["id"])
        for client in (self.builder, self.staff):
            response = client.get(asset["url"], follow_redirects=False)
            self.assertEqual(response.status_code, 307)
            self.assertEqual(response.headers["cache-control"], "private, no-store")
        for client in (self.other, self.buyer):
            self.assertEqual(client.get(asset["url"]).status_code, 404)
        anonymous = TestClient(app)
        try:
            self.assertEqual(anonymous.get(asset["url"]).status_code, 404)
        finally:
            anonymous.close()

    def test_ownership_blocks_upload_delete_and_cross_listing_attachment(self):
        for client, status in ((self.other, 404), (self.staff, 403), (self.buyer, 403)):
            self.assertEqual(self.upload(client=client).status_code, status)
        self.storage.upload.assert_not_called()
        with self.fixture.factory() as session:
            sibling = User(role="builder", name="Sibling", email="sibling@assets.test", builder_id=self.fixture.builder_id)
            session.add(sibling); session.commit()
            client = TestClient(app)
            client.cookies.set(deps.COOKIE, auth.start_session(session, sibling, "test"))
            self.fixture.clients.append(client)
        self.assertEqual(self.upload(client=client).status_code, 404)
        asset = self.upload().json()
        for blocked, status in ((self.other, 404), (self.staff, 403), (client, 404)):
            self.assertEqual(blocked.delete(self.path + "/" + asset["id"], headers=HEADERS).status_code, status)
        self.storage.delete.assert_not_called()
        second = self.builder.post("/api/builder/listings", json={"data": self.fixture.data}, headers=HEADERS).json()
        forged = {**second["data"], "brochure": [asset["url"]]}
        self.assertEqual(self.builder.put(f"/api/builder/listings/{second['id']}", json={"data": forged}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.upload(path="/api/builder/listing-documents").status_code, 422)

    def test_file_type_size_and_model_checks_before_storage(self):
        for filename, content, kind in [("fake.pdf", b"<script>bad</script>", "brochure"),
            ("photo.png", b"%PDF-test", "photos"), ("bad.svg", b"<svg/>", "photos"),
            ("empty.pdf", b"", "brochure"), ("a.pdf", b"%PDF-" + b"x" * (25 * 1024 * 1024), "brochure"),
            ("model.glb", b"glTFjunk", "model_3d"), ("model.obj", b"v 0 0 0", "model_3d")]:
            with self.subTest(filename=filename, kind=kind):
                self.assertEqual(self.upload(kind, content, filename).status_code, 400)
        self.storage.upload.assert_not_called()
        exact_limit = b"%PDF-" + b"x" * (25 * 1024 * 1024 - 5)
        self.assertEqual(self.upload(content=exact_limit).status_code, 200)
        def glb(metadata):
            chunk = json.dumps(metadata).encode()
            chunk += b" " * (-len(chunk) % 4)
            return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(chunk), len(chunk), b"JSON") + chunk
        self.assertEqual(self.upload("model_3d", glb({"asset": {"version": "2.0"}}), "m.glb").status_code, 200)
        external = glb({"asset": {"version": "2.0"}, "buffers": [{"uri": "https://evil.test/model.bin"}]})
        self.assertEqual(self.upload("model_3d", external, "m.glb").status_code, 400)

    def test_approved_media_keeps_old_version_and_protects_delete(self):
        brochure = self.upload().json()
        document = self.upload("RERA certificate", filename="rera.pdf").json()
        data = {**self.item["data"], "brochure": [brochure["url"]], "documents": {"RERA certificate": document["url"]}}
        sent = self.save(data, True)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(self.builder.delete(self.path + "/" + brochure["id"], headers=HEADERS).status_code, 409)
        self.assertEqual(self.fixture.decision(sent.json()["review"]["revision_id"]).status_code, 200)
        public = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual(public["media"]["brochure"], [brochure["url"]])
        self.assertEqual(self.buyer.get(brochure["url"], follow_redirects=False).status_code, 307)
        changed = {**data, "brochure": []}
        sent = self.save(changed, True)
        self.assertEqual(self.builder.delete(self.path + "/" + brochure["id"], headers=HEADERS).status_code, 409)
        self.fixture.decision(sent.json()["review"]["revision_id"])
        self.assertEqual(self.buyer.get(brochure["url"]).status_code, 404)
        self.assertEqual(self.builder.delete(self.path + "/" + brochure["id"], headers=HEADERS).status_code, 200)
        self.assertEqual(self.builder.get(brochure["url"]).status_code, 404)

    def test_delete_draft_file_and_storage_failures(self):
        asset = self.upload().json()
        self.save({**self.item["data"], "brochure": [asset["url"]]})
        self.storage.delete.side_effect = RuntimeError("unavailable")
        self.assertEqual(self.builder.delete(self.path + "/" + asset["id"], headers=HEADERS).status_code, 503)
        self.storage.delete.side_effect = None
        self.assertEqual(self.builder.delete(self.path + "/" + asset["id"], headers=HEADERS).status_code, 200)
        self.assertEqual(self.builder.get(self.path).json()["items"], [])

        self.storage.upload.side_effect = RuntimeError("unavailable")
        self.assertEqual(self.upload().status_code, 503)
        self.assertEqual(self.builder.get(self.path).json()["items"], [])

    def test_uploaded_photo_is_used_only_after_approval(self):
        from io import BytesIO
        from PIL import Image
        image = BytesIO()
        Image.new("RGB", (4, 4)).save(image, format="PNG")
        response = self.upload("photos", image.getvalue(), "photo.png")
        self.assertEqual(response.status_code, 200, response.text)
        photo = response.json()
        cert = self.upload("RERA certificate", filename="rera.pdf").json()
        sent = self.save({**self.item["data"], "photos": [photo["url"]],
            "documents": {"RERA certificate": cert["url"]}}, True)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(self.fixture.decision(sent.json()["review"]["revision_id"]).status_code, 200)
        listing = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual(listing["photos"][0]["url"], photo["url"])
        self.assertFalse(listing["representative_photos"])
        self.assertEqual(self.upload("photos", b"\x89PNG\r\n\x1a\njunk", "bad.png").status_code, 400)

    def test_lost_claim_blocks_further_file_mutations(self):
        from api.models import BuilderProjectAssignment
        from sqlalchemy import delete
        linked = self.fixture.create(linked=True)
        path = f"/api/builder/listings/{linked['id']}/assets"
        asset = self.upload(path=path).json()
        with self.fixture.factory() as session:
            session.execute(delete(BuilderProjectAssignment))
            session.commit()
        self.assertEqual(self.upload(path=path).status_code, 404)
        self.assertEqual(self.builder.get(asset["url"]).status_code, 404)
        self.assertEqual(self.builder.delete(path + "/" + asset["id"], headers=HEADERS).status_code, 404)

    def test_gltf_support_rejects_sidecars_and_external_resources(self):
        good = {"asset": {"version": "2.0"}, "buffers": [{"uri": "data:application/octet-stream;base64,AAAA", "byteLength": 3}]}
        response = self.upload("model_3d", json.dumps(good).encode(), "project.gltf")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["content_type"], "model/gltf+json")
        for bad in ([], {"asset": {"version": "1.0"}},
            {"asset": {"version": "2.0"}, "buffers": [{"uri": "geometry.bin"}]},
            {"asset": {"version": "2.0"}, "images": [{"uri": "https://other.test/image.png"}]},
            {"asset": {"version": "2.0"}, "extensions": {"x": {"uri": "file:///local.png"}}}):
            with self.subTest(bad=bad):
                self.assertEqual(self.upload("model_3d", json.dumps(bad).encode(), "project.gltf").status_code, 400)

    def test_t91_plans_models_and_private_preview_use_approved_revision(self):
        from io import BytesIO
        model_bytes = json.dumps({"asset": {"version": "2.0"}}).encode()
        model = self.upload("model_3d", model_bytes, "building.gltf").json()
        plan = self.upload("floor_plans", b"%PDF-1.4\nplan", "unit-plan.pdf").json()
        cert = self.upload("RERA certificate", filename="rera.pdf").json()
        preview = model["url"] + "/content"
        self.assertEqual(self.buyer.get(preview).status_code, 404)
        self.storage.open_reader.assert_not_called()
        reader = BytesIO(model_bytes)
        self.storage.open_reader.return_value = reader
        own = self.builder.get(preview)
        self.assertEqual(own.status_code, 200, own.text)
        self.assertEqual(own.content, model_bytes)
        self.assertTrue(reader.closed)
        data = {**self.item["data"], "model_3d": [model["url"]], "floor_plans": [plan["url"]],
                "documents": {"RERA certificate": cert["url"]}}
        sent = self.save(data, True).json()
        self.fixture.decision(sent["review"]["revision_id"])
        detail = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual(detail["media"]["model_3d"], [model["url"]])
        self.assertEqual(detail["media_files"]["floor_plans"], [{"url": plan["url"], "name": "unit-plan.pdf", "content_type": "application/pdf"}])
        self.assertEqual(detail["media_files"]["model_3d"][0]["name"], "building.gltf")
        self.storage.open_reader.return_value = BytesIO(model_bytes)
        response = self.buyer.get(preview)
        self.assertEqual(response.content, model_bytes)
        self.assertEqual(response.headers["content-type"], "model/gltf+json")
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.storage.open_reader.return_value = BytesIO(b"%PDF-1.4\nplan")
        response = self.buyer.get(plan["url"] + "/content")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        replacement = self.upload("model_3d", model_bytes, "replacement.gltf").json()
        changed = self.save({**data, "model_3d": [replacement["url"]], "floor_plans": []}, True).json()
        detail = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual(detail["media"]["model_3d"], [model["url"]])
        self.assertEqual(detail["media"]["floor_plans"], [plan["url"]])
        self.assertEqual(self.buyer.get(replacement["url"] + "/content").status_code, 404)
        self.fixture.decision(changed["review"]["revision_id"])
        self.assertEqual(self.buyer.get(preview).status_code, 404)
        detail = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual(detail["media"]["model_3d"], [replacement["url"]])
        self.assertEqual(detail["media_files"]["floor_plans"], [])
        self.builder.patch(f"/api/builder/listings/{self.item['id']}/live", json={"live": False}, headers=HEADERS)
        self.assertEqual(self.buyer.get(replacement["url"] + "/content").status_code, 404)

    def test_t91_all_uploaded_photos_reach_carousel_and_card_strip(self):
        from io import BytesIO
        from PIL import Image
        image = BytesIO()
        Image.new("RGB", (4, 4)).save(image, format="PNG")
        photos = [self.upload("photos", image.getvalue(), f"photo-{i}.png").json()["url"] for i in range(8)]
        cert = self.upload("RERA certificate", filename="rera.pdf").json()
        sent = self.save({**self.item["data"], "photos": photos, "documents": {"RERA certificate": cert["url"]}}, True).json()
        self.fixture.decision(sent["review"]["revision_id"])
        detail = self.buyer.get(f"/api/listings/{-self.item['id']}").json()
        self.assertEqual([p["url"] for p in detail["photos"]], photos)
        cards = self.buyer.get("/api/catalogue").json()["items"]
        card = next(p for p in cards if p["id"] == -self.item["id"])
        self.assertEqual([p["thumb"] for p in card["photos"]], photos[:6])
        self.assertEqual(card["photo_count"], 8)
        self.assertFalse(card["representative_photos"])

    def test_preview_storage_failure_is_retryable(self):
        model = self.upload("model_3d", b'{"asset":{"version":"2.0"}}', "model.gltf").json()
        self.storage.open_reader.side_effect = RuntimeError("unavailable")
        self.assertEqual(self.builder.get(model["url"] + "/content").status_code, 503)


class GCSAdapterTests(unittest.TestCase):
    def test_vm_credentials_use_iam_signing_without_a_key_file(self):
        from api import asset_storage
        from types import SimpleNamespace
        credentials = SimpleNamespace(token="test-token", service_account_email="vm@test.iam.gserviceaccount.com", refresh=Mock())
        client = Mock()
        client._credentials = credentials
        blob = client.bucket.return_value.blob.return_value
        asset = SimpleNamespace(bucket="private", object_name="key", generation="12", kind="brochure", filename="a.pdf", content_type="application/pdf")
        with patch.object(asset_storage, "client", return_value=client), patch.dict("os.environ", {"PROPCLUE_ASSETS_SIGNER_EMAIL": ""}):
            asset_storage.signed_url(asset)
        credentials.refresh.assert_called_once()
        self.assertEqual(blob.generate_signed_url.call_args.kwargs["service_account_email"], credentials.service_account_email)
        self.assertEqual(blob.generate_signed_url.call_args.kwargs["access_token"], "test-token")

    def test_generation_preconditions_and_signed_url_expiry(self):
        from api import asset_storage
        from datetime import timedelta
        client = Mock()
        blob = client.bucket.return_value.blob.return_value
        blob.generation = 12
        asset = Mock(bucket="private", object_name="listings/1/1/test", generation="12", kind="photos", filename="a.png", content_type="image/png")
        client._credentials.sign_bytes = Mock()
        with patch.object(asset_storage, "client", return_value=client):
            self.assertEqual(asset_storage.upload("private", "key", b"bytes", "image/png"), "12")
            self.assertEqual(blob.upload_from_string.call_args.kwargs["if_generation_match"], 0)
            asset_storage.signed_url(asset)
            args = blob.generate_signed_url.call_args.kwargs
            self.assertEqual(args["expiration"], timedelta(minutes=5))
            self.assertEqual(args["generation"], "12")
            asset_storage.delete(asset)
            self.assertEqual(blob.delete.call_args.kwargs["if_generation_match"], 12)
            asset_storage.open_reader(asset)
            self.assertEqual(blob.open.call_args.kwargs["if_generation_match"], 12)

    def test_unconfigured_bucket_has_actionable_error(self):
        from api import asset_storage
        from fastapi import HTTPException
        with patch.dict("os.environ", {"PROPCLUE_ASSETS_BUCKET": "", "PROPCLUE_DEMO_MODE": "0"}):
            with self.assertRaises(HTTPException) as exc:
                asset_storage.bucket_name()
            self.assertEqual(exc.exception.status_code, 503)
