"""Quarterly YoY growth with an explicit MoSPI/FRED source selector."""
import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, csv_download, date_filter, load_frame, safe_page, series_labels, style_chart


@safe_page
def render() -> None:
    st.title("GDP growth")
    st.caption("Quarterly real GDP growth compared with the same quarter one year earlier.")
    frame = load_frame(queries.gdp_analytics)
    if frame is None:
        return
    if frame.empty:
        st.info("No quarterly GDP observations are available yet.")
        return
    labels = series_labels(frame)
    codes = list(labels)
    preferred = "gdp_growth_yoy_mospi_base_2022_23"
    selected = st.selectbox("GDP source / base",codes,index=codes.index(preferred) if preferred in codes else 0,
                            format_func=labels.get,key="gdp_series")
    filtered = date_filter(frame,"observation_date","gdp")
    if filtered is None:
        return
    filtered = filtered.loc[filtered["series_code"] == selected].sort_values("observation_date")
    if filtered.empty:
        st.info("No observations for this GDP series in the selected range.")
        return
    csv_download(filtered,"indiaeffect_gdp.csv","gdp_download")
    figure = go.Figure(go.Bar(x=filtered["observation_date"],y=filtered["gdp_yoy_growth_pct"],
                              name=labels[selected],marker_color=COLORS[1],
                              hovertemplate="%{x|%Y-%m} · %{y:.2f}%<extra></extra>"))
    figure.add_hline(y=0,line_color="#9ba8ae",line_width=1)
    st.plotly_chart(style_chart(figure,"Real GDP growth (YoY %)"),key="gdp_chart",width="stretch")
    st.caption(labels[selected]+" · Source: "+str(filtered.iloc[0]["source"]))
    st.info("MoSPI base years and the FRED reference are independent series. Quarters use calendar start dates; no cross-base growth calculation or hidden fallback is applied.")
