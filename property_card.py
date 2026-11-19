"""Artwork and text for the Search page's project cards.

The catalogue's project photos were in PropClue's old Supabase storage, which no longer
resolves. Until real photos are back, each card gets a generated skyline thumbnail. Its
colours and building shapes come from the project id, so a project always looks the same.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json

PALETTES = [  # (sky top, sky bottom, building, building shade, accent)
    ("#0f766e", "#5eead4", "#ffffff", "#ccfbf1", "#0d9488"),
    ("#4338ca", "#a5b4fc", "#ffffff", "#e0e7ff", "#4f46e5"),
    ("#b45309", "#fcd34d", "#fffbeb", "#fde68a", "#d97706"),
    ("#be123c", "#fda4af", "#fff1f2", "#fecdd3", "#e11d48"),
    ("#0369a1", "#7dd3fc", "#f0f9ff", "#bae6fd", "#0284c7"),
    ("#6d28d9", "#c4b5fd", "#f5f3ff", "#ddd6fe", "#7c3aed"),
    ("#15803d", "#86efac", "#f0fdf4", "#bbf7d0", "#16a34a"),
]
STATUS_COLOURS = {"New launch": ("#ecfdf5", "#047857"), "Under construction": ("#eff6ff", "#1d4ed8"),
                  "Ready to move": ("#fefce8", "#a16207"), "Completed": ("#f5f3ff", "#6d28d9")}


def _seed(listing_id: int, salt: str) -> float:
    return int(hashlib.sha256(f"card:{listing_id}:{salt}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def palette(listing_id: int) -> tuple[str, ...]:
    return PALETTES[int(_seed(listing_id, "palette") * len(PALETTES)) % len(PALETTES)]


def skyline_svg(listing_id: int, kind: str) -> str:
    top, bottom, building, shade, _ = palette(listing_id)
    shapes = []
    if kind == "plot":
        for i in range(5):  # rows of plots with small trees
            y = 70 + i * 9
            shapes.append(f"<rect x='{20 + i * 6}' y='{y}' width='{260 - i * 12}' height='6' rx='2' fill='{shade}' opacity='{0.9 - i * 0.12:.2f}'/>")
        for i in range(7):
            x = 30 + i * 36 + _seed(listing_id, f"tree{i}") * 10
            shapes.append(f"<circle cx='{x:.0f}' cy='62' r='7' fill='{building}' opacity='.85'/><rect x='{x - 1:.0f}' y='66' width='2' height='8' fill='{building}'/>")
    else:
        x = 18
        count = 5 if kind != "commercial" else 4
        for i in range(count):
            w = 34 + _seed(listing_id, f"w{i}") * 22
            h = 38 + _seed(listing_id, f"h{i}") * (62 if kind == "commercial" else 50)
            y = 118 - h
            fill = building if i % 2 == 0 else shade
            shapes.append(f"<rect x='{x:.0f}' y='{y:.0f}' width='{w:.0f}' height='{h:.0f}' rx='3' fill='{fill}'/>")
            for row in range(int(h // 13) - 1):  # windows
                for col in range(int(w // 11)):
                    lit = _seed(listing_id, f"win{i}-{row}-{col}") > 0.55
                    shapes.append(f"<rect x='{x + 5 + col * 11:.0f}' y='{y + 7 + row * 13:.0f}' width='5' height='6' rx='1' "
                                  f"fill='{top}' opacity='{0.55 if lit else 0.18}'/>")
            x += w + 6
    return (f"<svg viewBox='0 0 300 120' preserveAspectRatio='xMidYMax slice' xmlns='http://www.w3.org/2000/svg' aria-hidden='true'>"
            f"<defs><linearGradient id='g{listing_id}' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{top}'/>"
            f"<stop offset='1' stop-color='{bottom}'/></linearGradient></defs>"
            f"<rect width='300' height='120' fill='url(#g{listing_id})'/>"
            f"<circle cx='{150 + _seed(listing_id, 'sun') * 40:.0f}' cy='24' r='12' fill='#fff' opacity='.35'/>"
            + "".join(shapes) + "<rect y='116' width='300' height='4' fill='#000' opacity='.08'/></svg>")


def _img(svg: str, cls: str, size: str = "") -> str:
    """Streamlit's HTML sanitizer drops inline SVG, so SVG goes in as an image."""
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"<img class='{cls}' src='data:image/svg+xml;base64,{data}' alt=''{size}>"


def _configurations(record: dict) -> str | None:
    details = record.get("demo_details")
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            details = None
    configs = details.get("configurations") if isinstance(details, dict) else None
    if configs:
        numbers = [c.split()[0] for c in configs]
        return f"{', '.join(numbers)} BHK"
    return None


