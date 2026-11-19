"""Explainable shortlist scoring; missing or synthetic evidence never earns points."""
import hashlib
import json
import math

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from database import ListingComparison


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError):
        return None


def centroid_distance(area, work):
    try:
        a, b, c, d = [float(v) for v in (area['latitude'], area['longitude'], work['latitude'], work['longitude'])]
        if not all(math.isfinite(v) for v in (a, b, c, d)) or abs(a) > 90 or abs(c) > 90 or abs(b) > 180 or abs(d) > 180:
            return None
        lat1, lat2 = math.radians(a), math.radians(c)
        h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(math.radians(d-b)/2)**2
        return 6371 * 2 * math.asin(math.sqrt(min(1, max(0, h))))
    except (KeyError, TypeError, ValueError):
        return None


def assess_property(listing, area, work, criteria, evidence, transit=None):
    rows = []
    def add(name, value, weight, points, quality, source):
        rows.append(dict(factor=name, value=value, weight=weight, points=points,
                         quality=quality if points is not None else 0, source=source))
    budget = number(criteria.get('budget_cr'))
    lo, hi = number(listing.get('price_min')), number(listing.get('price_max'))
    lo = lo if lo and lo > 0 else None
    hi = hi if hi and hi > 0 else None
    lo = lo if lo is not None else hi
    hi = hi if hi is not None else lo
    if lo is not None:
        lo, hi = min(lo, hi), max(lo, hi)
    price_points = None
    over_budget = False
    if budget and lo is not None:
        cap = budget * 10_000_000
        over_budget = lo > cap
        price_points = 0 if over_budget else (100 if hi <= cap else 60)
    add('Budget', f'{lo/10_000_000:.2f} to {hi/10_000_000:.2f} Cr' if lo is not None else 'Not provided', 20,
        price_points, .8, 'Published asking range; unit price and total charges unverified')
    commute = number(evidence.get('commute'))
    commute_source, commute_quality = 'Buyer-entered distance; unverified', .7
    if commute is None:
        commute = centroid_distance(area, work)
        commute_source, commute_quality = 'Locality-centroid straight-line estimate; not a property route', .35
    measures = [('Commute', commute, criteria['commute_km'], 25, commute_quality, commute_source),
                ('School', number(evidence.get('school')), criteria['school_km'], 20 if criteria['children'] else 0, .7, 'Buyer-entered distance; school suitability unverified'),
                ('Hospital', number(evidence.get('hospital')), criteria['hospital_km'], 15, .7, 'Buyer-entered distance; facilities unverified'),
                ('Public transit', number(evidence.get('transit')), criteria['transit_km'], 10, .7, 'Buyer-entered distance; service unverified'),
                ('Mall', number(evidence.get('mall')), criteria['mall_km'], 5, .7, 'Buyer-entered distance; unverified')]
    for name, value, target, weight, quality, source in measures:
        if name == 'Public transit' and value is None and number(transit) is not None:
            value, source, quality = number(transit), 'Stored locality metro distance; not property-level access', .5
        if not weight:
            continue
        target = number(target)
        points = None if value is None or not target else (100 if value <= target else max(0, 100 * (2 - value/target)))
        add(name, f'{value:.1f} km' if value is not None else 'Not provided', weight, points, quality, source)
    if criteria['reputed_builder']:
        flag = listing.get('is_top_builder')
        known = isinstance(flag, (bool, int)) or str(flag).lower() in {'true', 'false'}
        flagged = flag is True or str(flag).lower() in {'true', '1'}
        add('Builder directory', 'Directory flag present' if flagged else ('Not directory-flagged' if known else 'Not provided'),
            5, (100 if flagged else 0) if known else None, .6,
            'Catalogue top-builder flag; not an independent reputation or quality rating')
    total = sum(r['weight'] for r in rows)
    known = [r for r in rows if r['points'] is not None]
    known_weight = sum(r['weight'] for r in known)
    fit = round(sum(r['weight']*r['points'] for r in known)/known_weight) if known_weight else None
    confidence = round(100*sum(r['weight']*r['quality'] for r in rows)/total) if total else 0
    final = round((fit or 0)*confidence/100)
    missing = [r['factor'] for r in rows if r['points'] is None]
    tradeoffs = [r['factor'] for r in known if r['points'] < 100]
    strengths = [r['factor'] for r in known if r['points'] == 100]
    if over_budget:
        verdict = 'Outside your stated budget; revise the shortlist or confirm a lower-priced unit.'
    elif confidence < 70 or missing:
        verdict = 'Provisional shortlist only. Verify the missing and approximate evidence before deciding or scheduling a visit.'
    else:
        verdict = 'Worth considering for a site visit' if fit is not None and fit >= 70 else 'Review the trade-offs before shortlisting'
    return dict(id=int(listing['id']), name=str(listing['project_name']), fit=fit, confidence=confidence,
                final=final, missing=missing, strengths=strengths, tradeoffs=tradeoffs,
                over_budget=over_budget, verdict=verdict, factors=rows)


def save_comparison(db, user_id, city_slug, snapshot):
    identifiers = snapshot['listing_ids']
    if not 2 <= len(identifiers) <= 4 or len(set(identifiers)) != len(identifiers):
        raise ValueError('Select two to four distinct properties.')
    payload = json.dumps(snapshot, sort_keys=True, ensure_ascii=True, allow_nan=False)
    signature = hashlib.sha256((city_slug + ':' + payload).encode()).hexdigest()
    row = db.scalar(select(ListingComparison).where(ListingComparison.user_id == user_id, ListingComparison.signature == signature))
    if row is None:
        row = ListingComparison(user_id=user_id, city_slug=city_slug, signature=signature, snapshot_json=payload)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.scalar(select(ListingComparison).where(ListingComparison.user_id == user_id, ListingComparison.signature == signature))
            if row is None:
                raise
    return row
