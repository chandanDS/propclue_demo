"""Project photos: a scrollable strip on each card and a full-screen style carousel.

PropClue's own listing photos sit in Supabase storage, which some networks block. When
they can't be reached, each project shows representative photographs from Unsplash
(free to use under the Unsplash License), labelled as representative. Each project gets
13 photos in a fixed order: two exteriors, living room, kitchen, two bedrooms, bathroom,
balcony, lobby, pool, gym, garden and clubhouse. The choice comes from the project id, so a
project always shows the same set.
"""
from __future__ import annotations

import hashlib
import socket
from urllib.parse import urlparse

import streamlit as st

# Unsplash photo ids by category, reviewed by eye. Off-topic shots were left out.
POOL: dict[str, list[str]] = {
    "Exterior": ["1515263487990-61b07816b324", "1545324418-cc1a3fa10c00", "1784853879843-f3c5aacf2569",
                 "1624204386084-dd8c05e32226", "1460317442991-0ec209397118", "1775733924031-521cd86c69cc",
                 "1479839672679-a46483c0e7c8", "1551361415-69c87624334f", "1675754965318-5d31291657d4",
                 "1759472018220-d6e258796fce", "1763887486405-23d8c034148d", "1726390731971-463ce97cc5b0"],
    "Living room": ["1583847268964-b28dc8f51f92", "1613575831056-0acd5da8f085", "1759691555285-74005fcf3ddf",
                    "1665249934445-1de680641f50", "1758448511322-8bfc73daf606", "1630699144867-37acec97df5a"],
    "Kitchen": ["1600489000022-c2086d79f9d4", "1556911220-bff31c812dba", "1786053538161-501fbdd89629",
                "1617228069096-4638a7ffc906", "1484154218962-a197022b5858", "1785535573585-8f962fa3cda5",
                "1622372738946-62e02505feb3", "1565538810643-b5bdb714032a"],
    "Bedroom": ["1616594039964-ae9021a400a0", "1560185893-a55cbc8c57e8", "1765862835319-18fb6f8caff6",
                "1562438668-bcf0ca6578f0", "1586105251261-72a756497a11", "1765862835193-3c37388a409e",
                "1696762932825-2737db830bbe", "1633505650701-6104c4fc72c2"],
    "Bathroom": ["1584622650111-993a426fbf0a", "1631889993959-41b4e9c6e3c5", "1771681278369-e2a5480b8c29",
                 "1661107259637-4e1c55462428", "1629079447777-1e605162dc8d", "1763485956310-55f3c0e822d5",
                 "1507652313519-d4e9174996dd", "1733426107854-ee00a25d72a7"],
    "Balcony": ["1524549207884-e7d1130ae2f3", "1762958266774-95abba6e0685", "1758448511320-05d7d28f4298",
                "1600776216872-b39b2a3dd995", "1658048806266-f793f1f8c7c6"],
    "Lobby": ["1758448511533-e1502259fff6", "1776361984994-089a9df800f6", "1664190052386-b9feac724117",
              "1630703125286-444db9cfb23e", "1630703125781-19314ad370f0"],
    "Swimming pool": ["1694694314752-14a25e3cfdec", "1774885532453-feb3c8e5916b", "1561518801-3a7645cf0256",
                      "1561518778-5c94093e33dc", "1737234546238-9d79d1803238", "1737234546197-6263a8adb9b7"],
    "Gym": ["1630703178161-1e2f9beddbf8", "1630703178182-f69a2d617ddb", "1630703178138-3e06b55d53b6",
            "1758448756350-3d0eec02ba37", "1599121118834-14b8ab00020c", "1770652397740-2a5e8a217c29"],
    "Garden": ["1603738365596-08c0147fda4d", "1774160672902-a12d3920abc0", "1789374505178-b8b2d85af729",
               "1785428497380-5a84e60052cd", "1775733924258-5363323b3ab8", "1639912575496-10b9ba6f0afc"],
    "Clubhouse": ["1761971976519-7e27a35c9c49", "1761971976592-58882ab1cacc", "1761971976407-db2374e4ae12",
                  "1629640868376-373f05c618fc", "1761971974926-a86159bc3471", "1761971976102-b40c536e873c"],
}
ORDER = ["Exterior", "Exterior", "Living room", "Kitchen", "Bedroom", "Bedroom", "Bathroom", "Balcony",
         "Lobby", "Swimming pool", "Gym", "Garden", "Clubhouse"]