def card_html(record: dict, photo_url: str | None = None) -> str:
    listing_id = int(record["id"])
    kind = str(record.get("project_type") or "apartment").casefold()
    accent = palette(listing_id)[4]
    status = record["Construction status"]
    status_chip = ""
    if status != "Not provided":
        bg, fg = STATUS_COLOURS.get(status, ("#f1f5f9", "#334155"))
        status_chip = f"<span class='pc-c-status' style='background:{bg};color:{fg}'>{html.escape(status)}</span>"
    price = record["Price range"]
    possession = record.get("possession_date")
    possession = str(possession) if possession and str(possession).strip() and str(possession) != "nan" else None
    chips = []
    configs = _configurations(record)
    if configs:
        chips.append(("pc-chip-config", configs))
    chips.append(("pc-chip-type", record["Type"]))
    if possession:
        chips.append(("pc-chip-date", "Ready now" if possession == "Delivered" else f"Possession {possession}"))
    if record["RERA"] != "Not provided" and "rera_number" not in (record.get("demo_fields") or []):
        chips.append(("pc-chip-rera", "✓ RERA listed"))
    chip_html = "".join(f"<span class='pc-chip {cls}'>{html.escape(text)}</span>" for cls, text in chips)
    pin = _img("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path fill='#e11d48' d='M12 2a7 7 0 0 0-7 7c0 "
               "5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z'/></svg>", "pc-c-pin", " width='13' height='13'")
    # The real photo sits over the illustration. If it can't load, the illustration shows through.
    art = _img(skyline_svg(listing_id, kind), "pc-c-art")
    art_url = art.split("src='", 1)[1].split("'", 1)[0]
    photo = (f"<img class='pc-c-photo' src='{html.escape(photo_url, quote=True)}' alt='' loading='lazy' referrerpolicy='no-referrer'>"
             if photo_url and photo_url.startswith("https://") else "")
    return (f"<div class='pc-c-media' style=\"--pc-art:url('{art_url}')\">{art}{photo}{status_chip}</div>"
            f"<div class='pc-c-body'><div class='pc-c-name'>{html.escape(str(record['project_name']))}</div>"
            f"<div class='pc-c-meta'>{pin}<span>{html.escape(str(record['Locality']))}</span><em>·</em>"
            f"<span>{html.escape(str(record['builder_name'] or 'Builder not provided'))}</span></div>"
            f"<div class='pc-c-price{' muted' if price == 'Price on request' else ''}' style='--accent:{accent}'>{html.escape(price)}</div>"
            f"<div class='pc-c-chips'>{chip_html}</div></div>")


CARD_CSS = """
[class*="st-key-catalog-card-"]{position:relative;background:#fff;border:1px solid #edf1f4!important;border-radius:20px;overflow:hidden;
  box-shadow:0 6px 22px rgba(12,33,60,.06);transition:transform .18s ease,box-shadow .18s ease;gap:.4rem!important;padding:0 0 .85rem!important;height:100%}
[class*="st-key-catalog-card-"]:hover{transform:translateY(-3px);box-shadow:0 16px 36px rgba(12,33,60,.13)}
.pc-c-media{position:relative;height:150px;overflow:hidden;margin:0}
.pc-c-media .pc-c-art{display:block;width:100%;height:100%;object-fit:cover}
.pc-c-media .pc-c-photo{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;color:transparent;font-size:0}
/* Chrome draws ::before only on an image that failed to load; cover its broken-image icon. */
.pc-c-media .pc-c-photo::before{content:"";position:absolute;inset:0;background:var(--pc-art) center/cover no-repeat}
.pc-c-media .pc-c-photo:not([src]){display:none}
.pc-c-status{position:absolute;left:12px;top:12px;font-size:11px;font-weight:800;letter-spacing:.02em;padding:.25rem .6rem;border-radius:999px;box-shadow:0 2px 8px rgba(0,0,0,.12)}
.pc-c-body{padding:.35rem 1rem 0}
.pc-c-name{font-size:1rem;font-weight:800;letter-spacing:-.015em;color:#0c213c;line-height:1.3}
.pc-c-meta{display:flex;align-items:center;gap:.3rem;flex-wrap:wrap;font-size:12px;color:#64748b;margin-top:.2rem}
.pc-c-meta .pc-c-pin{flex-shrink:0}.pc-c-meta em{font-style:normal;color:#cbd5e1}
.pc-c-price{font-size:1.15rem;font-weight:900;letter-spacing:-.02em;color:var(--accent);margin:.45rem 0 .1rem}
.pc-c-price.muted{font-size:.92rem;font-weight:700;color:#94a3b8}
.pc-c-chips{display:flex;flex-wrap:wrap;gap:.35rem;margin-top:.35rem}
.pc-chip{font-size:11.5px;font-weight:700;padding:.22rem .55rem;border-radius:8px}
.pc-chip-config{background:#eef2ff;color:#4338ca}.pc-chip-type{background:#f1f5f9;color:#334155}
.pc-chip-date{background:#fff7ed;color:#c2410c}.pc-chip-rera{background:#ecfdf5;color:#047857}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"]{position:absolute;top:10px;right:10px;z-index:3}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"] button{width:34px;height:34px;min-height:34px;padding:0;border-radius:50%;
  background:rgba(255,255,255,.95)!important;border:0;box-shadow:0 3px 10px rgba(12,33,60,.18)}
[class*="st-key-catalog-card-"] [class*="st-key-fav-"] button p{font-size:19px;line-height:1;color:#e11d48}
[class*="st-key-fav-off-"] button p{color:#64748b!important}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"]{padding:0 1rem}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"] button[kind="secondary"]{border-radius:12px;font-weight:700;border-color:#e2e8f0}
[class*="st-key-catalog-card-"] [class*="st-key-card-actions"] button[kind="secondary"]:hover{border-color:#1D9E75;color:#0f7a5c}
"""
