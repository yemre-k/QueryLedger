"""QueryLedger — Streamlit giriş noktası. Sekme 1: Maliyet."""

import os

import streamlit as st

from src import cost, quality, ui
from src.db import get_config
from src.generate import main as generate_data
from src.rules import run_rules

st.set_page_config(page_title="QueryLedger", layout="wide")


@st.cache_data
def load_jobs():
    if not os.path.exists("data/jobs.parquet"):
        generate_data()
    import pandas as pd

    return pd.read_parquet("data/jobs.parquet")


@st.cache_data
def load_table_stats():
    if not os.path.exists("data/table_stats.parquet"):
        generate_data()
    import pandas as pd

    return pd.read_parquet("data/table_stats.parquet")


config = get_config()
jobs_df = load_jobs()

st.title("QueryLedger")

min_date = jobs_df["creation_time"].min().date()
max_date = jobs_df["creation_time"].max().date()
all_users = sorted(jobs_df["user_email"].unique())
all_labels = sorted(jobs_df["labels"].dropna().unique())

with st.sidebar:
    st.header("Filtreler")
    start_date, end_date = st.slider(
        "Tarih aralığı",
        min_value=min_date,
        max_value=max_date,
        value=(min_date, max_date),
    )
    selected_users = st.multiselect("Kullanıcı", all_users, default=[])
    selected_labels = st.multiselect("Etiket", all_labels, default=[])
    st.markdown("---")
    fiyat_tib_usd = st.number_input(
        "Fiyat (USD / TiB)", value=float(config["fiyat_tib_usd"]), step=0.25
    )
    usd_try = st.number_input("USD/TRY kuru", value=float(config["usd_try"]), step=0.5)

users_filter = selected_users or None
labels_filter = selected_labels or None

tab_maliyet, tab_kalite = st.tabs(["Maliyet", "Veri Kalitesi"])

with tab_maliyet:
    cur_kpi, deltas = cost.kpis_with_delta(
        jobs_df, start_date, end_date, fiyat_tib_usd, usd_try, users_filter, labels_filter
    )
    ui.kpi_strip(cur_kpi, deltas)

    filtered_df = cost.filter_jobs(jobs_df, start_date, end_date, users_filter, labels_filter)

    st.markdown("---")
    findings = (
        run_rules(filtered_df, fiyat_tib_usd=fiyat_tib_usd, usd_try=usd_try)
        if len(filtered_df)
        else []
    )
    ui.findings_panel(findings)

    st.markdown("---")
    daily_df = cost.daily_cost_trend(filtered_df, fiyat_tib_usd)
    ui.daily_trend_chart(daily_df)

    col1, col2 = st.columns(2)
    with col1:
        user_df = cost.cost_by_user(filtered_df, fiyat_tib_usd)
        ui.user_cost_bar(user_df)
    with col2:
        table_df = cost.cost_by_table(filtered_df, fiyat_tib_usd)
        ui.table_cost_chart(table_df)

    st.markdown("---")
    st.subheader("En pahalı 20 sorgu")
    top_df = cost.top_queries(filtered_df, fiyat_tib_usd, n=20)
    ui.top_queries_table(top_df)

with tab_kalite:
    table_stats_df = load_table_stats()
    checks_df = quality.run_quality_checks(table_stats_df, config)
    summary_df = quality.table_summary(checks_df, table_stats_df)

    ui.quality_summary(summary_df)
    st.markdown("---")
    ui.quality_table_cards(summary_df, checks_df)

    st.markdown("---")
    all_tables = summary_df["tablo"].tolist()
    selected_table = st.selectbox("Tablo seç (45 günlük satır sayısı trendi)", all_tables)
    band_df = quality.row_count_band(
        table_stats_df, selected_table, config["sla"]["satir_sapma_yuzde"]
    )
    ui.row_count_trend_chart(band_df, selected_table)
