"""Native Streamlit property shortlist, saved evidence and decision brief."""
import json
from datetime import date

from fpdf import FPDF, FontFace
import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database import ListingComparison
from comparison_logic import assess_property, save_comparison


def render_snapshot(snapshot):
    results = snapshot.get('results', [])
    if not results:
        return
    st.markdown('#### PropClue decision insight')
    st.caption('Generated with an explainable rules model. Scores are research aids, not AI probabilities, investment returns or a recommendation to buy.')
    ranked = sorted(results, key=lambda r: (not r['over_budget'], r['final'], r['confidence']), reverse=True)
    best = ranked[0]
    tied = [r for r in ranked if r['final'] == best['final'] and r['over_budget'] == best['over_budget']]
    if all(r['over_budget'] for r in ranked):
        st.warning('All compared properties exceed your stated starting-price budget. Check unit pricing before arranging visits.')
    elif len(tied) > 1:
        st.info('No clear leader: ' + ', '.join(r['name'] for r in tied) + ' have the same evidence-adjusted score. Fill the evidence gaps to separate them.')
    else:
        st.info(f"{best['name']} leads this comparison provisionally with a final shortlist score of {best['final']}/100 and decision confidence of {best['confidence']}%. {best['verdict']}")
        st.write('**Why it leads:** ' + (', '.join(best['strengths']) + ' meet your stated preferences.' if best['strengths'] else 'It has the strongest evidence-adjusted result among the selected properties.'))
        if best['tradeoffs']:
            st.write('**Trade-offs to review:** ' + ', '.join(best['tradeoffs']) + '.')
        if best['missing']:
            st.write('**Before a site visit:** confirm ' + ', '.join(best['missing']).lower() + ' and check the actual unit price and peak-hour commute.')
    cols = st.columns(len(results))
    for col, result in zip(cols, results):
        with col.container(border=True):
            st.markdown(f"**{result['name']}**")
            st.metric('Final shortlist score', f"{result['final']}/100")
            st.caption(f"Preference fit: {result['fit'] if result['fit'] is not None else 'not scored'}/100 · Decision confidence: {result['confidence']}%")
            st.progress(result['confidence'], text='Evidence confidence')
            st.write(result['verdict'])
            st.caption('Fits: ' + (', '.join(result['strengths']) or 'No confirmed fit yet'))
            st.caption('Trade-offs: ' + (', '.join(result['tradeoffs']) or 'None in the available fields'))
            st.caption('Missing: ' + (', '.join(result['missing']) or 'No missing scored fields'))
    frame = {'Measure': ['Builder', 'Locality', 'Construction', 'RERA reference'] + [r['factor'] for r in results[0]['factors']]}
    for result in results:
        facts = snapshot.get('facts', {}).get(str(result['id']), {})
        frame[f"{result['name']} · #{result['id']}"] = [facts.get(k, 'Not provided') for k in ['builder', 'locality', 'construction', 'rera']] + [r['value'] for r in result['factors']]
    st.dataframe(pd.DataFrame(frame), hide_index=True, width='stretch', alt='Side by side property prices, distances, builder and source references')
    with st.expander('How the scores work · evidence and limitations'):
        st.write('Preference fit averages the scored factors that have evidence. Decision confidence is the weighted evidence quality across every requested factor; missing factors contribute zero. Final shortlist score = preference fit × decision confidence / 100. It is deliberately conservative when evidence is incomplete.')
        st.caption('Published price range: 80% evidence quality. Buyer-entered distance: 70%. Builder directory flag: 60%. Stored locality metro distance: 50%. Centroid commute estimate: 35%. These are disclosed heuristic weights, not calibrated statistical probabilities. Distances beyond your limit lose fit points; at twice the limit they earn zero.')
        for result in results:
            st.markdown(f"**{result['name']}**")
            st.dataframe(pd.DataFrame([{'Factor': f['factor'], 'Weight': f['weight'], 'Fit / 100': f['points'], 'Evidence quality %': round(f['quality']*100), 'Source / limitation': f['source']} for f in result['factors']]), hide_index=True, alt='Factor weights, evidence quality and scoring explanation')
        st.caption('No synthetic map POIs feed this score. A directory flag does not establish builder reputation. Confirm actual unit price, school admission, hospital facilities, peak-hour routes, approvals and legal documents before a purchase decision.')


def _latin(text) -> str:
    """The built-in PDF fonts cover Latin-1 only, so swap the few symbols that fall outside it."""
    text = str(text).replace('₹', 'Rs ').replace('—', '-').replace('–', '-').replace('·', '|').replace('→', '>')
    return text.encode('latin-1', 'replace').decode('latin-1')


