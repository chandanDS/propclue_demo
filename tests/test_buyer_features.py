import unittest
import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database import Base, User, ListingFavourite, SavedArea
from buyer_features import set_listing_favourite, save_area, area_comparison_frame


class BuyerFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add_all([User(id=1, role='buyer', name='One', email='one@test.invalid'),
                        User(id=2, role='buyer', name='Two', email='two@test.invalid')])
            db.commit()

    def tearDown(self):
        self.engine.dispose()

    def test_favourites_persist_and_do_not_require_a_synthetic_project(self):
        with Session(self.engine) as db:
            set_listing_favourite(db, 1, 900001, 'bangalore', 'External listing', True)
            set_listing_favourite(db, 1, 900001, 'bangalore', 'External listing', True)
        with Session(self.engine) as db:
            rows = db.scalars(select(ListingFavourite)).all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].listing_id, 900001)

    def test_removal_is_scoped_to_the_buyer_and_market(self):
        with Session(self.engine) as db:
            for uid, city in [(1, 'bangalore'), (2, 'bangalore'), (1, 'delhi')]:
                set_listing_favourite(db, uid, 101, city, 'Listing', True)
            set_listing_favourite(db, 1, 101, 'bangalore', 'Listing', False)
            self.assertEqual({(r.user_id, r.city_slug) for r in db.scalars(select(ListingFavourite))}, {(2, 'bangalore'), (1, 'delhi')})

    def test_saving_areas_is_idempotent_and_user_scoped(self):
        with Session(self.engine) as db:
            save_area(db, 1, 'bangalore', 'bangalore-whitefield', 'Whitefield')
            save_area(db, 1, 'bangalore', 'bangalore-whitefield', 'Whitefield')
            save_area(db, 2, 'bangalore', 'bangalore-whitefield', 'Whitefield')
            self.assertEqual(len(db.scalars(select(SavedArea)).all()), 2)

    def test_comparison_distinguishes_missing_scores_from_zero_and_counts_exact_matches(self):
        areas = pd.DataFrame([{'name': 'A', 'slug': 'a', 'composite_score': 0},
                              {'name': 'B', 'slug': 'b', 'composite_score': None}])
        listings = pd.DataFrame({'locality_match_slug': ['a', 'a', None]})
        result = area_comparison_frame(areas, listings).set_index('Measure')
        self.assertEqual(result.loc['Composite score / 10', 'A · a'], '0.0')
        self.assertEqual(result.loc['Composite score / 10', 'B · b'], 'Not provided')
        self.assertEqual(result.loc['Active matched project records', 'A · a'], '2')
        self.assertEqual(result.loc['Active matched project records', 'B · b'], '0')
