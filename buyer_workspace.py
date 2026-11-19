"""Buyer dashboard and map-area comparison using the connected demo's own data."""
import json
import html
import pandas as pd
import streamlit as st
from sqlalchemy import select, func

from database import ListingFavourite, SavedProperty, SavedArea, AreaComparison, ListingComparison, Event, Lead
from buyer_features import area_comparison_frame, save_area
from property_comparison import render_saved_property_comparisons


def go(route, area_slug=None):
    st.session_state['post_login_route'] = route
    if area_slug:
        st.session_state['map_open_area'] = area_slug
    st.rerun()


def render_area_comparison(db, user, localities, listings, city_slug):
    st.subheader('Compare areas')
    st.caption('Compare published locality scores side by side. Missing values stay marked as unavailable; scores are not a recommendation to buy.')
    areas = localities.sort_values(['name', 'slug']).drop_duplicates('slug')
    names = dict(zip(areas['slug'], areas['name']))
    selection_key = f'compare-areas-{city_slug}'
    if selection_key in st.session_state:
        current = st.session_state[selection_key]
        valid = [slug for slug in current if slug in names][:4]
        if current != valid:
            st.session_state[selection_key] = valid
    selected = st.multiselect('Choose up to four areas', list(names), max_selections=4,
        format_func=lambda slug: f"{names[slug]} · {slug}", key=selection_key)
    if not selected:
        st.info('Choose two or more areas to compare connectivity, lifestyle, property context and available project coverage.')
        return
    picked = areas.set_index('slug').loc[selected].reset_index()
    saved = {row.area_slug for row in db.scalars(select(SavedArea).where(SavedArea.user_id == user.id, SavedArea.city_slug == city_slug)).all()}
    for col, row in zip(st.columns(len(picked)), picked.to_dict('records')):
        with col.container(border=True):
            st.markdown(f"#### {row['name']}")
            value = row.get('composite_score')
            st.metric('Locality score', f'{float(value):.1f}/10' if pd.notna(value) else 'Not provided')
            if st.button('Saved area' if row['slug'] in saved else 'Save area', icon=':material/bookmark:',
                         disabled=row['slug'] in saved, key=f"save-area-{city_slug}-{row['slug']}", width='stretch'):
                save_area(db, user.id, city_slug, row['slug'], str(row['name']))
                st.rerun()
    if len(selected) < 2:
        st.info('Add one more area for a side-by-side comparison.')
        return
    frame = area_comparison_frame(picked, listings)
    st.dataframe(frame, hide_index=True, width='stretch', alt='Published locality scores and matched project coverage for selected areas')
    st.caption('A zero project count means no exact catalogue match, not that an area has no properties. No safety rating, return forecast or travel time is inferred.')
    if st.button('Save area comparison', type='primary', icon=':material/compare_arrows:', key='save-area-comparison'):
        db.add(AreaComparison(user_id=user.id, city_slug=city_slug, area_slugs_json=json.dumps(selected)))
        db.commit()
        st.success('Area comparison saved to your dashboard.')


