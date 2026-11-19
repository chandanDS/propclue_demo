"""Landing-page presentation using the typography and motion of propclue.com."""
from base64 import b64encode
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent / 'assets' / 'landing'


@lru_cache(maxsize=4)
def asset_uri(name, mime):
    return f'data:{mime};base64,' + b64encode((ASSETS / name).read_bytes()).decode('ascii')


def render_styles():
    fonts = ''.join(
        f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};font-display:swap;src:url('{asset_uri(file, 'font/woff2')}') format('woff2')}}"
        for family, weight, file in [('PropClue Inter', '400 900', 'inter-400-900.woff2'),
                                    ('PropClue Kalam', '400', 'kalam-400.woff2'),
                                    ('PropClue Kalam', '700', 'kalam-700.woff2')])
    css = (ASSETS / 'landing.css').read_text(encoding='utf-8')
    st.html('<style>' + fonts + css + '</style><div class="pc-public-backdrop" aria-hidden="true"></div>')


def render_brand():
    st.html(f'<div class="pc-public-brand"><img src="{asset_uri("Logo-BHsoOpGv.png", "image/png")}" alt=""><strong>Prop<span>clue</span></strong></div>')


def render_preview():
    with st.container(key='landing-preview-section'):
        with st.container(key='landing-preview-card'):
            st.html('<div class="pc-preview-badge"><span class="pc-pulse-dot"></span>Locality intelligence · interface preview</div>')
            st.image(str(ASSETS / 'hero-dashboard-70FhiCUm.png'), width='stretch', alt='Illustrative PropClue dashboard interface from propclue.com; example figures are not live demo results')
        st.html('<p class="pc-preview-caption">Illustrative interface from propclue.com · displayed figures are not live findings or forecasts.</p>')


def section_heading(kicker, title):
    return f'<div class="pc-section-heading pc-reveal"><small>{escape(kicker)}</small><h2>{escape(title)}</h2></div>'


def render_advantage_and_steps():
    before = ['Scattered property information', 'Unclear source dates', 'Missing neighbourhood context', 'Difficult side-by-side comparisons', 'Shortlists spread across messages']
    after = ['Published locality scores in one place', 'Source and missing-data notes', 'Map and GIS exploration', 'Area comparisons with saved history', 'Favourites linked to your account']
    cards = ''
    for icon, title, items, positive in [('?', 'Before the research', before, False), ('✦', 'Bring the picture together', after, True)]:
        points = ''.join(f'<li><span>{"✓" if positive else "·"}</span>{escape(text)}</li>' for text in items)
        cards += f'<article class="pc-advantage-card pc-reveal"><div class="pc-line-icon">{icon}</div><h3>{title}</h3><ul>{points}</ul></article>'
    steps = [('01', 'Choose a city', 'Start with a market that fits your plans.', '◎'),
             ('02', 'Explore the map', 'Look at the area around your next home.', '⌖'),
             ('03', 'Compare areas', 'Understand the differences that matter.', '⇄'),
             ('04', 'Save favourites', 'Keep promising properties together.', '♡'),
             ('05', 'Move with clarity', 'Review the details before your next step.', '✓')]
    steps_html = ''.join(f'<article class="pc-step"><div class="pc-step-icon">{icon}</div><small>{number}</small><h3>{title}</h3><p>{body}</p></article>' for number, title, body, icon in steps)
    st.html('<section class="pc-landing-section">' + section_heading('THE INTELLIGENCE ADVANTAGE', 'Buying Blind vs Buying Informed.') + '<div class="pc-advantage-grid">' + cards + '</div></section>'
            + '<section class="pc-landing-section pc-section-divider">' + section_heading('HOW PROPCLUE WORKS', 'Your path to a clearer decision.') + '<div class="pc-step-grid pc-reveal">' + steps_html + '</div></section>')


def render_coverage(items):
    """Animate the actual catalogue counts supplied by Python, never marketing totals."""
    cards = ''
    for label, value, detail in items:
        if isinstance(value, int):
            display = f'<strong class="pc-count" data-count="{value}">{value:,}</strong>'
        else:
            display = f'<strong>{escape(str(value))}</strong>'
        cards += f'<article class="pc-coverage-card pc-reveal">{display}<h3>{escape(label)}</h3><p>{escape(detail)}</p></article>'
    st.html('<div class="pc-coverage-grid">' + cards + '</div>')


def render_questions():
    questions = [('Your daily life', '“Will this neighbourhood fit the way we live?”'),
                 ('Your shortlist', '“What am I gaining—and what am I giving up?”'),
                 ('Your next step', '“What should I verify before I decide?”')]
    cards = ''.join(f'<article class="pc-question-card pc-reveal"><div class="pc-question-stars" aria-hidden="true">✦ ✦ ✦</div><p>{escape(question)}</p><small>{escape(title)}</small></article>' for title, question in questions)
    st.html('<section class="pc-landing-section pc-section-divider">' + section_heading('ASK THE QUESTIONS THAT MATTER', 'Clarity begins with a better question.') + '<div class="pc-question-grid">' + cards + '</div></section>'
            + '<div class="pc-section-heading pc-reveal"><small>YOUR NEXT CHAPTER</small><h2>Sequence Your Future.</h2><p>Start your property research with maps, comparisons and a shortlist you can return to.</p></div>')


def render_footer():
    st.html('<footer class="pc-public-footer"><strong>Prop<span>clue</span></strong><p>Locality research. Property context. A clearer next step.</p><small>PropClue demo · Verify source details, prices, legal status and availability independently.</small></footer>')


def enable_motion():
    # The actual UI remains native Streamlit. This script only reveals decorative
    # sections and animates already-rendered numeric catalogue labels.
    script = (ASSETS / 'motion.js').read_text(encoding='utf-8')
    st.html('<script>' + script + '</script>', unsafe_allow_javascript=True)
