"""The target schema: the data PropClue expects, whatever the source.

Every source maps its own fields onto these. A field missing from every source still belongs
here, so coverage shows the gap instead of hiding it. Fields follow "What we collect" in the
data plan and the field titles in the map plan.

Each field: key, label, type, required. Types: text, number, money, date, list, point,
geometry, bool.
"""
from __future__ import annotations

TARGET: dict[str, dict] = {
    "place": {
        "label": "Country, state, district, corporation, ward",
        "fields": [
            ("name", "Name", "text", True),
            ("level", "Level", "text", True),
            ("parent", "Parent place", "text", True),
            ("boundary", "Boundary", "geometry", True),
            ("census_code", "Census 2011 code", "text", False),
            ("ward_number", "Ward number", "text", False),
            ("zone", "Zone", "text", False),
            ("assembly_constituency", "Assembly constituency", "text", False),
            ("population", "Population", "number", False),
            ("guidance_value_psf", "Guidance value per sq ft", "money", False),
            ("price_index", "House price index", "number", False),
        ],
    },
    "locality": {
        "label": "Locality",
        "fields": [
            ("name", "Name", "text", True),
            ("city", "City", "text", True),
            ("location", "Centre point", "point", True),
            ("price_psf", "Average sale price per sq ft", "money", False),
            ("rental_yield", "Rental yield", "number", False),
            ("price_trend_6m", "Price change, 6 months", "number", False),
            ("rent_2bhk", "Monthly rent, 2 BHK", "money", False),
            ("active_rera_projects", "Active RERA projects", "number", False),
            ("population", "Estimated population", "number", False),
            ("household_income", "Monthly household income", "money", False),
            ("nearest_metro_km", "Nearest metro, km", "number", False),
            ("airport_km", "Airport, km", "number", False),
            ("score_composite", "Composite score", "number", False),
            ("score_connectivity", "Connectivity score", "number", False),
            ("score_lifestyle", "Lifestyle score", "number", False),
        ],
    },
    "project": {
        "label": "Project",
        "fields": [
            ("name", "Project name", "text", True),
            ("builder", "Builder", "text", True),
            ("project_type", "Type", "text", True),
            ("status", "Construction status", "text", True),
            ("rera_number", "RERA number", "text", True),
            ("price_min", "Lowest price", "money", True),
            ("price_max", "Highest price", "money", True),
            ("units", "Units", "number", False),
            ("possession_date", "Possession date", "text", False),
            ("locality", "Locality", "text", True),
            ("city", "City", "text", True),
            ("location", "Location", "point", True),
            ("price_psf", "Price per sq ft", "money", False),
            ("land_area_acres", "Land area, acres", "number", False),
            ("floors", "Floors", "number", False),
            ("towers", "Towers", "number", False),
            ("configurations", "Unit types", "list", False),
            ("amenities", "Amenities", "list", False),
            ("open_space", "Open space", "text", False),
            ("approved_banks", "Approved banks", "list", False),
            ("brochure", "Brochure", "text", False),
            ("floor_plans", "Floor plans", "text", False),
            ("nearest_school", "Nearest school, km and minutes", "number", False),
            ("nearest_hospital", "Nearest hospital, km and minutes", "number", False),
            ("nearest_mall", "Nearest mall, km and minutes", "number", False),
            ("nearest_dining", "Nearest dining, km and minutes", "number", False),
            ("nearest_office", "Nearest office or tech park, km and minutes", "number", False),
            ("nearest_park", "Nearest park, km and minutes", "number", False),
            ("nearest_metro", "Nearest metro station, km and minutes", "number", False),
            ("nearest_major_road", "Nearest major road, km", "number", False),
            ("rera_extensions", "RERA extensions", "number", False),
        ],
    },
    "builder": {
        "label": "Builder",
        "fields": [
            ("name", "Name", "text", True),
            ("founded_year", "Year founded", "number", False),
            ("headquarters", "Headquarters", "text", False),
            ("segment", "Segment", "text", False),
            ("website", "Website", "text", False),
            ("notable_projects", "Notable projects", "text", False),
            ("rera_complaints", "RERA complaints", "number", False),
            ("delivered_sqft", "Square feet delivered", "number", False),
        ],
    },
    "poi": {
        "label": "Place nearby",
        "fields": [
            ("name", "Name", "text", True),
            ("category", "Category", "text", True),
            ("location", "Location", "point", True),
            ("details", "Details", "list", False),
        ],
    },
    "metro_station": {
        "label": "Metro station",
        "fields": [
            ("name", "Name", "text", True),
            ("line", "Line", "text", False),
            ("status", "Open or planned", "text", True),
            ("location", "Location", "point", True),
        ],
    },
    "metro_line": {
        "label": "Metro line",
        "fields": [
            ("name", "Name", "text", True),
            ("colour", "Line colour", "text", False),
            ("status", "Open, under construction or proposed", "text", True),
            ("target_year", "Target opening year", "text", False),
            ("geometry", "Track", "geometry", True),
        ],
    },
    "road": {
        "label": "Major road",
        "fields": [
            ("name", "Name", "text", False),
            ("road_class", "Class", "text", True),
            ("geometry", "Line", "geometry", True),
        ],
    },
}

# How a value was obtained. Shown beside every figure.
METHODS = {
    "measured": "From an official record or an observed source",
    "derived": "Worked out from measured values",
    "estimated": "Approximated by a stated rule",
    "builder": "Supplied by the builder",
    "unverified": "Entered without a named source",
    "sample": "Sample data for the demo",
    "generated": "Generated by an AI model",
}


def field_keys(entity: str) -> list[str]:
    return [field[0] for field in TARGET[entity]["fields"]]


def is_target(target: str) -> bool:
    entity, _, field = target.partition(".")
    return entity in TARGET and field in field_keys(entity)