def snapshot_pdf(snapshot) -> bytes:
    """Return the decision insight as a PDF the buyer can keep or share."""
    results = snapshot.get('results', [])
    criteria = snapshot.get('criteria', {})
    pdf = FPDF(format='A4')
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    def line(text, size=10, style='', colour=(17, 24, 39), gap=1.5):
        pdf.set_x(pdf.l_margin)
        pdf.set_font('Helvetica', style, size)
        pdf.set_text_color(*colour)
        pdf.multi_cell(width, size * 0.5, _latin(text))
        pdf.ln(gap)

    line('PropClue', 11, 'B', (29, 158, 117), 0)
    line('Property comparison against your family\'s needs', 17, 'B', gap=1)
    line(f"{date.today():%d %b %Y} | {snapshot.get('city_slug', '').title()} | {len(results)} properties", 9, colour=(107, 114, 128), gap=5)

    line('What you asked for', 12, 'B')
    wants = [f"Budget up to Rs {criteria.get('budget_cr', '')} Cr",
             f"Commute up to {criteria.get('commute_km', '')} km" + ('' if criteria.get('work_slug') else ' (no workplace chosen)'),
             f"School within {criteria.get('school_km')} km" if criteria.get('children') else 'Schools not needed',
             f"Hospital within {criteria.get('hospital_km')} km", f"Transit within {criteria.get('transit_km')} km",
             f"Mall within {criteria.get('mall_km')} km",
             'Prefers a directory-listed builder' if criteria.get('reputed_builder') else 'Any builder']
    line(' | '.join(wants), 9, colour=(55, 65, 81), gap=5)

    ranked = sorted(results, key=lambda r: (not r['over_budget'], r['final'], r['confidence']), reverse=True)
    for result in ranked:
        line(result['name'], 13, 'B', gap=0.5)
        line(f"Final shortlist score {result['final']}/100 | Preference fit "
             f"{result['fit'] if result['fit'] is not None else 'not scored'}/100 | Decision confidence {result['confidence']}%",
             9, 'B', (15, 122, 92))
        line(result['verdict'], 9.5)
        line('Fits: ' + (', '.join(result['strengths']) or 'No confirmed fit yet'), 9, colour=(55, 65, 81), gap=0.5)
        line('Trade-offs: ' + (', '.join(result['tradeoffs']) or 'None in the available fields'), 9, colour=(55, 65, 81), gap=0.5)
        line('Missing: ' + (', '.join(result['missing']) or 'No missing scored fields'), 9, colour=(55, 65, 81), gap=2)
        pdf.set_font('Helvetica', '', 8)
        pdf.set_text_color(55, 65, 81)
        with pdf.table(col_widths=(32, 28, 13, 10, 17, 60), text_align='LEFT', line_height=4.2, headings_style=FontFace(emphasis='BOLD', fill_color=(240, 250, 246)),
                       first_row_as_headings=True) as table:
            table.row([_latin(c) for c in ('Factor', 'Value', 'Weight', 'Fit', 'Evidence', 'Source or limitation')])
            for factor in result['factors']:
                table.row([_latin(factor['factor']), _latin(factor['value']), _latin(factor['weight']), _latin(factor['points']),
                           f"{round(factor['quality'] * 100)}%", _latin(factor['source'])])
        pdf.ln(6)

    line('How the scores work', 11, 'B')
    line('Preference fit averages the scored factors that have evidence. Decision confidence is the weighted quality of '
         'the evidence across every factor you asked for, and missing factors count as zero. The final shortlist score is '
         'preference fit times decision confidence, divided by 100, so it stays low until the evidence is filled in.', 8.5, colour=(75, 85, 99))
    line('These scores come from a rules model. They are research aids, not a recommendation to buy. Confirm unit prices, '
         'approvals, legal documents and peak-hour commutes with the builder and RERA before you decide. Some values in this '
         'demo are sample data.', 8.5, colour=(75, 85, 99))
    return bytes(pdf.output())


