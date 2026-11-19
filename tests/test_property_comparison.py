import json
import unittest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from database import Base, User, ListingComparison
from comparison_logic import assess_property, save_comparison, centroid_distance


class PropertyComparisonTests(unittest.TestCase):
    def setUp(self):
        self.criteria = dict(budget_cr=1.5, commute_km=10, school_km=3, hospital_km=5, transit_km=2, mall_km=5, children=True, reputed_builder=True)
        self.listing = dict(id=101, project_name='A', price_min=12_000_000, price_max=14_000_000, is_top_builder=True)
        self.distances = dict(commute=5, school=1, hospital=2, transit=1, mall=3)

    def score(self, listing=None, evidence=None, criteria=None):
        return assess_property(listing or self.listing, {}, {}, criteria or self.criteria, self.distances if evidence is None else evidence)

    def test_missing_distances_reduce_confidence_and_final_score(self):
        full = self.score()
        partial = self.score(evidence={})
        self.assertGreater(full['confidence'], partial['confidence'])
        self.assertGreater(full['final'], partial['final'])
        self.assertIn('School', partial['missing'])
        self.assertIn('Provisional', partial['verdict'])

    def test_longer_commute_lowers_fit_and_score_with_same_evidence(self):
        long = self.score(evidence={**self.distances, 'commute': 25})
        short = self.score()
        self.assertEqual(short['confidence'], long['confidence'])
        self.assertGreater(short['fit'], long['fit'])
        self.assertGreater(short['final'], long['final'])

    def test_centroid_estimate_is_less_confident_than_property_distance(self):
        area = dict(latitude=12.9, longitude=77.6)
        result = assess_property(self.listing, area, area, self.criteria, {k:v for k,v in self.distances.items() if k != 'commute'})
        self.assertLess(result['confidence'], self.score()['confidence'])
        self.assertAlmostEqual(centroid_distance(area, area), 0)
        self.assertIsNone(centroid_distance({}, area))

    def test_budget_breach_is_flagged_and_zero_price_is_unknown(self):
        result = self.score(listing={**self.listing, 'price_min':20_000_000, 'price_max':25_000_000})
        self.assertTrue(result['over_budget'])
        self.assertIn('Outside your stated budget', result['verdict'])
        self.assertIn('Budget', self.score(listing={**self.listing, 'price_min':0, 'price_max':None})['missing'])

    def test_school_preference_excludes_weight_and_missing_penalty(self):
        result = self.score(criteria={**self.criteria, 'children':False}, evidence={k:v for k,v in self.distances.items() if k != 'school'})
        self.assertNotIn('School', [r['factor'] for r in result['factors']])

    def test_saved_snapshot_is_deduplicated_and_account_scoped(self):
        engine = create_engine('sqlite://')
        Base.metadata.create_all(engine)
        snapshot = dict(listing_ids=[101,102], criteria=self.criteria, results=[self.score()])
        try:
            with Session(engine) as db:
                db.add_all([User(id=1, role='buyer', name='A', email='a@test.invalid'), User(id=2, role='buyer', name='B', email='b@test.invalid')]); db.commit()
                first = save_comparison(db, 1, 'bangalore', snapshot)
                same = save_comparison(db, 1, 'bangalore', snapshot)
                self.assertEqual(first.id, same.id)
                save_comparison(db, 2, 'bangalore', snapshot)
                self.assertEqual(len(db.scalars(select(ListingComparison)).all()), 2)
            with Session(engine) as db:
                saved = db.scalar(select(ListingComparison).where(ListingComparison.user_id == 1))
                self.assertEqual(json.loads(saved.snapshot_json), snapshot)
                with self.assertRaises(ValueError):
                    save_comparison(db, 1, 'bangalore', {'listing_ids':[101,101]})
                with self.assertRaises(ValueError):
                    save_comparison(db, 1, 'bangalore', {'listing_ids':[1,2,3,4,5]})
        finally:
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
