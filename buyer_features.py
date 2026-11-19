"""Persistent buyer favourites and transparent area comparison formatting."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
import pandas as pd

from database import ListingFavourite, SavedArea


def set_listing_favourite(db, user_id, listing_id, city_slug, project_name, enabled):
    row = db.scalar(select(ListingFavourite).where(
        ListingFavourite.user_id == user_id, ListingFavourite.listing_id == int(listing_id),
        ListingFavourite.city_slug == city_slug))
    if enabled and row is None:
        db.add(ListingFavourite(user_id=user_id, listing_id=int(listing_id),
                                city_slug=city_slug, project_name=project_name))
    elif not enabled and row is not None:
        db.delete(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not enabled or db.scalar(select(ListingFavourite).where(
                ListingFavourite.user_id == user_id, ListingFavourite.listing_id == int(listing_id),
                ListingFavourite.city_slug == city_slug)) is None:
            raise


def save_area(db, user_id, city_slug, area_slug, area_name):
    existing = db.scalar(select(SavedArea).where(SavedArea.user_id == user_id,
        SavedArea.city_slug == city_slug, SavedArea.area_slug == area_slug))
    if existing is None:
        db.add(SavedArea(user_id=user_id, city_slug=city_slug, area_slug=area_slug, area_name=area_name))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(SavedArea).where(SavedArea.user_id == user_id,
                SavedArea.city_slug == city_slug, SavedArea.area_slug == area_slug)) is None:
            raise


AREA_METRICS = [
    ("Composite score / 10", "composite_score"), ("Connectivity / 10", "connectivity_score"),
    ("Lifestyle / 10", "lifestyle_score"), ("Real estate / 10", "realestate_score"),
    ("Future potential / 10", "future_score"), ("Economics / 10", "economics_score"),
    ("Social infrastructure / 10", "social_score"),
]


def area_comparison_frame(areas, listings):
    """Keep source values and unknowns distinct; missing data is never a zero score."""
    rows = []
    for label, field in AREA_METRICS:
        row = {"Measure": label}
        for area in areas.to_dict("records"):
            value = area.get(field)
            name = f"{area['name']} · {area['slug']}"
            row[name] = f"{float(value):.1f}" if pd.notna(value) else "Not provided"
        rows.append(row)
    counts = listings["locality_match_slug"].value_counts() if "locality_match_slug" in listings else {}
    rows.append({"Measure": "Active matched project records", **{
        f"{area['name']} · {area['slug']}": str(counts.get(area['slug'], 0)) for area in areas.to_dict("records")}})
    rows.append({"Measure": "Data tier", **{
        f"{area['name']} · {area['slug']}": str(area.get("data_tier")) if pd.notna(area.get("data_tier")) else "Not provided"
        for area in areas.to_dict("records")}})
    return pd.DataFrame(rows)