def render_dashboard(db, user, city, load_catalog, request_renderer):
    favourites = db.scalars(select(ListingFavourite).where(ListingFavourite.user_id == user.id).order_by(ListingFavourite.saved_at.desc())).all()
    demo_count = db.scalar(select(func.count(SavedProperty.id)).where(SavedProperty.user_id == user.id)) or 0
    saved = db.scalars(select(SavedArea).where(SavedArea.user_id == user.id).order_by(SavedArea.saved_at.desc())).all()
    comparisons = db.scalars(select(AreaComparison).where(AreaComparison.user_id == user.id).order_by(AreaComparison.created_at.desc())).all()
    property_comparison_count = db.scalar(select(func.count(ListingComparison.id)).where(ListingComparison.user_id == user.id)) or 0
    activity = db.scalars(select(Event).where(Event.buyer_id == user.id).order_by(Event.event_at.desc()).limit(12)).all()
    try:
        localities, _ = load_catalog()
        saved_scores = pd.to_numeric(localities.loc[localities['slug'].isin([a.area_slug for a in saved]), 'composite_score'], errors='coerce').dropna()
    except Exception:
        saved_scores = pd.Series(dtype=float)
    rail, body = st.columns([1, 4.3], gap='large')
    with rail, st.container(border=True, key='dashboard-profile'):
        st.html(f"<div class='pc-profile-avatar'>{html.escape(user.name[:1].upper())}</div>")
        st.markdown(f'**{user.name}**')
        st.caption('HOME BUYER · PROPCLUE DEMO')
        profile_values = [bool(user.name), bool(user.city), bool(user.configuration), bool(user.budget_max)]
        completion = round(sum(profile_values) / len(profile_values) * 100)
        st.progress(completion, text=f'Profile {completion}% complete')
        section = st.radio('Your workspace', ['Overview', 'Favourites', 'Saved areas', 'Comparisons', 'My requests', 'Profile'], key='buyer-dashboard-section', label_visibility='collapsed')
        st.divider()
        st.caption('Personal workspace · Your saved research stays linked to this account.')
    with body:
        st.html(f"<div class='pc-dashboard-title'><span>YOUR PROPERTY JOURNEY</span><h1>Welcome back, {html.escape(user.name)}</h1><p>Your saved research and next steps in {html.escape(city)}.</p></div>")
        metrics = st.columns(4)
        for index, (col, label, value) in enumerate(zip(metrics, ['Favourite properties', 'Saved areas', 'Saved comparisons', 'Top saved area score'],
                [len(favourites) + demo_count, len(saved), len(comparisons) + property_comparison_count, f'{saved_scores.max():.1f}/10' if not saved_scores.empty else '—'])):
            with col.container(border=True, key=f'dashboard-stat-{index}'):
                st.metric(label, value)
        if section == 'My requests':
            request_renderer(db, user)
            return
        if section == 'Profile':
            with st.container(border=True, key='dashboard-profile-details'):
                st.subheader('Your home-search profile')
                st.write(f'**Market:** {user.city}')
                st.write(f'**Configuration:** {user.configuration or "Not specified"}')
                st.write(f'**Timeline:** {user.timeline or "Not specified"}')
                st.caption('These values come from your demo sign-in profile.')
            return
        if section in {'Overview', 'Favourites'}:
            with st.container(border=True, key='dashboard-favourites-panel'):
                st.subheader('Favourite properties')
                if favourites:
                    st.dataframe(pd.DataFrame([{'Property': row.project_name, 'Market': row.city_slug, 'Saved': row.saved_at.strftime('%d %b %Y')} for row in favourites[:8]]), hide_index=True, width='stretch', alt='Your saved catalogue property references')
                    st.caption('Saved references are not confirmation of current price or availability.')
                else:
                    st.write('Keep your preferred homes close. Add a favourite from Search Property.')
                if demo_count:
                    st.caption(f'{demo_count} saved synthetic demo project(s) also remain available in Search Property.')
                if st.button('Open favourites', key='dashboard-favourites', icon=':material/favorite:'):
                    for key in list(st.session_state):
                        if key.startswith('catalog-filter-'):
                            del st.session_state[key]
                    if favourites:
                        st.session_state['pending_buyer_market'] = favourites[0].city_slug
                    st.session_state['catalog-favourites-only'] = True
                    go('market-overview')
                if section == 'Favourites':
                    for favourite in favourites:
                        title, open_col, remove_col = st.columns([3, 1, 1])
                        title.caption(f'{favourite.project_name} · {favourite.city_slug}')
                        if open_col.button('Open', key=f'open-favourite-{favourite.id}'):
                            for key in list(st.session_state):
                                if key.startswith('catalog-filter-'):
                                    del st.session_state[key]
                            st.session_state['pending_buyer_market'] = favourite.city_slug
                            st.session_state['catalog-favourites-only'] = True
                            st.session_state[f'catalog-filter-{favourite.city_slug}-search'] = favourite.project_name
                            go('market-overview')
                        if remove_col.button('Remove', key=f'remove-favourite-{favourite.id}'):
                            db.delete(favourite)
                            db.commit()
                            st.rerun()
                if st.button('Search properties', key='dashboard-search', type='primary'):
                    st.session_state['catalog-favourites-only'] = False
                    go('market-overview')
        panes = st.columns(2, gap='medium') if section == 'Overview' else [st.container(), st.container()]
        if section in {'Overview', 'Saved areas'}:
            with panes[0], st.container(border=True, key='dashboard-saved-areas-panel'):
                st.subheader('Saved areas')
                if not saved:
                    st.caption('No saved areas yet. Explore Map Intelligence and save an area from Compare areas.')
                for area in saved[:8]:
                    st.write(f'**{area.area_name}** · {area.city_slug}')
                    if st.button('Explore this area', key=f'dashboard-area-{area.id}'):
                        st.session_state['pending_buyer_market'] = area.city_slug
                        st.session_state['map-layer-mode-v4'] = 'Locality map'
                        go('map-explorer', area.area_slug)
                if st.button('Explore the map', key='dashboard-map', icon=':material/map:'):
                    go('map-explorer')
        if section in {'Overview', 'Comparisons'}:
            with panes[1], st.container(border=True, key='dashboard-comparisons-panel'):
                st.subheader('Area comparisons')
                if not comparisons:
                    st.caption('No saved area comparisons yet.')
                for comparison in comparisons[:5]:
                    slugs = json.loads(comparison.area_slugs_json)
                    st.caption(f"{comparison.created_at:%d %b %Y} · {comparison.city_slug} · {len(slugs)} areas")
                    if st.button('Open comparison', key=f'dashboard-compare-{comparison.id}'):
                        st.session_state['pending_buyer_market'] = comparison.city_slug
                        st.session_state['map-layer-mode-v4'] = 'Compare areas'
                        st.session_state[f'compare-areas-{comparison.city_slug}'] = slugs
                        go('map-explorer')
                if st.button('Compare areas', key='dashboard-compare-new', icon=':material/compare_arrows:'):
                    st.session_state['map-layer-mode-v4'] = 'Compare areas'
                    go('map-explorer')
            render_saved_property_comparisons(db, user)
        if section == 'Overview':
            with st.container(border=True, key='dashboard-activity-panel'):
                st.subheader('Recent activity')
                if not activity:
                    st.caption('Your recorded searches and enquiries will appear here. No activity has been recorded yet.')
                for event in activity[:6]:
                    st.write(f'{event.event_type} · {event.locality or event.city} · {event.event_at:%d %b %Y}')
            st.caption('Dashboard counts come from this demo account. Match recommendations and achievement badges are not fabricated.')
