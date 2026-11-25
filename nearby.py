"""The Nearby tab of the project pop-up: nearest places, worked out on demand by the pipelines.

When a project has no context yet, opening the tab queues one job and the tab checks back every
few seconds until the worker has written it. If the pipeline database is unreachable, the tab
says so and the rest of the pop-up works as before.
"""
from __future__ import annotations

import html

import streamlit as st

KINDS = [
    ("metro", "Metro station", ":material/train:"),
    ("major_road", "Main road", ":material/add_road:"),
    ("school", "School or college", ":material/school:"),
    ("hospital", "Hospital or clinic", ":material/local_hospital:"),
    ("office", "Office or tech park", ":material/business_center:"),
    ("mall", "Mall", ":material/local_mall:"),
    ("dining", "Restaurant or cafe", ":material/restaurant:"),
]


def _rows(context: dict) -> str:
    rows = []
    for key, label, _icon in KINDS:
        item = context.get(key)
        if not item:
            rows.append(f"<div class='pc-fact'><span>{label}</span><b>None found within 9 km</b></div>")
            continue
        distance = f"{item['km']:.1f} km" if item["km"] >= 1 else f"{round(item['km'] * 1000)} m"
        minutes = f" · about {item['minutes']} min by road" if item.get("minutes") else ""
        rows.append(f"<div class='pc-fact'><span>{label}</span><b>{html.escape(str(item['name']))} · "
                    f"{distance}{minutes}</b></div>")
    return "<div class='pc-facts'>" + "".join(rows) + "</div>"


def _show(found: dict) -> None:
    st.html(_rows(found["context"]))
    st.caption(f"Worked out {found['computed_at']:%d %b %Y}. Times are estimates from straight-line distance until "
               "road routing is added. Map data from OpenStreetMap.")


def nearby_panel(listing_id: int, requested_by: str | None) -> None:
    project_id = f"listing-{listing_id}"
    try:
        from pipelines import ondemand
        found = ondemand.project_context(project_id)
    except Exception:
        st.info("Nearby places aren't available right now. The rest of this project's details still work.",
                icon=":material/cloud_off:")
        return
    if found:
        _show(found)
        return

    job = ondemand.latest_job("project_context", project_id)
    if job and job["status"] == "failed" and not st.session_state.get(f"nearby-retry-{listing_id}"):
        st.warning("We couldn't find places near this project last time. The map service may have been busy.",
                   icon=":material/error:")
        if st.button("Try again", key=f"nearby-retry-btn-{listing_id}"):
            st.session_state[f"nearby-retry-{listing_id}"] = True
            st.rerun(scope="fragment")
        return
    if not job or job["status"] not in ("queued", "running"):
        ondemand.enqueue("project_context", project_id, requested_by)

    @st.fragment(run_every=3)
    def waiting() -> None:
        ready = ondemand.project_context(project_id)
        if ready:
            _show(ready)
            return
        latest = ondemand.latest_job("project_context", project_id) or {}
        if latest.get("status") == "failed":
            st.warning("We couldn't find places near this project. Try again in a few minutes.", icon=":material/error:")
            return
        st.markdown(":material/progress_activity: Finding schools, hospitals, offices and transport near this "
                    "project. This takes up to a minute the first time.")

    waiting()
