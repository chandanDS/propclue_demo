"""Focused presentation for the centred sign-in and signup form."""
import streamlit as st
from landing_design import ASSETS, asset_uri


def render_styles():
    font = asset_uri('inter-400-900.woff2', 'font/woff2')
    css = (ASSETS / 'auth.css').read_text(encoding='utf-8')
    st.html("<style>@font-face{font-family:'PropClue Inter';font-style:normal;font-weight:400 900;font-display:swap;src:url('" + font + "') format('woff2')}" + css + '</style>')


def render_brand():
    st.html(f'<div class="pc-auth-brand"><img src="{asset_uri("Logo-BHsoOpGv.png", "image/png")}" alt="PropClue"><strong>Prop<span>clue</span></strong></div>')
