"""Download your data and delete your account (api/my_data.py, T23).

    .venv/bin/python -m unittest tests.test_my_data
"""
from __future__ import annotations

import secrets
import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

import auth
import database
from api.deps import ensure_tables
from api.main import app
from database import AuditLog, ConsentRecord, User

HEADERS = {"X-PropClue": "1"}


class MyDataTests(unittest.TestCase):
    def setUp(self):
        ensure_tables()
        self.email = f"my-data-{uuid.uuid4().hex[:10]}@example.invalid"
        self.password = secrets.token_urlsafe(16)
        with database.SessionLocal() as s:
            user = User(role="buyer", name="Data Test", email=self.email, city="Bengaluru")
            s.add(user)
            s.flush()
            s.add(auth.UserCredential(user_id=user.id, password_hash=auth.hash_password(self.password)))
            s.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=True, source="test"))
            s.commit()
            self.user_id = user.id
        self.client = TestClient(app, base_url="https://testserver")
        reply = self.client.post("/api/auth/signin", json={"email": self.email, "password": self.password, "keep": True},
                                 headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)

    def tearDown(self):
        with database.SessionLocal() as s:
            for model, column in ((auth.UserSession, auth.UserSession.user_id), (auth.UserCredential, auth.UserCredential.user_id),
                                  (ConsentRecord, ConsentRecord.user_id), (AuditLog, AuditLog.actor_id)):
                s.execute(delete(model).where(column == self.user_id))
            s.execute(delete(User).where(User.id == self.user_id))
            s.commit()

    def test_export_has_your_records_and_no_secrets(self):
        reply = self.client.get("/api/me/export")
        self.assertEqual(reply.status_code, 200)
        self.assertIn("attachment", reply.headers["content-disposition"])
        data = reply.json()
        self.assertEqual(data["account"]["email"], self.email)
        self.assertEqual(data["records"]["consent_records"][0]["purpose"], "analytics")
        for secret in ("user_credentials", "user_sessions", "password_reset_tokens"):
            self.assertNotIn(secret, data["records"])
        self.assertNotIn("password_hash", reply.text)

    def test_export_needs_sign_in(self):
        self.assertEqual(TestClient(app, base_url="https://testserver").get("/api/me/export").status_code, 401)

    def test_delete_removes_sign_in_and_personal_details(self):
        self.assertEqual(self.client.post("/api/me/delete").status_code, 403)  # needs the PropClue header
        reply = self.client.post("/api/me/delete", headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)
        with database.SessionLocal() as s:
            user = s.get(User, self.user_id)
            self.assertEqual(user.name, "Deleted account")
            self.assertNotEqual(user.email, self.email)
            self.assertIsNone(s.get(auth.UserCredential, self.user_id))
            self.assertEqual(s.scalars(select(ConsentRecord).where(ConsentRecord.user_id == self.user_id)).all(), [])
            with self.assertRaises(auth.AuthError):  # the old email and password no longer sign in
                auth.authenticate(s, self.email, self.password)
        self.assertIsNone(self.client.get("/api/me").json()["user"])


if __name__ == "__main__":
    unittest.main()
