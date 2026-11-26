"""Accounts through the React app's API (api/accounts.py), checked against T117:
one account for both apps, a refresh keeps you signed in, signing out ends the session on the server.

    .venv/bin/python -m unittest tests.test_accounts_api

Uses a throwaway user with a random password, removed afterwards.
"""
from __future__ import annotations

import secrets
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete

import auth
import database
from api.deps import COOKIE, ensure_tables
from api.main import app
from database import AuditLog, User

HEADERS = {"X-PropClue": "1"}


class AccountsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables()
        cls.email = f"accounts-api-{uuid.uuid4().hex[:10]}@example.invalid"
        cls.password = secrets.token_urlsafe(16)
        with database.SessionLocal() as s:
            user = User(role="buyer", name="Accounts Test", email=cls.email, city="Bengaluru")
            s.add(user)
            s.flush()
            s.add(auth.UserCredential(user_id=user.id, password_hash=auth.hash_password(cls.password)))
            s.commit()
            cls.user_id = user.id

    @classmethod
    def tearDownClass(cls):
        with database.SessionLocal() as s:
            for model, column in ((auth.UserSession, auth.UserSession.user_id), (auth.UserCredential, auth.UserCredential.user_id),
                                  (AuditLog, AuditLog.actor_id)):
                s.execute(delete(model).where(column == cls.user_id))
            s.execute(delete(User).where(User.id == cls.user_id))
            s.commit()

    def _sign_in(self) -> tuple[TestClient, str]:
        client = TestClient(app, base_url="https://testserver")
        reply = client.post("/api/auth/signin", json={"email": self.email, "password": self.password, "keep": True}, headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)
        return client, reply.cookies.get(COOKIE) or client.cookies.get(COOKIE)

    def test_cookie_is_httponly_secure_and_lax(self):
        client = TestClient(app, base_url="https://testserver")
        reply = client.post("/api/auth/signin", json={"email": self.email, "password": self.password, "keep": True}, headers=HEADERS)
        cookie = reply.headers["set-cookie"].lower()
        for flag in ("httponly", "secure", "samesite=lax", "path=/"):
            self.assertIn(flag, cookie)

    def test_same_account_and_session_work_for_both_apps(self):
        _client, token = self._sign_in()
        with database.SessionLocal() as s:
            # Streamlit signs in with auth.authenticate and resumes with auth.session_user.
            self.assertEqual(auth.authenticate(s, self.email, self.password).id, self.user_id)
            self.assertEqual(auth.session_user(s, token).id, self.user_id)

    def test_a_refresh_keeps_you_signed_in(self):
        _client, token = self._sign_in()
        fresh = TestClient(app, base_url="https://testserver", cookies={COOKIE: token})  # a new page load
        self.assertEqual(fresh.get("/api/me").json()["user"]["email"], self.email)

    def test_signing_out_ends_the_session_on_the_server(self):
        client, token = self._sign_in()
        self.assertEqual(client.post("/api/auth/signout", headers=HEADERS).status_code, 200)
        with database.SessionLocal() as s:
            self.assertIsNone(auth.session_user(s, token))
        replay = TestClient(app, base_url="https://testserver", cookies={COOKIE: token})  # a copied cookie
        self.assertIsNone(replay.get("/api/me").json()["user"])

    def test_signing_out_needs_the_propclue_header(self):
        client, _token = self._sign_in()
        self.assertEqual(client.post("/api/auth/signout").status_code, 403)


if __name__ == "__main__":
    unittest.main()
