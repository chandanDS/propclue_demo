"""Every source PropClue reads or plans to read. Blocked and planned sources are listed too,
so the dashboard shows the gaps and what each one waits on."""
from __future__ import annotations

from ..runner import Mapping, Source
from .boundaries import BOUNDARIES
from .gba_wards import GBA_WARDS
from .catalogue import AREA_DNA, BUILDERS, LOCALITIES, PROJECTS
from .osm import OSM_NEARBY, OSM_REGIONS
from .portfolio import PORTFOLIO


def _waiting(id, name, owner, url, licence, access, levels, cycle_hours, status, notes, maps):
    return Source(id=id, name=name, owner=owner, url=url, licence=licence, access=access, levels=levels,
                  cycle_hours=cycle_hours, status=status, notes=notes,
                  maps=[Mapping(src, target, how) for src, target, how in maps])


WAITING = [
    _waiting("karnataka_rera", "Karnataka RERA", "Karnataka RERA authority", "https://rera.karnataka.gov.in",
             "Public register", "No bulk download. Ask K-RERA for bulk access or license from a provider",
             "Project, builder", 24 * 7, "blocked", "Waits on the access decision (T107).",
             [("registration number", "project.rera_number", "Matched to catalogue projects"),
              ("extensions", "project.rera_extensions", "Count per project"),
              ("complaint orders", "builder.rera_complaints", "Count per builder")]),
    _waiting("kaveri_guidance", "Kaveri guidance values", "IGR Karnataka", "https://kaveri.karnataka.gov.in",
             "Public on the portal", "Bulk method to agree", "Locality, parcel", None, "blocked",
             "Waits on a permitted bulk method (T37).",
             [("guidance value per area", "place.guidance_value_psf", "Rupees per sq ft")]),
    _waiting("rbi_hpi", "RBI house price index", "Reserve Bank of India", "https://data.rbi.org.in",
             "Public", "DBIE download", "City", 24 * 90, "planned", "Quarterly index for 10 cities.",
             [("city index", "place.price_index", "Base 2010-11 = 100")]),
    _waiting("census_2011", "Census 2011 population", "Office of the Registrar General", "https://censusindia.gov.in",
             "Public", "Primary census abstract tables", "State, district", None, "planned",
             "Joins on the census code already loaded with the district shapes.",
             [("TOT_P", "place.population", "Persons")]),
    _waiting("bmrcl_planned", "Planned metro lines", "BMRCL", "https://english.bmrc.co.in",
             "Public documents", "Published alignments", "City, locality", None, "planned",
             "Planned stations with target years (T106).",
             [("planned station", "metro_station.status", "Planned, with target year")]),
    _waiting("hfr", "Health Facility Registry", "National Health Authority", "https://facility.abdm.gov.in",
             "Registered access", "API after registration; terms to confirm", "District to locality", 24 * 90,
             "planned", "Adds official hospitals beside OpenStreetMap's.",
             [("facility", "poi.category", "Hospital")]),
    _waiting("udise", "UDISE+ schools", "Ministry of Education", "https://udiseplus.gov.in",
             "Public", "School directory; location coverage to check", "District to village", 24 * 365, "planned",
             "Adds board and management type to schools.", [("school", "poi.category", "School")]),
    _waiting("ksrsac_parcels", "KSRSAC survey parcels", "KSRSAC", "via OpenCity", "Commercial licence not confirmed",
             "File held", "Parcel", None, "blocked", "Waits on written licence confirmation (T32).", []),
    _waiting("licensed_market", "Licensed market data", "To choose", "", "Paid licence", "Provider API or files",
             "Locality, project", 24 * 30, "blocked", "Waits on a budget decision for registered sales and rents.",
             [("registered sale price", "locality.price_psf", "Measured, replaces generated values"),
              ("rent", "locality.rent_2bhk", "Measured, replaces generated values")]),
    _waiting("mca_companies", "MCA company master data", "Ministry of Corporate Affairs", "https://www.mca.gov.in",
             "Public", "Company master data", "Builder", 24 * 30, "planned", "Incorporation date and status per builder.",
             [("date of incorporation", "builder.founded_year", "Year")]),
]

ACTIVE = [BOUNDARIES, GBA_WARDS, PROJECTS, LOCALITIES, BUILDERS, AREA_DNA, PORTFOLIO, *OSM_REGIONS, OSM_NEARBY]
ALL = ACTIVE + WAITING
BY_ID = {source.id: source for source in ALL}