REPRESENTATIVE_NOTE = "Representative photos. Not taken at this project."


def _url(photo_id: str, width: int) -> str:
    # Landscape crops (16:10) so every photo fills the frame, as listing sites do.
    return f"https://images.unsplash.com/photo-{photo_id}?w={width}&h={width * 5 // 8}&q=72&auto=format&fit=crop&crop=entropy"


def representative_photos(listing_id: int) -> list[dict]:
    used: dict[str, set[int]] = {}
    photos = []
    for slot, category in enumerate(ORDER):
        options = POOL[category]
        digest = int(hashlib.sha256(f"photos:{listing_id}:{category}:{slot}".encode()).hexdigest()[:8], 16)
        index = digest % len(options)
        taken = used.setdefault(category, set())
        while index in taken and len(taken) < len(options):
            index = (index + 1) % len(options)
        taken.add(index)
        pid = options[index]
        photos.append({"url": _url(pid, 1600), "thumb": _url(pid, 640), "label": category})
    return photos


@st.cache_data(ttl=600, show_spinner=False)
def host_reachable(url: str) -> bool:
    """True when the photo host resolves to a public address. Blocked hosts often resolve to a block page."""
    host = urlparse(url).hostname or ""
    try:
        socket.setdefaulttimeout(3)
        address = socket.gethostbyname(host)
    except OSError:
        return False
    return not address.startswith(("49.205.", "127.", "0.", "10.", "192.168."))


def project_photos(listing_id: int, real_urls: list[str]) -> tuple[list[dict], bool]:
    """Return (photos, is_representative). Uses the project's own photos when they can be reached."""
    real = [u for u in real_urls if isinstance(u, str) and u.startswith("https://")]
    if real and host_reachable(real[0]):
        return [{"url": u, "thumb": u, "label": "Project photo"} for u in real], False
    return representative_photos(listing_id), True


# ---------- Card strip ----------
_STRIP_HTML = "<div class='pg-strip'><div class='pg-track'></div><button class='pg-nav prev' aria-label='Previous photo'>‹</button>" \
              "<button class='pg-nav next' aria-label='Next photo'>›</button><div class='pg-count'></div><div class='pg-status'></div><div class='pg-note'></div></div>"
