"""Buyer enquiries and site visit requests for catalogue projects, the builder's workflow for
them, and the notifications both sides see in the header.

Catalogue projects come from the read-only PropClue source, so a request stores the project's
id, name and builder name. Outside explicit demo mode, only admin-confirmed project IDs
determine which builder can read a request; display names never grant access.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, Builder, User
import transactional_email as mail
import care_services as care

DEMO_BUILDER_NAME = "Godrej Properties"
DEMO_BUILDER_EMAIL = "builder.godrej@propclue.test"
SLOTS = ("Morning, 10 am to 12 pm", "Afternoon, 12 pm to 3 pm", "Evening, 3 pm to 6 pm")
CLOSED = "Closed"


class CatalogEnquiry(Base):
    __tablename__ = "catalog_enquiries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    listing_id: Mapped[int] = mapped_column(Integer, index=True)
    project_name: Mapped[str] = mapped_column(String(200))
    builder_name: Mapped[str] = mapped_column(String(200))
    builder_key: Mapped[str] = mapped_column(String(200), index=True)
    locality: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(10))  # "enquiry" or "visit"
    contact_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(180))
    message: Mapped[str] = mapped_column(Text, default="")
    visit_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    visit_slot: Mapped[str] = mapped_column(String(40), default="")
    visitors: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EnquiryEvent(Base):
    __tablename__ = "catalog_enquiry_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enquiry_id: Mapped[int] = mapped_column(ForeignKey("catalog_enquiries.id"), index=True)
    actor: Mapped[str] = mapped_column(String(20))  # buyer, builder
    status_after: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    page: Mapped[str] = mapped_column(String(60), default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


@dataclass(frozen=True)
class Step:
    status: str
    action: str       # the builder's button
    buyer_title: str  # what the buyer is told
    buyer_body: str


# The stages each kind of request moves through. The first status is where it starts. An enquiry
# joins the visit path once the builder books a site visit for it.
_VISIT_PATH = [
    Step("Visit done", "Mark visit as done", "Thanks for visiting {project}",
         "{builder} has noted your visit. Tell them what you thought, or ask for a price quote."),
    Step("Negotiation", "Send a price quote", "Price quote for {project}",
         "{builder} sent you a quote for your preferred unit. It's valid for 7 days."),
    Step("Booked", "Mark as booked", "Booking recorded for {project}",
         "{builder} has recorded your booking. Check every figure against the agreement and RERA before you pay."),
]
FLOWS: dict[str, list[Step]] = {
    "enquiry": [
        Step("New", "", "", ""),
        Step("Contacted", "Mark as contacted", "{builder} got in touch",
             "They've contacted you about {project}. Expect a call or message on {phone}."),
        Step("Details shared", "Share brochure and price sheet", "Brochure and prices for {project}",
             "{builder} shared the brochure, floor plans and the latest price sheet."),
        Step("Confirmed", "Book a site visit", "Site visit booked",
             "{builder} booked a visit to {project} for you on {when}. A relationship manager will meet you at the site office."),
        *_VISIT_PATH,
    ],
    "visit": [
        Step("Requested", "", "", ""),
        Step("Confirmed", "Confirm the visit", "Site visit confirmed",
             "Your visit to {project} is confirmed for {when}. A relationship manager will meet you at the site office."),
        *_VISIT_PATH,
    ],
}
# Statuses from an earlier version of the flow, read as the step they now correspond to.
_LEGACY = {"Visit offered": "Details shared"}
ACTIVE_LABEL = {"enquiry": "Enquiry", "visit": "Site visit"}


def builder_key(name: str | None) -> str:
    """'Godrej Properties Ltd.' and 'Godrej Properties Limited' both become 'godrej properties'."""
    text = re.sub(r"\(.*?\)", " ", str(name or "")).casefold()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    words = [w for w in text.split() if w not in {"limited", "ltd", "pvt", "private", "llp", "inc", "co"}]
    return " ".join(words)


def next_step(enquiry: CatalogEnquiry) -> Step | None:
    flow = FLOWS[enquiry.kind]
    statuses = [s.status for s in flow]
    status = _LEGACY.get(enquiry.status, enquiry.status)
    if status not in statuses:
        return None
    index = statuses.index(status)
    return flow[index + 1] if index + 1 < len(flow) else None


def is_open(enquiry: CatalogEnquiry) -> bool:
    return enquiry.status != CLOSED and next_step(enquiry) is not None


def when_text(enquiry: CatalogEnquiry) -> str:
    if not enquiry.visit_date:
        return "the time you asked for"
    return f"{enquiry.visit_date:%a %d %b}, {enquiry.visit_slot.split(',')[0].lower()}"


# ---------- Notifications ----------

def notify(db, user_id: int, title: str, body: str = "", page: str = "") -> None:
    db.add(Notification(user_id=user_id, title=title[:160], body=body, page=page))


def builder_users(db, key: str, listing_id: int | None = None) -> list[User]:
    from project_access import demo_mode, owner_account_id
    if not demo_mode():
        owner = owner_account_id(db, listing_id) if listing_id is not None else None
        return db.scalars(select(User).where(User.role == "builder", User.id == owner)).all() if owner else []
    builders = [b for b in db.scalars(select(Builder)).all() if builder_key(b.name) == key]
    if not builders:
        return []
    return db.scalars(select(User).where(User.role == "builder", User.builder_id.in_([b.id for b in builders]))).all()


def notifications(db, user_id: int, limit: int = 15) -> tuple[int, list[Notification]]:
    unread = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.read_at.is_(None)))
    rows = db.scalars(select(Notification).where(Notification.user_id == user_id)
                      .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)).all()
    return int(unread or 0), rows


def mark_all_read(db, user_id: int) -> None:
    db.execute(update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
               .values(read_at=datetime.utcnow()))
    db.commit()


# ---------- Requests ----------

def phone_problem(phone: str) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) != 10 or digits[0] not in "6789":
        return "Enter a 10 digit Indian mobile number, like 98765 43210."
    return None


def route_key(db, listings, listing_id: int, key: str) -> str:
    """Whose board a request lands on. Normally the listing's own builder. When nobody from that builder
    has an account yet, a builder showing this listing as a stand-in gets it, so the demo loop closes."""
    from project_access import demo_mode
    if not demo_mode():
        return key
    if builder_users(db, key, listing_id) or listings is None or listings.empty:
        return key
    with_accounts = db.scalars(select(Builder).where(Builder.id.in_(
        select(User.builder_id).where(User.role == "builder", User.builder_id.is_not(None)))).order_by(Builder.id)).all()
    for builder in with_accounts:
        own, stand_in = own_listings(listings, builder)
        if stand_in and int(listing_id) in {int(i) for i in own["id"]}:
            return builder_key(builder.name)
    return key


def submit(db, buyer: User, listing: dict, kind: str, *, name: str, phone: str, email: str, message: str = "",
           visit_date: date | None = None, visit_slot: str = "", visitors: int = 1, listings=None) -> CatalogEnquiry:
    builder_name = str(listing.get("builder_name") or "the builder")
    first = FLOWS[kind][0].status
    enquiry = CatalogEnquiry(
        buyer_id=buyer.id, listing_id=int(listing["id"]), project_name=str(listing["project_name"]),
        builder_name=builder_name, builder_key=route_key(db, listings, int(listing["id"]), builder_key(builder_name)), locality=str(listing.get("Locality") or ""),
        kind=kind, contact_name=name.strip()[:100], phone=phone.strip()[:20], email=email.strip()[:180],
        message=message.strip()[:2000], visit_date=visit_date if kind == "visit" else None,
        visit_slot=visit_slot if kind == "visit" else "", visitors=max(1, int(visitors or 1)), status=first)
    db.add(enquiry)
    db.flush()
    db.add(EnquiryEvent(enquiry_id=enquiry.id, actor="buyer", status_after=first,
                        note="Site visit requested" if kind == "visit" else "Enquiry sent"))
    what = "site visit request" if kind == "visit" else "enquiry"
    notify(db, buyer.id, f"Your {what} was sent",
           f"{builder_name} has your {what} for {enquiry.project_name}. You'll hear here when they respond.", "profile")
    for builder_user in builder_users(db, enquiry.builder_key, enquiry.listing_id):
        detail = f" for {when_text(enquiry)}" if kind == "visit" else ""
        notify(db, builder_user.id, f"New {what}: {enquiry.project_name}",
               f"{enquiry.contact_name} sent a {what}{detail}.", "builder-enquiries")
        mail.queue_request(db, builder_user, enquiry, "new_request", f"request:{enquiry.id}:builder:{builder_user.id}")
    db.commit()
    return enquiry


def buyer_requests(db, buyer_id: int, listing_id: int | None = None) -> list[CatalogEnquiry]:
    stmt = select(CatalogEnquiry).where(CatalogEnquiry.buyer_id == buyer_id)
    if listing_id is not None:
        stmt = stmt.where(CatalogEnquiry.listing_id == listing_id)
    return db.scalars(stmt.order_by(CatalogEnquiry.created_at.desc())).all()


def builder_requests(db, builder: Builder | None) -> list[CatalogEnquiry]:
    if builder is None:
        return []
    from project_access import demo_mode, listing_ids
    if not demo_mode():
        return db.scalars(select(CatalogEnquiry).where(CatalogEnquiry.listing_id.in_(listing_ids(db, builder.id)))
                          .order_by(CatalogEnquiry.created_at.desc())).all()
    return db.scalars(select(CatalogEnquiry).where(CatalogEnquiry.builder_key == builder_key(builder.name))
                      .order_by(CatalogEnquiry.created_at.desc())).all()


def events(db, enquiry_id: int) -> list[EnquiryEvent]:
    return db.scalars(select(EnquiryEvent).where(EnquiryEvent.enquiry_id == enquiry_id)
                      .order_by(EnquiryEvent.created_at, EnquiryEvent.id)).all()


def advance(db, enquiry: CatalogEnquiry, note: str = "", visit_date: date | None = None, visit_slot: str = "") -> Step | None:
    step = next_step(enquiry)
    if step is None:
        return None
    if step.status == "Confirmed":
        if visit_date:
            enquiry.visit_date, enquiry.visit_slot = visit_date, visit_slot or SLOTS[0]
        elif not enquiry.visit_date:
            enquiry.visit_date, enquiry.visit_slot = earliest_visit_date() + timedelta(days=1), SLOTS[0]
        note = note or f"Site visit booked for {when_text(enquiry)}"
    enquiry.status = step.status
    enquiry.updated_at = datetime.utcnow()
    db.add(EnquiryEvent(enquiry_id=enquiry.id, actor="builder", status_after=step.status, note=note or step.action))
    fill = {"builder": enquiry.builder_name, "project": enquiry.project_name, "phone": enquiry.phone, "when": when_text(enquiry)}
    notify(db, enquiry.buyer_id, step.buyer_title.format(**fill), step.buyer_body.format(**fill), "profile")
    db.flush()
    event = db.scalar(select(EnquiryEvent).where(EnquiryEvent.enquiry_id == enquiry.id).order_by(EnquiryEvent.id.desc()).limit(1))
    mail.queue_request(db, db.get(User, enquiry.buyer_id), enquiry, "status_change", f"event:{event.id}:buyer", note)
    care.cancel_stale(db, enquiry)
    care.schedule_reminders(db, enquiry)
    db.commit()
    return step


def close(db, enquiry: CatalogEnquiry, reason: str) -> None:
    enquiry.status = CLOSED
    enquiry.updated_at = datetime.utcnow()
    db.add(EnquiryEvent(enquiry_id=enquiry.id, actor="builder", status_after=CLOSED, note=reason))
    notify(db, enquiry.buyer_id, f"{enquiry.project_name}: request closed",
           f"{enquiry.builder_name} closed your request. Reason: {reason}.", "profile")
    db.flush()
    event = db.scalar(select(EnquiryEvent).where(EnquiryEvent.enquiry_id == enquiry.id).order_by(EnquiryEvent.id.desc()).limit(1))
    mail.queue_request(db, db.get(User, enquiry.buyer_id), enquiry, "status_change", f"event:{event.id}:buyer", reason)
    care.cancel_stale(db, enquiry)
    db.commit()


def ensure_demo_builder(db) -> None:
    """A synthetic builder login, available only in explicit demo mode."""
    from app_config import demo_mode
    if not demo_mode():
        return
    if db.scalar(select(User).where(User.email == DEMO_BUILDER_EMAIL)) is not None:
        return
    try:
        builder = db.scalar(select(Builder).where(Builder.name == DEMO_BUILDER_NAME))
        if builder is None:
            builder = Builder(name=DEMO_BUILDER_NAME, city="Bengaluru", segment="Premium")
            db.add(builder)
            db.flush()
        db.add(User(role="builder", name="Godrej Properties sales", email=DEMO_BUILDER_EMAIL, city="Bengaluru",
                    locality="Thanisandra", builder_id=builder.id))
        db.commit()
    except IntegrityError:
        db.rollback()  # Another session created it at the same moment.


def age_text(moment: datetime, now: datetime | None = None) -> str:
    seconds = max(0, ((now or datetime.utcnow()) - moment).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    days = int(seconds // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


def earliest_visit_date(today: date | None = None) -> date:
    return (today or date.today()) + timedelta(days=1)


# ---------- Customer care: things the builder can do for the buyer from the request card ----------

DOCKET_ITEMS = ["Brochure", "Floor plans", "Price sheet", "Payment plan", "RERA certificate", "Approved bank list",
                "Location map", "Specifications"]
CAB_TYPES = {"Hatchback": "up to 3 people", "Sedan": "up to 4 people", "SUV": "up to 6 people"}
LOAN_PARTNERS = ["SBI Home Loans", "HDFC Bank", "ICICI Bank", "Axis Bank", "LIC Housing Finance"]
_DRIVERS = ["Ravi", "Manjunath", "Suresh", "Imran", "Prakash", "Venkatesh", "Arif", "Naveen"]


def _log_and_tell(db, enquiry: CatalogEnquiry, note: str, title: str, body: str) -> None:
    from project_access import demo_mode
    if not demo_mode():
        raise ValueError("Use the React customer-care workflow for consented, tracked provider fulfilment.")
    db.add(EnquiryEvent(enquiry_id=enquiry.id, actor="builder", status_after=enquiry.status, note=note))
    notify(db, enquiry.buyer_id, title, body, "profile")
    enquiry.updated_at = datetime.utcnow()
    db.commit()


def send_docket(db, enquiry: CatalogEnquiry, items: list[str]) -> None:
    items = [i for i in items if i in DOCKET_ITEMS] or DOCKET_ITEMS[:3]
    _log_and_tell(db, enquiry, "Information docket sent: " + ", ".join(items),
                  f"Information docket for {enquiry.project_name}",
                  f"{enquiry.builder_name} sent you: " + ", ".join(items).lower() + ". Find them in your email too.")


def pickup_time(enquiry: CatalogEnquiry) -> str:
    """Forty-five minutes before the visit slot starts."""
    start = {"Morning": (10, 0), "Afternoon": (12, 0), "Evening": (15, 0)}.get(enquiry.visit_slot.split(",")[0], (10, 0))
    minutes = start[0] * 60 + start[1] - 45
    hour, minute = divmod(minutes, 60)
    return f"{(hour - 1) % 12 + 1}:{minute:02d} {'am' if hour < 12 else 'pm'}"


def book_cab(db, enquiry: CatalogEnquiry, pickup: str, cab_type: str) -> dict:
    """Simulated booking. Returns the trip details shown to the builder."""
    seed = enquiry.id * 7919 + len(pickup)
    trip = {"driver": _DRIVERS[seed % len(_DRIVERS)], "cab": cab_type if cab_type in CAB_TYPES else "Sedan",
            "plate": f"KA {1 + seed % 53:02d} {'ABCDEFGHJKMNPR'[seed % 14]}{'ABCDEFGHJKMNPR'[(seed // 14) % 14]} {1000 + seed % 9000}",
            "time": pickup_time(enquiry), "pickup": pickup.strip()[:120] or "your address"}
    when = f"{enquiry.visit_date:%a %d %b}" if enquiry.visit_date else "the visit day"
    _log_and_tell(db, enquiry, f"Cab booked: {trip['cab']} {trip['plate']}, {trip['driver']}, pickup {trip['time']} from {trip['pickup']}",
                  f"Cab booked for your visit to {enquiry.project_name}",
                  f"{trip['cab']} {trip['plate']} with {trip['driver']} will pick you up at {trip['time']} on {when} "
                  f"from {trip['pickup']}. It's on {enquiry.builder_name}.")
    return trip


def send_reminder(db, enquiry: CatalogEnquiry) -> None:
    _log_and_tell(db, enquiry, "Visit reminder sent", f"Reminder: your visit to {enquiry.project_name}",
                  f"See you on {when_text(enquiry)}. Carry a photo ID. The site team will have a show flat ready.")


def share_location(db, enquiry: CatalogEnquiry) -> None:
    _log_and_tell(db, enquiry, "Site location shared", f"Directions to {enquiry.project_name}",
                  f"The site office is at {enquiry.project_name}, {enquiry.locality}. Search the project name in your maps app, "
                  "and call the site team when you're 10 minutes away.")


def connect_loan(db, enquiry: CatalogEnquiry, partner: str) -> None:
    partner = partner if partner in LOAN_PARTNERS else LOAN_PARTNERS[0]
    _log_and_tell(db, enquiry, f"Home loan advisor requested from {partner}", "A home loan advisor will call you",
                  f"An advisor from {partner} will call {enquiry.phone} within a working day about a loan for {enquiry.project_name}.")


def own_listings(listings, builder) -> tuple:
    """The builder's catalogue projects, or stand-ins when it has none yet.

    Returns (projects, is_stand_in). Stand-ins are a few Bengaluru catalogue projects, so a builder
    without catalogue projects (a sample account or a new sign-up) still sees a working demo.
    """
    if listings is None or listings.empty:
        return listings, False
    from project_access import catalogue_ids, demo_mode
    if not demo_mode():
        import database
        with database.SessionLocal() as session:
            session.info["project_account_id"] = getattr(builder, "_project_account_id", None)
            ids = catalogue_ids(session, builder.id)
        return listings[listings["id"].astype(int).isin(ids)], False
    key = builder_key(builder.name)
    own = listings[listings["builder_name"].map(builder_key) == key]
    if not own.empty:
        return own, False
    pool = listings[listings["city_slug"] == "bangalore"] if "city_slug" in listings else listings
    pool = pool if not pool.empty else listings
    return pool.sort_values("id").head(5), True


STAND_IN_NOTE = ("Your company has no projects in the PropClue catalogue yet, so this demo uses a few catalogue "
                 "projects as stand-ins.")
