"""Exercise local file bytes through the real upload and review routes."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from api import asset_storage
from api.main import app
from tests import test_listing_review as fixtures


class LocalAssetTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.admin, self.buyer, self.other = self.fixture.clients
        self.folder = tempfile.TemporaryDirectory()
        self.mode = patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1", "PROPCLUE_ASSETS_BUCKET": "",
                                              "PROPCLUE_LOCAL_ASSETS_DIR": self.folder.name})
        self.mode.start()
        self.item = self.builder.post("/api/builder/listings", headers=fixtures.HEADERS, json={"data": self.fixture.data}).json()
        self.path = f"/api/builder/listings/{self.item['id']}/assets"

    def tearDown(self):
        self.mode.stop()
        self.folder.cleanup()
        self.fixture.tearDown()

    def upload(self):
        return self.builder.post(self.path, headers=fixtures.HEADERS, data={"kind": "RERA certificate"},
                                 files={"file": ("certificate.pdf", b"%PDF-1.4\nlocal test", "application/pdf")})

    def test_local_document_private_until_admin_approves(self):
        with patch.object(asset_storage, "client", side_effect=AssertionError("GCS must not be called")):
            response = self.upload()
            self.assertEqual(response.status_code, 200, response.text)
            asset = response.json()
            for client in (self.builder, self.admin):
                file = client.get(asset["url"])
                self.assertEqual(file.status_code, 200, file.text)
                self.assertEqual(file.content, b"%PDF-1.4\nlocal test")
                self.assertEqual(file.headers["cache-control"], "private, no-store")
            for client in (self.buyer, self.other):
                self.assertEqual(client.get(asset["url"]).status_code, 404)
            anonymous = TestClient(app)
            try:
                self.assertEqual(anonymous.get(asset["url"]).status_code, 404)
            finally:
                anonymous.close()
            sent = self.builder.put(f"/api/builder/listings/{self.item['id']}", headers=fixtures.HEADERS,
                json={"status": "Active", "data": {**self.item["data"], "documents": {"RERA certificate": asset["url"]}}})
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertEqual(self.buyer.get(asset["url"]).status_code, 404)
            self.assertEqual(self.fixture.decision(sent.json()["review"]["revision_id"]).status_code, 200)
            self.assertEqual(self.buyer.get(asset["url"]).content, b"%PDF-1.4\nlocal test")
            self.assertEqual(self.builder.delete(self.path + "/" + asset["id"], headers=fixtures.HEADERS).status_code, 409)

    def test_local_paths_cannot_escape_storage_and_uploads_never_overwrite(self):
        for name in ("../outside.pdf", self.folder.name + "/../outside.pdf"):
            with self.assertRaises(HTTPException):
                asset_storage.local_path(name)
        bucket = asset_storage.bucket_name()
        name = "listings/1/1/test"
        self.assertEqual(asset_storage.upload(bucket, name, b"first", "application/pdf"), "1")
        with self.assertRaises(FileExistsError):
            asset_storage.upload(bucket, name, b"second", "application/pdf")
        asset = SimpleNamespace(bucket=bucket, object_name=name)
        with asset_storage.open_reader(asset) as file:
            self.assertEqual(file.read(), b"first")
        asset_storage.delete(asset)
        asset_storage.delete(asset)

    def test_production_mode_does_not_allow_local_uploads(self):
        with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"}):
            with self.assertRaises(HTTPException) as error:
                asset_storage.bucket_name()
            self.assertEqual(error.exception.status_code, 503)
            with self.assertRaises(HTTPException):
                asset_storage.local_root()

    def test_unused_local_document_can_be_deleted(self):
        asset = self.upload().json()
        self.assertEqual(self.builder.delete(self.path + "/" + asset["id"], headers=fixtures.HEADERS).status_code, 200)
        self.assertEqual(self.builder.get(asset["url"]).status_code, 404)
