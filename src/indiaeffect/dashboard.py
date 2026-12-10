"""Streamlit entry point for the MVP dashboard."""
import streamlit as st


def main() -> None:
    st.set_page_config(page_title="Indiaeffect", page_icon="🇮🇳", layout="wide")
    st.title("Indiaeffect")
    st.caption("India economic indicators · portfolio project")
    st.info("Pipeline setup is in progress. No economic observations have been loaded.")
    for column, label in zip(st.columns(4), ("CPI inflation", "GDP growth", "Repo rate", "USD/INR")):
        column.metric(label, "Pending data")


if __name__ == "__main__":
    main()
