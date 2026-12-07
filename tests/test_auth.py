import unittest
from unittest.mock import patch
from datetime import datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import auth
from database import Base, Builder, ChannelPartnerProfile, ConsentRecord, User


def details(**overrides):
    values = dict(role_label="Buyer", name="Asha Rao", email="Asha@PropClue-QA.in", password="correct-horse")
    values.update(overrides)
    return auth.SignupDetails(**values)


class AuthTests(unittest.TestCase):
    def setUp(self):
        mode = patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"})
        mode.start()
        self.addCleanup(mode.stop)
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add(Builder(id=1, name="Aster", city="Bengaluru", segment="Premium"))
            db.commit()

    def tearDown(self):
        self.engine.dispose()

    def test_signup_then_signin_with_the_same_password(self):
        with Session(self.engine) as db:
            created = auth.create_account(db, details())
            self.assertEqual(created.email, "asha@propclue-qa.in")
            self.assertEqual(created.role, "buyer")
            signed_in = auth.authenticate(db, " ASHA@propclue-qa.in ", "correct-horse")
            self.assertEqual(signed_in.id, created.id)

    def test_password_is_stored_hashed(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details())
            stored = db.get(auth.UserCredential, user.id).password_hash
            self.assertNotIn("correct-horse", stored)
            self.assertTrue(stored.startswith("$2"))

    def test_wrong_password_and_unknown_email_get_the_same_message(self):
        with Session(self.engine) as db:
            auth.create_account(db, details())
            with self.assertRaises(auth.AuthError) as wrong:
                auth.authenticate(db, "asha@propclue-qa.in", "not-the-password")
            with self.assertRaises(auth.AuthError) as unknown:
                auth.authenticate(db, "nobody@propclue-qa.in", "correct-horse")
            self.assertEqual(str(wrong.exception), str(unknown.exception))

    def test_user_without_a_password_cannot_sign_in(self):
        with Session(self.engine) as db:
            db.add(User(role="buyer", name="Seeded", email="seeded@propclue.test"))
            db.commit()
            with self.assertRaises(auth.AuthError):
                auth.authenticate(db, "seeded@propclue.test", "")
            with self.assertRaises(auth.AuthError):
                auth.authenticate(db, "seeded@propclue.test", "anything-at-all")

    def test_signup_rejects_duplicates_short_passwords_and_bad_email(self):
        with Session(self.engine) as db:
            auth.create_account(db, details())
            for bad in (details(), details(email="new@propclue-qa.in", password="short"),
                        details(email="not-an-email"), details(email="x@propclue-qa.in", name=" ")):
                with self.assertRaises(auth.AuthError):
                    auth.create_account(db, bad)

    def test_signup_roles_create_private_workspaces_and_pending_partners(self):
        with Session(self.engine) as db:
            for i, (label, role) in enumerate((("Builder", "builder"), ("Admin", "buyer"), ("Channel partner", "channel_partner"), ("buyer", "buyer"))):
                user = auth.create_account(db, details(role_label=label, email=f"role-{i}@propclue-qa.in", builder_id=1, builder_company="Aster"))
                self.assertEqual(user.role, role)
                if role == "builder":
                    self.assertNotEqual(user.builder_id, 1)
                    self.assertEqual(db.get(Builder, user.builder_id).name, "Aster (2)")
                else:
                    self.assertIsNone(user.builder_id)
            partner = db.scalar(select(ChannelPartnerProfile))
            self.assertEqual(partner.status, "Pending approval")
            self.assertIsNone(partner.builder_id)
            self.assertEqual(len(db.scalars(select(Builder)).all()), 2)

    def test_builder_signup_requires_company_without_leaving_partial_account(self):
        with Session(self.engine) as db:
            with self.assertRaisesRegex(auth.AuthError, "builder company"):
                auth.create_account(db, details(role_label="builder"))
            self.assertIsNone(db.scalar(select(User)))

    def test_signup_rejects_test_and_throwaway_domains(self):
        with Session(self.engine) as db:
            for email in ("someone@example.com", "a@mailinator.com", "a@demo.test", "a@localhost"):
                with self.assertRaises(auth.AuthError):
                    auth.create_account(db, details(email=email))

    def test_admin_role_cannot_be_chosen_at_signup(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details(role_label="Admin"))
            self.assertEqual(user.role, "buyer")

    def test_onboarding_records_an_explicit_consent_choice(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details())
            auth.record_onboarding(db, user, "Delhi", analytics_consent=False)
            consent = db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == user.id))
            self.assertEqual((user.city, consent.purpose, consent.granted), ("Delhi", "analytics", False))

    def test_password_reset_round_trip_and_single_use(self):
        with Session(self.engine) as db:
            auth.create_account(db, details())
            self.assertIsNone(auth.start_password_reset(db, "nobody@propclue-qa.in"))
            token = auth.start_password_reset(db, "asha@propclue-qa.in")
            self.assertTrue(auth.reset_token_is_valid(db, token))
            auth.complete_password_reset(db, token, "brand-new-pass")
            self.assertFalse(auth.reset_token_is_valid(db, token))
            with self.assertRaises(auth.AuthError):
                auth.complete_password_reset(db, token, "another-pass")
            with self.assertRaises(auth.AuthError):
                auth.authenticate(db, "asha@propclue-qa.in", "correct-horse")
            auth.authenticate(db, "asha@propclue-qa.in", "brand-new-pass")

    def test_reset_token_expires(self):
        with Session(self.engine) as db:
            auth.create_account(db, details())
            token = auth.start_password_reset(db, "asha@propclue-qa.in")
            row = db.scalar(select(auth.PasswordResetToken))
            row.expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.commit()
            self.assertFalse(auth.reset_token_is_valid(db, token))

    def test_device_session_signs_back_in_until_signed_out(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details())
            token = auth.start_session(db, user, "Safari on iPhone")
            stored = db.scalar(select(auth.UserSession)).token_hash
            self.assertNotEqual(stored, token)  # only the hash is kept
            self.assertEqual(auth.session_user(db, token).id, user.id)
            self.assertIsNone(auth.session_user(db, "not-a-real-token"))
            self.assertIsNone(auth.session_user(db, ""))
            auth.end_session(db, token)
            self.assertIsNone(auth.session_user(db, token))

    def test_device_session_expires(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details())
            token = auth.start_session(db, user)
            row = db.scalar(select(auth.UserSession))
            row.expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.commit()
            self.assertIsNone(auth.session_user(db, token))

    def test_sign_out_everywhere_and_password_reset_end_every_device(self):
        with Session(self.engine) as db:
            user = auth.create_account(db, details())
            phone, laptop = auth.start_session(db, user), auth.start_session(db, user)
            self.assertEqual(auth.end_all_sessions(db, user.id), 2)
            self.assertIsNone(auth.session_user(db, phone))
            self.assertIsNone(auth.session_user(db, laptop))
            tablet = auth.start_session(db, user)
            reset = auth.start_password_reset(db, user.email)
            auth.complete_password_reset(db, reset, "a-new-long-password")
            self.assertIsNone(auth.session_user(db, tablet))

    def test_demo_credentials_only_when_configured(self):
        with Session(self.engine) as db:
            db.add(User(role="admin", name="Admin", email="demo.admin@propclue.test"))
            db.commit()
            auth.ensure_demo_credentials(db, "")
            self.assertIsNone(db.scalar(select(auth.UserCredential)))
            auth.ensure_demo_credentials(db, "local-demo-pass")
            self.assertIsNone(db.scalar(select(auth.UserCredential)))
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                auth.ensure_demo_credentials(db, "local-demo-pass")
            self.assertEqual(auth.authenticate(db, "demo.admin@propclue.test", "local-demo-pass").role, "admin")


if __name__ == "__main__":
    unittest.main()