_STRIP_CSS = """
.pg-strip{position:relative;height:170px;overflow:hidden;background:#e9eef2;border-radius:0}
.pg-track{display:flex;height:100%;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;cursor:zoom-in}
.pg-track::-webkit-scrollbar{display:none}
.pg-track img{flex:0 0 100%;width:100%;height:100%;object-fit:cover;scroll-snap-align:start;user-select:none;-webkit-user-drag:none}
.pg-nav{position:absolute;top:50%;transform:translateY(-50%);width:30px;height:30px;border-radius:50%;border:0;background:rgba(255,255,255,.92);
  color:#111827;font-size:20px;line-height:1;cursor:pointer;opacity:0;transition:opacity .15s;box-shadow:0 2px 8px rgba(0,0,0,.18)}
.pg-strip:hover .pg-nav{opacity:1}.pg-nav.prev{left:8px}.pg-nav.next{right:8px}
@media (hover:none){.pg-nav{opacity:1;width:26px;height:26px;font-size:17px}}
.pg-count{position:absolute;right:10px;bottom:10px;font:600 11px Inter,system-ui,sans-serif;color:#fff;background:rgba(17,24,39,.6);padding:.15rem .45rem;border-radius:6px}
.pg-status{position:absolute;left:10px;bottom:10px;display:none;align-items:center;gap:.35rem;font:700 11px Inter,system-ui,sans-serif;padding:.22rem .55rem;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.12)}
.pg-status i{width:6px;height:6px;border-radius:50%}
.pg-note{position:absolute;left:10px;top:10px;font:600 10px Inter,system-ui,sans-serif;color:#fff;background:rgba(17,24,39,.55);padding:.12rem .45rem;border-radius:5px}
.pg-note:empty{display:none}
"""
_STRIP_JS = r"""
export default function(component){
  const {data,parentElement,setTriggerValue}=component;
  const strip=parentElement.querySelector('.pg-strip'),track=strip.querySelector('.pg-track');
  if(!data)return;
  if(track.dataset.key!==data.key){
    track.dataset.key=data.key;
    track.innerHTML=data.photos.map((p,i)=>`<img src="${p.thumb}" alt="${p.label}" loading="${i<1?'eager':'lazy'}" draggable="false">`).join('');
    track.scrollLeft=0;
  }
  const count=strip.querySelector('.pg-count'),n=data.photos.length;
  const current=()=>Math.round(track.scrollLeft/Math.max(1,track.clientWidth));
  const update=()=>{count.textContent=(current()+1)+' / '+n;};
  track.onscroll=update;update();
  const go=d=>track.scrollTo({left:(current()+d)*track.clientWidth,behavior:'smooth'});
  strip.querySelector('.prev').onclick=e=>{e.stopPropagation();go(-1);};
  strip.querySelector('.next').onclick=e=>{e.stopPropagation();go(1);};
  let down=null;
  track.onpointerdown=e=>{down={x:e.clientX,y:e.clientY};};
  track.onpointerup=e=>{if(down&&Math.abs(e.clientX-down.x)<6&&Math.abs(e.clientY-down.y)<6)setTriggerValue('open',{index:current(),nonce:Date.now()});down=null;};
  const st=strip.querySelector('.pg-status');
  if(data.status){st.style.display='inline-flex';st.style.color=data.status.fg;st.style.background=data.status.bg;st.innerHTML=`<i style="background:${data.status.fg}"></i>${data.status.text}`;}
  else st.style.display='none';
  strip.querySelector('.pg-note').textContent=data.note||'';
}
"""
_STRIP = st.components.v2.component("propclue_photo_strip_v1", html=_STRIP_HTML, css=_STRIP_CSS, js=_STRIP_JS)


def photo_strip(key: str, photos: list[dict], status: dict | None = None, note: str = "") -> int | None:
    """Draw the card's photo strip. Returns the photo index when someone clicks a photo."""
    result = _STRIP(key=key, data={"key": key, "photos": photos, "status": status, "note": note}, width="stretch", height="content",
                    on_open_change=lambda: None)
    opened = getattr(result, "open", None)
    if isinstance(opened, dict) and opened.get("nonce") != st.session_state.get(f"{key}-nonce"):
        st.session_state[f"{key}-nonce"] = opened.get("nonce")
        return int(opened.get("index") or 0)
    return None


