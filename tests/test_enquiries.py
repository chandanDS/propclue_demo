import unittest
from unittest.mock import patch
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import enquiries as enq
from database import Base, User

LISTING = {"id": 4, "project_name": "Godrej Woods", "builder_name": "Godrej Properties Limited", "Locality": "Thanisandra"}


@patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"})
class EnquiryTests(unittest.TestCase):
    def setUp(self):
        mode = patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"})
        mode.start()
        self.addCleanup(mode.stop)
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add(User(id=1, role="buyer", name="Asha Rao", email="asha@propclue-qa.in"))
            db.commit()
            enq.ensure_demo_builder(db)
            enq.ensure_demo_builder(db)  # safe to run twice

    def tearDown(self):
        self.engine.dispose()

    def test_builder_names_match_loosely(self):
        self.assertEqual(enq.builder_key("Godrej Properties Ltd."), enq.builder_key("Godrej Properties"))
        self.assertEqual(enq.builder_key("Sattva Group (Salarpuria Sattva)"), "sattva group")

    def test_phone_check(self):
        self.assertIsNone(enq.phone_problem("98765 43210"))
        self.assertIsNone(enq.phone_problem("+91 98765-43210"))
        self.assertIsNotNone(enq.phone_problem("12345"))
        self.assertIsNotNone(enq.phone_problem("1234567890"))

    def test_visit_flows_to_booked_and_notifies_both_sides(self):
        with Session(self.engine) as db:
            buyer = db.get(User, 1)
            builder_user = db.query(User).filter_by(email=enq.DEMO_BUILDER_EMAIL).one()
            visit = enq.submit(db, buyer, LISTING, "visit", name="Asha Rao", phone="9876543210", email="asha@propclue-qa.in",
                               visit_date=date(2026, 11, 22), visit_slot=enq.SLOTS[0], visitors=2)
            self.assertEqual(visit.status, "Requested")
            builder_unread, builder_notes = enq.notifications(db, builder_user.id)
            self.assertEqual(builder_unread, 1)
            self.assertIn("Godrej Woods", builder_notes[0].title)
            self.assertEqual([r.id for r in enq.builder_requests(db, db.get(enq.Builder, builder_user.builder_id))], [visit.id])

            steps = []
            while (step := enq.advance(db, visit)) is not None:
                steps.append(step.status)
            self.assertEqual(steps, ["Confirmed", "Visit done", "Negotiation", "Booked"])
            self.assertFalse(enq.is_open(visit))
            buyer_unread, buyer_notes = enq.notifications(db, buyer.id)
            self.assertEqual(buyer_unread, 5)  # sent, then four updates
            self.assertIn("Sun 22 Nov", " ".join(n.body for n in buyer_notes))
            enq.mark_all_read(db, buyer.id)
            self.assertEqual(enq.notifications(db, buyer.id)[0], 0)

    def test_an_enquiry_can_become_a_visit_and_a_booking(self):
        with Session(self.engine) as db:
            buyer = db.get(User, 1)
            item = enq.submit(db, buyer, LISTING, "enquiry", name="Asha", phone="9876543210", email="a@b.in", message="Price?")
            enq.advance(db, item)
            enq.advance(db, item)
            step = enq.advance(db, item, visit_date=date(2026, 11, 25), visit_slot=enq.SLOTS[1])
            self.assertEqual(step.status, "Confirmed")
            self.assertEqual(enq.when_text(item), "Wed 25 Nov, afternoon")
            while enq.advance(db, item):
                pass
            self.assertEqual(item.status, "Booked")
            item.status = "Visit offered"  # a request saved by the earlier flow
            self.assertEqual(enq.next_step(item).status, "Confirmed")

    def test_closing_tells_the_buyer_why(self):
        with Session(self.engine) as db:
            buyer = db.get(User, 1)
            item = enq.submit(db, buyer, LISTING, "enquiry", name="Asha", phone="9876543210", email="a@b.in", message="Price?")
            enq.close(db, item, "Budget doesn't match")
            self.assertEqual(item.status, enq.CLOSED)
            self.assertIsNone(enq.advance(db, item))
            self.assertIn("Budget doesn't match", enq.notifications(db, buyer.id)[1][0].body)
            self.assertEqual(len(enq.events(db, item.id)), 2)

    def test_customer_care_actions_reach_the_buyer(self):
        with Session(self.engine) as db:
            buyer = db.get(User, 1)
            visit = enq.submit(db, buyer, LISTING, "visit", name="Asha", phone="9876543210", email="a@b.in",
                               visit_date=date(2026, 11, 22), visit_slot=enq.SLOTS[2], visitors=5)
            enq.send_docket(db, visit, ["Brochure", "Price sheet"])
            trip = enq.book_cab(db, visit, "HSR Layout", "SUV")
            enq.send_reminder(db, visit)
            enq.share_location(db, visit)
            enq.connect_loan(db, visit, "HDFC Bank")
            self.assertEqual(trip["time"], "2:15 pm")
            self.assertEqual(visit.status, "Requested")  # care actions don't move the workflow
            titles = [n.title for n in enq.notifications(db, buyer.id)[1]]
            self.assertIn("Cab booked for your visit to Godrej Woods", titles)
            self.assertIn("Information docket for Godrej Woods", titles)
            self.assertEqual(len(enq.events(db, visit.id)), 6)

    def test_stand_in_builder_gets_requests_for_builders_without_accounts(self):
        import pandas as pd
        from database import Builder
        listings = pd.DataFrame([{"id": 7, "builder_name": "Prestige Group", "city_slug": "bangalore"},
                                 {"id": 4, "builder_name": LISTING["builder_name"], "city_slug": "bangalore"}])
        with Session(self.engine) as db:
            stand_in = Builder(name="Aster Habitat", city="Bengaluru", segment="Mid")
            db.add(stand_in)
            db.flush()
            db.add(User(role="builder", name="Aster user", email="aster@propclue-qa.in", builder_id=stand_in.id))
            db.commit()
            buyer = db.get(User, 1)
            item = enq.submit(db, buyer, {"id": 7, "project_name": "Eaton Park", "builder_name": "Prestige Group"}, "enquiry",
                              name="Asha Rao", phone="9876543210", email="asha@propclue-qa.in", message="Price?",
                              listings=listings)
            self.assertEqual(item.builder_name, "Prestige Group")  # the buyer still sees the real builder
            self.assertIn(item, enq.builder_requests(db, stand_in))
            # A builder with its own account keeps its own requests.
            godrej = enq.submit(db, buyer, LISTING, "enquiry", name="Asha Rao", phone="9876543210",
                                email="asha@propclue-qa.in", message="Price?", listings=listings)
            self.assertEqual(godrej.builder_key, enq.builder_key(LISTING["builder_name"]))


if __name__ == "__main__":
    unittest.main()
