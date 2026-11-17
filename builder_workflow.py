"""Shared audience rules for builder campaign previews and assistant answers."""
from datetime import datetime, timedelta


def campaign_audience(records, locality="Any locality", project="Any project", days=None, now=None):
    """Return one eligible, submitted enquiry per buyer, newest matching lead first."""
    now = now or datetime.utcnow()
    closed = {"Booked", "Closed - lost", "Closed - cancelled"}
    eligible = [record for record in records
                if record["Source"] != "Seed sample lead"
                and record["Marketing eligible"]
                and record["Status"] not in closed
                and (locality == "Any locality" or record["Locality"] == locality)
                and (project == "Any project" or record["Project"] == project)
                and (days is None or record["Lead"].last_activity >= now - timedelta(days=days))]
    unique = {}
    for record in sorted(eligible, key=lambda row: row["Lead"].last_activity, reverse=True):
        unique.setdefault(record["Buyer"].id, record)
    return list(unique.values())
