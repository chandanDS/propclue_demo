"""Local deferral must keep Phase J sign-in usable and remain isolated from deployment."""
from datetime import datetime, timedelta
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

import auth
import auth_security
import auth_sessions
from api import main
from tests import test_listing_review as fixtures

HEADERS = {"X-PropClue": "1"}
PASSWORD = "local-phase-j-password"


class T14DeferralTests(unittest.TestCase):
    def setUp(self):
        self.mode = patch.dict("os.environ", {"PROPCLUE_LOCAL_DEFER_T14": "1", "PROPCLUE_AUTH_SECRET": ""})
        self.mode.start()
        self.addCleanup(self.mode.stop)
        fixtures.ListingReviewTests.setUp(self)
        with self.factory() as session:
            session.add(auth.UserCredential(user_id=3, password_hash=auth.hash_password(PASSWORD)))
            session.commit()

    tearDown = fixtures.ListingReviewTests.tearDown

    def client(self, **kwargs):
        client = TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 12345), **kwargs)
        self.clients.append(client)
        return client

    def signin(self):
        client = self.client()
        response = client.post("/api/auth/signin", json={"email": "buyer@review.test", "password": PASSWORD}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return client, response

    def test_no_secret_required_and_14_day_session_without_refresh(self):
        with patch("api.deps.ensure_tables"), patch("threading.Thread"):
            main._warm()
        client, response = self.signin()
        self.assertTrue(any("Max-Age=1209600" in item for item in response.headers.get_list("set-cookie")))
        self.assertNotIn("pc_refresh", client.cookies)
        with self.factory() as session:
            row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == auth_security.digest(client.cookies.get("pc_session"))))
            self.assertGreater(row.expires_at, datetime.utcnow() + timedelta(days=13))
            self.assertEqual(list(session.scalars(select(auth_sessions.RefreshToken))), [])
        self.assertEqual(client.get("/api/me").json()["user"]["id"], 3)
        self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 401)

    def test_logout_only_ends_this_device(self):
        first, _ = self.signin()
        other, _ = self.signin()
        self.assertEqual(first.post("/api/auth/signout", headers=HEADERS).status_code, 200)
        self.assertIsNone(first.get("/api/me").json()["user"])
        self.assertEqual(other.get("/api/me").json()["user"]["id"], 3)

    def test_t14_limit_deferred_but_wrong_password_still_rejected(self):
        client = self.client()
        for _ in range(12):
            response = client.post("/api/auth/signin", json={"email": "buyer@review.test", "password": "wrong-password"}, headers=HEADERS)
            self.assertEqual(response.status_code, 400, response.text)
        self.assertIsNone(client.get("/api/me").json()["user"])
        with self.factory() as session:
            self.assertEqual(list(session.scalars(select(auth_security.AuthAttemptBucket))), [])

    def test_deferred_api_refuses_remote_hosts_and_remote_clients(self):
        local = self.client()
        self.assertEqual(local.get("/api/health").status_code, 200)
        self.assertEqual(local.get("/api/health", headers={"host": "demo.propclue.com"}).status_code, 403)
        remote = TestClient(main.app, base_url="http://localhost", client=("203.0.113.5", 12345))
        self.clients.append(remote)
        self.assertEqual(remote.get("/api/health").status_code, 403)
        with patch.dict("os.environ", {"PROPCLUE_LOCAL_DEFER_T14": "0"}):
            self.assertTrue(auth_security.t14_enabled())
            self.assertEqual(auth.session_lifetime(), timedelta(hours=1))
            with self.assertRaises(RuntimeError):
                main._warm()
