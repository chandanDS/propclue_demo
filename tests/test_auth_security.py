"""T14 isolated API/session and concurrency regressions; no real provider or account writes."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
import auth
import auth_sessions
import auth_security
from api import deps, main
from database import User
from search_history import RecentSearch
from tests import test_listing_review as fixtures

HEADERS = {"X-PropClue": "1"}
PASSWORD = "T14-correct-password"


class AuthSecurityTests(unittest.TestCase):
    setUp = fixtures.ListingReviewTests.setUp
    tearDown = fixtures.ListingReviewTests.tearDown

    def credentials(self):
        with self.factory() as session:
            if not session.get(auth.UserCredential, 3):
                session.add(auth.UserCredential(user_id=3, password_hash=auth.hash_password(PASSWORD)))
                session.commit()

    def client(self, cookies=None):
        client = TestClient(main.app, base_url="https://testserver", cookies=cookies or {})
        self.clients.append(client)
        return client

    def signin(self, keep=True):
        self.credentials()
        client = self.client()
        response = client.post("/api/auth/signin", json={"email": "buyer@review.test", "password": PASSWORD, "keep": keep}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return client, response

    def test_missing_secret_stops_startup_before_database_work(self):
        with patch.dict("os.environ", {"PROPCLUE_AUTH_SECRET": ""}), patch("api.deps.ensure_tables") as setup:
            with self.assertRaisesRegex(RuntimeError, "PROPCLUE_AUTH_SECRET"):
                with TestClient(main.app):
                    pass
            setup.assert_not_called()
        with patch.dict("os.environ", {"PROPCLUE_AUTH_SECRET": "too-short"}):
            with self.assertRaises(RuntimeError): auth_security.signing_secret()

    def test_no_generated_secret_fallback(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(auth_security, "local_secret", return_value=""):
            with self.assertRaises(RuntimeError): auth_security.signing_secret()

    def test_password_is_checked_and_unknown_signin_never_creates_account(self):
        self.credentials()
        client = self.client()
        for email, password in [("buyer@review.test", "wrong-password"), ("unknown@review.test", PASSWORD)]:
            response = client.post("/api/auth/signin", json={"email": email, "password": password}, headers=HEADERS)
            self.assertEqual(response.status_code, 400)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count(User.id))), 4)

    def test_access_cookie_one_hour_and_refresh_is_separate_and_httponly(self):
        client, response = self.signin()
        headers = response.headers.get_list("set-cookie")
        self.assertTrue(any("pc_session=" in value and "Max-Age=3600" in value for value in headers))
        self.assertTrue(any("pc_refresh=" in value and "Path=/api" in value for value in headers))
        for value in headers:
            self.assertIn("HttpOnly", value); self.assertIn("Secure", value); self.assertIn("SameSite=lax", value)
        self.assertEqual(response.headers["cache-control"], "no-store")
        with self.factory() as session:
            row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == auth.session_digest(client.cookies.get(deps.COOKIE))))
            self.assertLessEqual(row.expires_at - row.created_at, timedelta(hours=1))
            refresh = session.scalar(select(auth_sessions.RefreshToken))
            self.assertNotEqual(refresh.token_hash, client.cookies.get(deps.REFRESH_COOKIE))

    def test_activity_never_extends_expiry_and_legacy_long_rows_are_capped(self):
        client, _ = self.signin()
        raw = client.cookies.get(deps.COOKIE)
        with self.factory() as session:
            row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == auth.session_digest(raw)))
            deadline = row.expires_at
            row.last_seen_at = datetime.utcnow() - timedelta(minutes=20)
            session.commit()
            self.assertIsNotNone(auth.session_user(session, raw))
            self.assertEqual(row.expires_at, deadline)
            row.created_at = datetime.utcnow() - timedelta(hours=1, seconds=1)
            row.expires_at = datetime.utcnow() + timedelta(days=14)
            session.commit()
            self.assertIsNone(auth.session_user(session, raw))

    def test_keep_false_issues_no_refresh_and_access_cannot_refresh(self):
        client, _ = self.signin(keep=False)
        self.assertIsNone(client.cookies.get(deps.REFRESH_COOKIE))
        self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 401)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count(auth_sessions.RefreshToken.id))), 0)

    def test_refresh_rotates_and_replay_revokes_family_but_not_other_device(self):
        phone, _ = self.signin()
        laptop, _ = self.signin()
        old_access, old_refresh = phone.cookies.get(deps.COOKIE), phone.cookies.get(deps.REFRESH_COOKIE)
        renewed = phone.post("/api/auth/refresh", headers=HEADERS)
        self.assertEqual(renewed.status_code, 200, renewed.text)
        self.assertNotEqual(phone.cookies.get(deps.REFRESH_COOKIE), old_refresh)
        with self.factory() as session: self.assertIsNone(auth.session_user(session, old_access))
        replay = self.client({deps.REFRESH_COOKIE: old_refresh})
        self.assertEqual(replay.post("/api/auth/refresh", headers=HEADERS).status_code, 401)
        self.assertEqual(phone.post("/api/auth/refresh", headers=HEADERS).status_code, 401)
        self.assertEqual(laptop.post("/api/auth/refresh", headers=HEADERS).status_code, 200)

    def test_refresh_has_absolute_lifetime_and_requires_csrf(self):
        client, _ = self.signin()
        self.assertEqual(client.post("/api/auth/refresh").status_code, 403)
        with self.factory() as session:
            row = session.scalar(select(auth_sessions.RefreshToken))
            row.expires_at = datetime.utcnow() - timedelta(seconds=1); session.commit()
        self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 401)

    def test_ordinary_signout_revokes_every_device_and_refresh_token(self):
        phone, _ = self.signin(); laptop, _ = self.signin()
        tokens = [phone.cookies.get(deps.COOKIE), laptop.cookies.get(deps.COOKIE)]
        self.assertEqual(phone.post("/api/auth/signout", headers=HEADERS).status_code, 200)
        with self.factory() as session:
            for token in tokens: self.assertIsNone(auth.session_user(session, token))
            self.assertTrue(all(r.revoked_at for r in session.scalars(select(auth_sessions.RefreshToken))))
        self.assertEqual(laptop.post("/api/auth/refresh", headers=HEADERS).status_code, 401)

    def test_signout_with_expired_access_still_uses_refresh_to_revoke_all(self):
        for path in ("/api/auth/signout", "/api/auth/signout-everywhere"):
            phone, _ = self.signin(); laptop, _ = self.signin()
            only_refresh = self.client({deps.REFRESH_COOKIE: phone.cookies.get(deps.REFRESH_COOKIE)})
            self.assertEqual(only_refresh.post(path, headers=HEADERS).status_code, 200)
            self.assertEqual(laptop.post("/api/auth/refresh", headers=HEADERS).status_code, 401)

    def test_reset_revokes_every_session_and_all_links_without_auto_login(self):
        phone, _ = self.signin(); laptop, _ = self.signin()
        with self.factory() as session:
            first = auth.start_password_reset(session, "buyer@review.test")
            second = auth.start_password_reset(session, "buyer@review.test")
        response = phone.post("/api/auth/reset", json={"token": first, "password": "T14-new-password"}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("user", response.json())
        self.assertIsNone(phone.cookies.get(deps.COOKIE))
        self.assertEqual(laptop.post("/api/auth/refresh", headers=HEADERS).status_code, 401)
        with self.factory() as session:
            self.assertFalse(auth.reset_token_is_valid(session, first))
            self.assertFalse(auth.reset_token_is_valid(session, second))
            self.assertTrue(all(row.revoked_at for row in session.scalars(select(auth.UserSession).where(auth.UserSession.user_id == 3))))
            auth.authenticate(session, "buyer@review.test", "T14-new-password")

    def test_queued_reset_mail_cannot_create_a_new_usable_link_after_password_change(self):
        import transactional_email as mail
        self.credentials()
        with self.factory() as session:
            mail.queue_reset(session, "buyer@review.test")
            queued = session.scalar(select(mail.EmailOutbox).where(mail.EmailOutbox.template == "reset"))
            token = auth.start_password_reset(session, "buyer@review.test")
            auth.complete_password_reset(session, token, "T14-new-password")
            with self.assertRaises(mail.DeliveryError):
                mail.reset_link(session, queued, "test-only-email-secret")

    def test_access_renewal_cannot_outlive_refresh_family(self):
        client, _ = self.signin()
        deadline = datetime.utcnow() + timedelta(minutes=1)
        with self.factory() as session:
            session.scalar(select(auth_sessions.RefreshToken)).expires_at = deadline; session.commit()
        self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 200)
        with self.factory() as session:
            row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == auth.session_digest(client.cookies.get(deps.COOKIE))))
            self.assertLessEqual(row.expires_at, deadline)

    def test_signin_ip_limit_cannot_be_evaded_with_forwarded_header_or_different_email(self):
        client = self.client()
        with patch.object(auth, "verify_password", return_value=False):
            for i in range(10):
                response = client.post("/api/auth/signin", json={"email": f"unknown{i}@review.test", "password": "wrong"}, headers={**HEADERS, "X-Forwarded-For": f"1.2.3.{i}"})
                self.assertEqual(response.status_code, 400, response.text)
            denied = client.post("/api/auth/signin", json={"email": "new@review.test", "password": "wrong"}, headers=HEADERS)
        self.assertEqual(denied.status_code, 429)
        self.assertEqual(denied.headers["retry-after"], "60")

    def test_forgot_response_identical_and_reset_endpoints_share_ip_limit(self):
        self.credentials()
        client = self.client()
        known = client.post("/api/auth/forgot", json={"email": "buyer@review.test"}, headers=HEADERS)
        unknown = client.post("/api/auth/forgot", json={"email": "unknown@review.test"}, headers=HEADERS)
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        for _ in range(8): self.assertEqual(client.get("/api/auth/reset/unknown").status_code, 200)
        denied = client.post("/api/auth/forgot", json={"email": "next@review.test"}, headers=HEADERS)
        self.assertEqual(denied.status_code, 429)

    def test_account_limit_and_rolling_window_survive_new_database_sessions(self):
        now = datetime(2026, 11, 30, 10, 0)
        for _ in range(10):
            with self.factory() as session: auth_security.consume_attempt(session, "signin-account", "Buyer@review.test", now=now)
        with self.factory() as session:
            with self.assertRaises(auth.RateLimitExceeded): auth_security.consume_attempt(session, "signin-account", "buyer@review.test", now=now + timedelta(seconds=59))
            auth_security.consume_attempt(session, "signin-account", "buyer@review.test", now=now + timedelta(seconds=60))
            self.assertNotIn("buyer@review.test", str(session.scalars(select(auth_security.AuthAttemptBucket.attempts)).all()))

    def test_saved_history_cannot_be_read_with_another_or_forged_identity(self):
        with self.factory() as session:
            session.add_all([RecentSearch(user_id=3, city_slug="all", query="Own saved work"),
                             RecentSearch(user_id=1, city_slug="all", query="Someone else work")]); session.commit()
        self.assertEqual(self.buyer.get("/api/me/searches").json()["items"], ["Own saved work"])
        forged = self.client({deps.COOKIE: "forged-user-3"})
        self.assertEqual(forged.get("/api/me/searches").status_code, 401)

    def test_export_never_contains_refresh_hashes_and_account_delete_revokes_them(self):
        client, _ = self.signin()
        response = client.get("/api/me/export")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("session_refresh_tokens", response.json()["records"])
        self.assertEqual(client.post("/api/me/delete", headers=HEADERS).status_code, 200)
        self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 401)

    def test_secret_rotation_invalidates_existing_access_and_refresh(self):
        client, _ = self.signin()
        with patch.dict("os.environ", {"PROPCLUE_AUTH_SECRET": "a-different-long-auth-secret-000000000000000"}):
            self.assertIsNone(client.get("/api/me").json()["user"])
            self.assertEqual(client.post("/api/auth/refresh", headers=HEADERS).status_code, 401)


class LegacySessionTests(unittest.TestCase):
    def test_production_streamlit_forms_link_to_secure_react_signin(self):
        from streamlit.testing.v1 import AppTest
        with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"}):
            app = AppTest.from_string("from auth_ui import render_auth\nrender_auth(None, [], lambda: None)").run(timeout=20)
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.text_input), 0)
        self.assertEqual(app.get("link_button")[0].value, "Open secure sign-in")


class ConcurrentRateLimitTests(unittest.TestCase):
    def test_parallel_workers_admit_only_ten_attempts(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = create_engine("sqlite:///" + str(Path(folder) / "limits.db"), connect_args={"timeout": 20})
            auth_security.AuthAttemptBucket.__table__.create(engine)
            factory = sessionmaker(bind=engine)
            def attempt(_):
                with factory() as session:
                    try:
                        auth_security.consume_attempt(session, "signin-ip", "same-client")
                        return True
                    except auth.RateLimitExceeded:
                        return False
            with ThreadPoolExecutor(max_workers=6) as pool:
                admitted = list(pool.map(attempt, range(18)))
            self.assertEqual(sum(admitted), 10)
            engine.dispose()

    def test_concurrent_refresh_can_be_used_only_once_and_replay_revokes_new_session(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = create_engine("sqlite:///" + str(Path(folder) / "sessions.db"), connect_args={"timeout": 20})
            from database import Base
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, expire_on_commit=False)
            with factory() as session:
                user = User(role="buyer", name="Buyer", email="concurrent@security.test")
                session.add(user); session.flush()
                access = auth.start_session(session, user, commit=False)
                raw = auth_sessions.issue(session, user, access); session.commit()
            def renew(_):
                with factory() as session:
                    try:
                        auth_sessions.rotate(session, raw)
                        return True
                    except auth.AuthError:
                        return False
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(renew, range(2)))
            self.assertEqual(sum(outcomes), 1)
            with factory() as session:
                self.assertTrue(all(row.revoked_at for row in session.scalars(select(auth_sessions.RefreshToken))))
                self.assertTrue(all(row.revoked_at for row in session.scalars(select(auth.UserSession))))
            engine.dispose()