# ---------- Carousel ----------
_CAROUSEL_HTML = """
<section class='pg-car'>
  <div class='pg-stage'><img class='pg-main' alt=''><button class='pg-arrow prev' aria-label='Previous photo'>‹</button>
  <button class='pg-arrow next' aria-label='Next photo'>›</button><div class='pg-cap'></div><button class='pg-full' aria-label='Full screen'>⛶</button></div>
  <div class='pg-thumbs'></div>
</section>
"""
_CAROUSEL_CSS = """
.pg-car{font-family:Inter,system-ui,sans-serif;user-select:none}
.pg-stage{position:relative;aspect-ratio:16/10;max-height:64vh;margin:0 auto;background:#0f172a;border-radius:14px;overflow:hidden;touch-action:pan-y}
.pg-car:fullscreen .pg-stage{aspect-ratio:auto;height:calc(100vh - 110px);max-height:none;border-radius:0}
.pg-car:fullscreen .pg-main{object-fit:contain}
.pg-car:fullscreen{background:#0f172a;padding:12px}
.pg-main{width:100%;height:100%;object-fit:cover;transition:opacity .2s}
.pg-arrow{position:absolute;top:50%;transform:translateY(-50%);width:44px;height:44px;border-radius:50%;border:0;background:rgba(255,255,255,.92);
  color:#111827;font-size:28px;line-height:1;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.25)}
.pg-arrow.prev{left:14px}.pg-arrow.next{right:14px}
.pg-cap{position:absolute;left:14px;bottom:14px;color:#fff;font-size:13px;font-weight:600;background:rgba(15,23,42,.6);padding:.3rem .65rem;border-radius:8px}
.pg-full{position:absolute;right:14px;top:14px;width:36px;height:36px;border-radius:10px;border:0;background:rgba(255,255,255,.9);cursor:pointer;font-size:16px}
.pg-thumbs{display:flex;gap:8px;overflow-x:auto;padding:10px 2px 2px;scrollbar-width:thin}
.pg-thumbs img{flex:0 0 auto;width:96px;height:64px;object-fit:cover;border-radius:8px;cursor:pointer;opacity:.6;border:2px solid transparent;transition:opacity .15s}
.pg-thumbs img.on{opacity:1;border-color:#1D9E75}
@media(max-width:640px){.pg-stage{max-height:46vh}.pg-arrow{width:36px;height:36px;font-size:22px}.pg-thumbs img{width:72px;height:50px}}
"""
_CAROUSEL_JS = r"""
export default function(component){
  const {data,parentElement}=component;
  const car=parentElement.querySelector('.pg-car');if(!car||!data)return;
  const main=car.querySelector('.pg-main'),cap=car.querySelector('.pg-cap'),thumbs=car.querySelector('.pg-thumbs');
  const n=data.photos.length;let i=Math.max(0,Math.min(n-1,data.start||0));
  thumbs.innerHTML=data.photos.map((p,k)=>`<img src="${p.thumb}" alt="${p.label}" data-k="${k}" loading="lazy">`).join('');
  const show=k=>{i=(k+n)%n;main.style.opacity=.25;const p=data.photos[i];const img=new Image();img.onload=()=>{main.src=p.url;main.style.opacity=1;};img.src=p.url;
    cap.textContent=`${p.label} · ${i+1} of ${n}`;thumbs.querySelectorAll('img').forEach(t=>t.classList.toggle('on',+t.dataset.k===i));
    const t=thumbs.querySelector(`[data-k="${i}"]`);t&&t.scrollIntoView({block:'nearest',inline:'center',behavior:'smooth'});};
  car.querySelector('.prev').onclick=()=>show(i-1);car.querySelector('.next').onclick=()=>show(i+1);
  thumbs.onclick=e=>{const k=e.target.dataset&&e.target.dataset.k;if(k!==undefined)show(+k);};
  car.querySelector('.pg-full').onclick=()=>{document.fullscreenElement?document.exitFullscreen():car.requestFullscreen?.();};
  car.tabIndex=0;car.onkeydown=e=>{if(e.key==='ArrowLeft')show(i-1);if(e.key==='ArrowRight')show(i+1);};
  let sx=null;const stage=car.querySelector('.pg-stage');
  stage.onpointerdown=e=>{sx=e.clientX;};stage.onpointerup=e=>{if(sx!==null&&Math.abs(e.clientX-sx)>40)show(i+(e.clientX<sx?1:-1));sx=null;};
  show(i);car.focus({preventScroll:true});
}
"""
_CAROUSEL = st.components.v2.component("propclue_photo_carousel_v1", html=_CAROUSEL_HTML, css=_CAROUSEL_CSS, js=_CAROUSEL_JS)


def photo_carousel(key: str, photos: list[dict], start: int = 0) -> None:
    _CAROUSEL(key=key, data={"photos": photos, "start": start}, width="stretch", height="content")
