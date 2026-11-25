"""Artwork and text for the Search page's project cards.

Each card shows the project's cover photo when it loads. The photos sit in PropClue's
Supabase storage, which some networks block, so behind every photo is a generated skyline
in muted, photo-like tones. Its shade and building shapes come from the project id, so a
project always looks the same.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json

PALETTES = [  # (sky top, sky bottom, building, building shade, window): colourful but soft
    ("#2f7f7a", "#a8dcd4", "#f7fbfa", "#d6eeea", "#2f7f7a"),   # teal
    ("#4a5aa8", "#b9c3ee", "#f7f8fd", "#dde2f7", "#4a5aa8"),   # indigo
    ("#a8743a", "#efd3a8", "#fffaf2", "#f3e2c6", "#a8743a"),   # amber
    ("#2f6f9f", "#a9cfe8", "#f6fafd", "#d5e7f3", "#2f6f9f"),   # sky
    ("#7a5a9a", "#d5c6e6", "#faf7fd", "#e7ddf1", "#7a5a9a"),   # lavender
    ("#4f7d5a", "#bcd9c2", "#f6fbf7", "#dbebdf", "#4f7d5a"),   # green
]
STATUS_COLOURS = {"New launch": ("#047857", "#ecfdf5"), "Under construction": ("#1d4ed8", "#eff6ff"),
                  "Ready to move": ("#a16207", "#fefce8"), "Completed": ("#6d28d9", "#f5f3ff")}


def _seed(listing_id: int, salt: str) -> float:
    return int(hashlib.sha256(f"card:{listing_id}:{salt}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def palette(listing_id: int) -> tuple[str, ...]:
    return PALETTES[int(_seed(listing_id, "palette") * len(PALETTES)) % len(PALETTES)]


def skyline_svg(listing_id: int, kind: str) -> str:
    top, bottom, building, shade, window = palette(listing_id)
    shapes = []
    if kind == "plot":
        for i in range(5):
            y = 72 + i * 9
            shapes.append(f"<rect x='{20 + i * 6}' y='{y}' width='{260 - i * 12}' height='6' rx='2' fill='{shade}' opacity='{0.95 - i * 0.12:.2f}'/>")
        for i in range(7):
            x = 30 + i * 36 + _seed(listing_id, f"tree{i}") * 10
            shapes.append(f"<circle cx='{x:.0f}' cy='64' r='7' fill='{building}' opacity='.9'/><rect x='{x - 1:.0f}' y='68' width='2' height='8' fill='{building}'/>")
    else:
        x = 14
        for i in range(6 if kind != "commercial" else 4):
            w = 30 + _seed(listing_id, f"w{i}") * 20
            h = 36 + _seed(listing_id, f"h{i}") * (64 if kind == "commercial" else 52)
            y = 120 - h
            shapes.append(f"<rect x='{x:.0f}' y='{y:.0f}' width='{w:.0f}' height='{h:.0f}' rx='2' fill='{building if i % 2 == 0 else shade}'/>")
            for row in range(int(h // 12) - 1):
                for col in range(int(w // 10)):
                    lit = _seed(listing_id, f"win{i}-{row}-{col}") > 0.6
                    shapes.append(f"<rect x='{x + 4 + col * 10:.0f}' y='{y + 6 + row * 12:.0f}' width='5' height='6' rx='.8' "
                                  f"fill='{window}' opacity='{0.42 if lit else 0.14}'/>")
            x += w + 5
    return (f"<svg viewBox='0 0 300 120' preserveAspectRatio='xMidYMax slice' xmlns='http://www.w3.org/2000/svg'>"
            f"<defs><linearGradient id='g{listing_id}' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{top}'/>"
            f"<stop offset='1' stop-color='{bottom}'/></linearGradient></defs>"
            f"<rect width='300' height='120' fill='url(#g{listing_id})'/>" + "".join(shapes)
            + "<rect y='117' width='300' height='3' fill='#000' opacity='.06'/></svg>")


def _img(svg: str, cls: str, size: str = "") -> str:
    """Streamlit's HTML sanitizer drops inline SVG, so SVG goes in as an image."""
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"<img class='{cls}' src='data:image/svg+xml;base64,{data}' alt=''{size}>"


def status_style(status: str) -> dict | None:
    if not status or status == "Not provided":
        return None
    fg, bg = STATUS_COLOURS.get(status, ("#334155", "#f1f5f9"))
    return {"text": status, "fg": fg, "bg": bg}


def _details(record: dict) -> dict:
    details = record.get("demo_details")
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            details = None
    return details if isinstance(details, dict) else {}


