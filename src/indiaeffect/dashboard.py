"""Multi-page Streamlit dashboard backed exclusively by the analytics views."""
from __future__ import annotations
import streamlit as st
from indiaeffect.ui.pages import activity, correlations, gdp, health, inflation, monetary, overview, states


def main() -> None:
    st.set_page_config(page_title="Indiaeffect",page_icon="🇮🇳",layout="wide")
    with st.sidebar:
        st.title("Indiaeffect")
        st.caption("India, in indicators.")
    page = st.navigation([
        st.Page(overview.render,title="Overview",icon="🏠",default=True,url_path="overview"),
        st.Page(inflation.render,title="Inflation",icon="📈",url_path="inflation"),
        st.Page(gdp.render,title="GDP",icon="📊",url_path="gdp"),
        st.Page(activity.render,title="Growth & Activity",icon="🏭",url_path="activity"),
        st.Page(monetary.render,title="Monetary & FX",icon="💱",url_path="monetary"),
        st.Page(correlations.render,title="Correlations & Lags",icon="🔎",url_path="correlations"),
        st.Page(states.render,title="States & GSDP",icon="🗺️",url_path="states"),
        st.Page(health.render,title="Pipeline Health",icon="🩺",url_path="health"),
    ])
    with st.sidebar:
        st.divider()
        st.caption("Published economic data · cached hourly")
        st.caption("Portfolio project · Python / PostgreSQL / Streamlit")
    page.run()


if __name__ == "__main__":
    main()