def render_property_comparison(db, user, city_slug, listings, localities, load_area_dna):
    key = f'property-compare-{city_slug}'
    options = listings['id'].astype(int).tolist()
    names = {int(r.id): str(r.project_name) for r in listings.itertuples()}
    prefix = f'property-needs-{city_slug}-'
    pending = st.session_state.pop('pending_property_comparison', None)
    if pending:
        st.session_state[key] = [pid for pid in pending['listing_ids'] if pid in options]
        for name, value in pending['criteria'].items():
            st.session_state[prefix + name] = value
        # Keep the provenance of previously saved buyer-entered measurements
        # without exposing a manual distance-entry section in the comparison.
        st.session_state[f'property-distance-evidence-{city_slug}'] = pending.get('evidence', {})
        st.session_state['property-comparison-open'] = True
    current = st.session_state.get(key, [])
    if any(pid not in options for pid in current):
        st.session_state[key] = [pid for pid in current if pid in options][:4]
    with st.container(border=True, key='property-comparison-panel'):
        st.markdown('### Your property comparison')
        st.caption('Choose 2 to 4 properties, tell us what matters, then save the comparison and its decision insight to your dashboard. Your tray stays selected when search filters change.')
        chosen = st.multiselect('Properties to compare', options, max_selections=4,
            format_func=lambda pid: f'{names[pid]} · #{pid}', key=key, placeholder='Select properties, or use Compare on a project card')
        if len(chosen) < 2:
            st.info('Select at least two properties to compare prices, commute and family essentials.')
            return
        picked = listings.set_index('id').loc[chosen].reset_index()
        with st.expander('What does your family need?', expanded=True):
            first = st.columns(3)
            budget = first[0].number_input('Total budget (₹ Cr)', min_value=.1, value=1.5, step=.1, key=prefix+'budget_cr')
            area_names = dict(zip(localities['slug'], localities['name']))
            work_options = [''] + list(area_names)
            work_key = prefix+'work_slug'
            if st.session_state.get(work_key, '') not in work_options:
                st.session_state[work_key] = ''
            work_slug = first[1].selectbox('Workplace locality', work_options, format_func=lambda v: area_names.get(v, 'Choose workplace locality'), key=work_key)
            commute_limit = first[2].number_input('Preferred commute distance (km)', min_value=.1, value=10.0, step=.5, key=prefix+'commute_km')
            family = st.columns(2)
            children = family[0].checkbox('Schools matter for my children', value=True, key=prefix+'children')
            builder = family[1].checkbox('Prefer a directory-listed builder', value=True, key=prefix+'reputed_builder')
            limits = st.columns(4)
            criteria = dict(budget_cr=budget, work_slug=work_slug, commute_km=commute_limit, children=children, reputed_builder=builder)
            for col, name, label, default in zip(limits, ['school','hospital','transit','mall'], ['School within (km)','Hospital within (km)','Transit within (km)','Mall within (km)'], [3.,5.,2.,5.]):
                criteria[name+'_km'] = col.number_input(label, min_value=.1, value=default, step=.5, key=prefix+name+'_km', disabled=name=='school' and not children)
        st.caption('Commute uses a rough locality-centroid straight-line estimate when a workplace is selected. Available source distances feed the comparison automatically; missing distances remain unknown and reduce confidence. Previously saved buyer-supplied measurements retain their source labels.')
        work_rows = localities[localities['slug'] == work_slug]
        work = work_rows.iloc[0].to_dict() if not work_rows.empty else {}
        evidence, results, facts = {}, [], {}
        docs = {}
        for record in picked.to_dict('records'):
            pid = str(int(record['id']))
            matches = localities[localities['slug'] == record.get('locality_match_slug')]
            area = matches.iloc[0].to_dict() if not matches.empty else {}
            slug = area.get('slug')
            if slug and slug not in docs:
                try:
                    docs[slug] = load_area_dna(str(slug), str(area.get('mongodb_id') or '')) or {}
                except Exception:
                    docs[slug] = {}
            connectivity = docs.get(slug, {}).get('connectivity', {})
            transit = connectivity.get('nearest_metro_distance_km') if isinstance(connectivity, dict) else None
            evidence[pid] = st.session_state.get(f'property-distance-evidence-{city_slug}', {}).get(pid, {})
            results.append(assess_property(record, area, work, criteria, evidence[pid], transit))
            facts[pid] = {k: str(v) if pd.notna(v) and str(v).strip() else 'Not provided' for k,v in dict(builder=record.get('builder_name'), locality=area.get('name'), construction=record.get('construction_status'), rera=record.get('rera_number')).items()}
        snapshot = dict(version=1, city_slug=city_slug, listing_ids=chosen, criteria=criteria, evidence=evidence, results=results, facts=facts)
        render_snapshot(snapshot)
        st.download_button('Download as PDF', snapshot_pdf(snapshot), file_name=f'propclue-comparison-{date.today():%Y-%m-%d}.pdf',
                           mime='application/pdf', icon=':material/download:', key='download-property-comparison', on_click='ignore')
        if st.button('Save property comparison & insight', type='primary', icon=':material/bookmark:', key='save-property-comparison'):
            try:
                row = save_comparison(db, user.id, city_slug, snapshot)
                st.success(f'Comparison #{row.id} saved. Reopen it from Dashboard → Comparisons, including these criteria, distances and scores.')
            except SQLAlchemyError:
                db.rollback()
                st.error('The comparison could not be saved. Please retry; your selected properties and criteria remain here.')


def render_saved_property_comparisons(db, user):
    rows = db.scalars(select(ListingComparison).where(ListingComparison.user_id == user.id).order_by(ListingComparison.created_at.desc())).all()
    st.subheader('Property comparisons')
    if not rows:
        st.caption('No saved property comparisons yet. Choose two or more properties in Search Property.')
    for row in rows[:10]:
        snapshot = json.loads(row.snapshot_json)
        with st.expander(f"{row.created_at:%d %b %Y} · {row.city_slug} · {len(snapshot['listing_ids'])} properties · #{row.id}"):
            st.caption('Saved snapshot. Reopen in Search Property to refresh source facts and change your requirements.')
            render_snapshot(snapshot)
            if st.button('Reopen in Search Property', key=f'reopen-property-comparison-{row.id}'):
                st.session_state['pending_buyer_market'] = row.city_slug
                st.session_state['pending_property_comparison'] = snapshot
                st.session_state['catalog-favourites-only'] = False
                st.session_state['post_login_route'] = 'market-overview'
                st.rerun()
            if st.button('Delete this comparison', key=f'delete-property-comparison-{row.id}'):
                db.delete(row)
                db.commit()
                st.rerun()