def card_html(record: dict, photo_url: str | None = None, media: bool = True) -> str:
    listing_id = int(record["id"])
    kind = str(record.get("project_type") or "apartment").casefold()
    details = _details(record)
    status = record["Construction status"]
    fg, bg = STATUS_COLOURS.get(status, ("#334155", "#f1f5f9"))
    status_tag = (f"<span class='pc-c-status' style='color:{fg};background:{bg}'><i style='background:{fg}'></i>{html.escape(status)}</span>"
                  if status != "Not provided" else "")
    rera = record["RERA"] != "Not provided" and "rera_number" not in (record.get("demo_fields") or [])
    rera_tag = "<span class='pc-chip pc-chip-rera'>✓ RERA registered</span>" if rera else ""

    chips = []
    configs = details.get("configurations")
    if configs:
        chips.append(("pc-chip-config", f"{', '.join(c.split()[0] for c in configs)} BHK"))
    elif record["Type"] != "Not provided":
        chips.append(("pc-chip-type", record["Type"]))
    area = details.get("carpet_area_sqft") or details.get("plot_sizes_sqft") or details.get("office_sizes_sqft")
    if area:
        chips.append(("pc-chip-area", f"{area} sq ft"))
    possession = record.get("possession_date")
    if possession and str(possession).strip() and str(possession) != "nan":
        chips.append(("pc-chip-date", "Ready to move" if possession == "Delivered" else f"Possession {possession}"))
    chip_html = "".join(f"<span class='pc-chip {cls}'>{html.escape(text)}</span>" for cls, text in chips) + rera_tag
    art = _img(skyline_svg(listing_id, kind), "pc-c-art")
    art_url = art.split("src='", 1)[1].split("'", 1)[0]
    photo = (f"<img class='pc-c-photo' src='{html.escape(photo_url, quote=True)}' alt='' loading='lazy' referrerpolicy='no-referrer'>"
             if photo_url and photo_url.startswith("https://") else "")
    price = record["Price range"]
    media_html = f"<div class='pc-c-media' style=\"--pc-art:url('{art_url}')\">{art}{photo}{status_tag}</div>" if media else ""
    return (media_html + f"<div class='pc-c-body'>"
            f"<div class='pc-c-price{' muted' if price == 'Price on request' else ''}'>{html.escape(price)}</div>"
            f"<div class='pc-c-name'>{html.escape(str(record['project_name']))}</div>"
            f"<div class='pc-c-meta'>{html.escape(str(record['builder_name'] or 'Builder not provided'))}"
            f" · {html.escape(str(record['Locality']))}</div>"
            f"<div class='pc-c-chips'>{chip_html}</div></div>")


CARD_CSS = """
[class*="st-key-catalog-card-"]{position:relative;background:#fff;border:1px solid #e6eaee!important;border-radius:14px;overflow:hidden;
  box-shadow:0 1px 3px rgba(12,33,60,.05);transition:box-shadow .18s ease,border-color .18s ease;gap:.35rem!important;padding:0 0 .85rem!important;height:100%}
[class*="st-key-catalog-card-"]:hover{border-color:#cfd8df!important;box-shadow:0 10px 28px rgba(12,33,60,.10)}
.pc-c-media{position:relative;height:150px;overflow:hidden;margin:0;background:#e9eef2}
.pc-c-media .pc-c-art{display:block;width:100%;height:100%;object-fit:cover}
.pc-c-media .pc-c-photo{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;color:transparent;font-size:0}
/* Chrome draws ::before only on an image that failed to load; cover its broken-image icon. */
.pc-c-media .pc-c-photo::before{content:"";position:absolute;inset:0;background:var(--pc-art) center/cover no-repeat}
.pc-c-status{position:absolute;left:10px;bottom:10px;display:inline-flex;align-items:center;gap:.35rem;font-size:11px;font-weight:700;
  padding:.22rem .55rem;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.10)}
.pc-c-status i{width:6px;height:6px;border-radius:50%}
.pc-c-body{padding:.6rem 1rem 0}
.pc-c-price{font-size:1.15rem;font-weight:800;letter-spacing:-.015em;color:#0c213c}
.pc-c-price.muted{font-size:.95rem;font-weight:600;color:#6b7280}
.pc-c-name{display:flex;align-items:center;gap:.45rem;font-size:.95rem;font-weight:600;color:#1f2937;margin-top:.15rem;line-height:1.35}
.pc-c-meta{font-size:12.5px;color:#6b7280;margin-top:.1rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pc-c-chips{display:flex;flex-wrap:wrap;gap:.35rem;margin-top:.55rem;padding-top:.55rem;border-top:1px solid #f0f2f4}
.pc-chip{font-size:11.5px;font-weight:600;padding:.18rem .5rem;border-radius:6px;white-space:nowrap}
.pc-chip-config{background:#eef2ff;color:#4338ca}.pc-chip-type{background:#f1f5f9;color:#334155}
.pc-chip-area{background:#f0f9ff;color:#0369a1}.pc-chip-date{background:#fff7ed;color:#c2410c}
.pc-chip-rera{background:#ecfdf5;color:#047857;font-weight:700}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"]{position:absolute;top:10px;right:10px;z-index:3}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"] button{width:32px;height:32px;min-height:32px;padding:0;border-radius:50%;
  background:rgba(255,255,255,.95)!important;border:0;box-shadow:0 1px 6px rgba(12,33,60,.16)}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"] button p{font-size:17px;line-height:1;color:#e11d48}
[class*="st-key-fav-off-"] button p{color:#4b5563!important}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"]{padding:0 1rem}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"] button[kind="secondary"]{border-radius:8px;font-weight:600;border-color:#1D9E75;color:#0f7a5c}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"] button[kind="secondary"]:hover{background:#f0faf6}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"] button[kind="tertiary"] p{color:#4b5563;font-weight:600}
"""
