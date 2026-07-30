"""Streamlit UI bileşenleri: KPI şeridi, bulgular paneli, grafikler."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

SEVERITY_EMOJI = {"yuksek": "🔴", "orta": "🟡", "dusuk": "🟢"}
QUALITY_BADGE = {"hata": "🔴", "uyari": "🟡", "ok": "🟢"}


def kpi_strip(cur: dict, deltas: dict):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Dönem maliyeti (USD)",
        f"${cur['maliyet_usd']:,.2f}",
        delta=f"${deltas['maliyet_usd']:,.2f}",
        delta_color="inverse",
    )
    c2.metric(
        "Taranan TiB",
        f"{cur['taranan_tib']:,.2f}",
        delta=f"{deltas['taranan_tib']:,.2f}",
        delta_color="inverse",
    )
    c3.metric(
        "Cache isabet oranı",
        f"{cur['cache_orani']:.1%}",
        delta=f"{deltas['cache_orani']:.1%}",
    )
    c4.metric(
        "Job sayısı",
        f"{cur['job_sayisi']:,}",
        delta=f"{deltas['job_sayisi']:,}",
        delta_color="off",
    )


def findings_panel(findings: list):
    bulgular = [f for f in findings if f.tip == "bulgu"]
    uyarilar = [f for f in findings if f.tip == "uyari"]

    toplam_israf = sum(f.tahmini_aylik_israf_usd for f in bulgular)
    st.subheader(f"⚠ Bulgular — tespit edilen aylık iyileştirme potansiyeli: ${toplam_israf:,.2f}")

    for f in bulgular:
        emoji = SEVERITY_EMOJI.get(f.siddet, "⚪")
        with st.expander(f"{emoji} {f.ad} — {f.job_sayisi} job — ~${f.tahmini_aylik_israf_usd:,.2f}/ay"):
            st.write(f.aciklama)
            st.markdown(f"**Öneri:** {f.oneri}")
            if f.ornek_query:
                st.code(f.ornek_query, language="sql")

    if uyarilar:
        st.markdown("---")
        st.markdown("**Uyarı tipi bulgular** (tasarruf oranı otomatik hesaplanamaz)")
        for f in uyarilar:
            emoji = SEVERITY_EMOJI.get(f.siddet, "⚪")
            with st.expander(f"{emoji} {f.ad} — {f.job_sayisi} job"):
                st.write(f.aciklama)
                st.markdown(f"**Öneri:** {f.oneri}")
                if f.ornek_query:
                    st.code(f.ornek_query, language="sql")


def daily_trend_chart(daily_df):
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(x=daily_df["gun"], y=daily_df["maliyet_usd"], mode="lines", name="Günlük maliyet")
    )
    fig.add_trace(
        go.Scatter(
            x=daily_df["gun"],
            y=daily_df["hareketli_ortalama_7g"],
            mode="lines",
            name="7 günlük hareketli ortalama",
            line=dict(dash="dash"),
        )
    )
    fig.update_layout(title="Günlük maliyet trendi", xaxis_title="Gün", yaxis_title="USD")
    st.plotly_chart(fig, use_container_width=True)


def user_cost_bar(df):
    fig = go.Figure(
        go.Bar(
            x=df["maliyet_usd"],
            y=df["user_email"],
            orientation="h",
        )
    )
    fig.update_layout(
        title="Kullanıcı bazında maliyet",
        xaxis_title="USD",
        yaxis=dict(autorange="reversed"),
    )
    st.plotly_chart(fig, use_container_width=True)


def table_cost_chart(df):
    fig = go.Figure(
        go.Bar(
            x=df["toplam_maliyet_usd"],
            y=df["tablo"],
            orientation="h",
        )
    )
    fig.update_layout(
        title="Tablo bazında tarama maliyeti",
        xaxis_title="USD",
        yaxis=dict(autorange="reversed"),
    )
    st.plotly_chart(fig, use_container_width=True)


def top_queries_table(df):
    display_df = df[["job_id", "user_email", "creation_time", "maliyet_usd", "query"]].copy()
    display_df["sorgu_kisa"] = display_df["query"].fillna("").str.slice(0, 80) + "..."
    st.dataframe(
        display_df[["job_id", "user_email", "creation_time", "maliyet_usd", "sorgu_kisa"]],
        use_container_width=True,
        hide_index=True,
    )

    if len(df) == 0:
        return
    selected_job = st.selectbox("Tam sorguyu görmek için job seç", df["job_id"].tolist())
    selected_query = df.loc[df["job_id"] == selected_job, "query"].iloc[0]
    st.code(selected_query, language="sql")


def quality_summary(summary_df):
    counts = summary_df["en_kotu_durum"].value_counts()
    c1, c2, c3 = st.columns(3)
    c1.metric("🟢 Sağlıklı", int(counts.get("ok", 0)))
    c2.metric("🟡 Uyarıda", int(counts.get("uyari", 0)))
    c3.metric("🔴 Hatada", int(counts.get("hata", 0)))


def quality_table_cards(summary_df, checks_df):
    for row in summary_df.itertuples():
        badge = QUALITY_BADGE.get(row.en_kotu_durum, "⚪")
        sapma = f"%{row.satir_sapma_yuzde:.1f}" if pd.notna(row.satir_sapma_yuzde) else "—"
        with st.expander(
            f"{badge} {row.tablo} — satır: {row.row_count:,} (7g ort. sapma {sapma}) — "
            f"son güncelleme: {row.last_modified_time}"
        ):
            detail = checks_df[checks_df["tablo"] == row.tablo][
                ["kontrol_adi", "durum", "deger", "esik", "mesaj"]
            ]
            st.dataframe(detail, use_container_width=True, hide_index=True)


def row_count_trend_chart(band_df, tablo: str):
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=band_df["snapshot_date"], y=band_df["band_ust"],
            mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=band_df["snapshot_date"], y=band_df["band_alt"],
            mode="lines", line=dict(width=0), fill="tonexty",
            fillcolor="rgba(192,57,43,0.12)", name="±eşik bandı",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=band_df["snapshot_date"], y=band_df["row_count"],
            mode="lines", name="Satır sayısı",
        )
    )
    anomalies = band_df[band_df["anomali"]]
    if len(anomalies):
        fig.add_trace(
            go.Scatter(
                x=anomalies["snapshot_date"], y=anomalies["row_count"],
                mode="markers", marker=dict(color="#c0392b", size=10, symbol="x"),
                name="Anomali",
            )
        )
    fig.update_layout(title=f"{tablo} — 45 günlük satır sayısı trendi", xaxis_title="Gün", yaxis_title="Satır sayısı")
    st.plotly_chart(fig, use_container_width=True)
