"""Look of the dashboard: styles and agent cards. All dynamic text is escaped."""
from html import escape

import streamlit as st

AGENTS = [
    ("data_engineer", "🧹", "Data Engineer", "Cleans the data", "#a78bfa"),
    ("analyst", "📊", "Data Analyst", "Computes the figures", "#facc15"),
    ("anomaly", "🚨", "Anomaly Detector", "Flags unusual sales", "#f87171"),
    ("research", "🔎", "Research", "Finds reading links", "#34d399"),
    ("strategist", "💡", "Strategist", "Suggests actions", "#38bdf8"),
    ("reviewer", "🛡️", "Reviewer", "Checks the claims", "#fb923c"),
]

CSS = """<style>
.stApp {background: radial-gradient(circle at 20% 0%, #172044 0%, #0b1020 55%);}
.hero {font-size: 2.1rem; font-weight: 800; background: linear-gradient(90deg,#38bdf8,#c084fc);
  -webkit-background-clip: text; color: transparent;}
.sub {color: #94a3b8; margin-bottom: .8rem;}
.flow {display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 12px;
  margin: .8rem 0;}
.card {border: 1px solid var(--c); border-radius: 14px; padding: 12px; background: #111a33;
  color: #e2e8f0; box-shadow: 0 0 14px -6px var(--c);}
.card.wait {opacity: .45; box-shadow: none;}
.card.run {box-shadow: 0 0 22px var(--c); animation: pulse 1s ease-in-out infinite alternate;}
.card b {display: block; margin-top: 4px;}
.card small {color: #94a3b8; display: block; min-height: 2.6em;}
.card span {color: var(--c); font-size: .8rem; font-weight: 700;}
@keyframes pulse {to {transform: translateY(-3px);}}
div[data-testid="stMetric"] {background: #111a33; border: 1px solid #26345f;
  border-radius: 14px; padding: 12px;}
</style>"""

LABELS = {"wait": "Waiting", "run": "Working…", "done": "✓ Done",
          "skip": "Skipped", "fail": "Needs attention"}


def header():
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown('<div class="hero">⚡ Ops Crew</div><div class="sub">Your sales data, '
                'explained by a crew of agents</div>', unsafe_allow_html=True)


def cards(slot, status: dict):
    html = "".join(
        f'<div class="card {status.get(key, "wait")}" style="--c:{color}">{icon}<b>{name}</b>'
        f'<small>{escape(job)}</small><span>{LABELS[status.get(key, "wait")]}</span></div>'
        for key, icon, name, job, color in AGENTS)
    slot.markdown(f'<div class="flow">{html}</div>', unsafe_allow_html=True)
