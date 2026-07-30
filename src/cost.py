"""Maliyet KPI hesaplamaları: seçili dönem metrikleri ve önceki eşit
uzunluktaki döneme göre delta."""

from datetime import date, timedelta

import pandas as pd


def filter_jobs(
    df: pd.DataFrame,
    start: date,
    end: date,
    users: list = None,
    labels: list = None,
) -> pd.DataFrame:
    mask = (df["creation_time"].dt.date >= start) & (df["creation_time"].dt.date <= end)
    if users:
        mask &= df["user_email"].isin(users)
    if labels:
        mask &= df["labels"].isin(labels)
    return df[mask]


def compute_kpis(df: pd.DataFrame, fiyat_tib_usd: float, usd_try: float) -> dict:
    query_df = df[df["job_type"] == "QUERY"]
    total_billed = query_df["total_bytes_billed"].fillna(0).sum()
    total_processed = query_df["total_bytes_processed"].fillna(0).sum()
    maliyet_usd = total_billed / (2**40) * fiyat_tib_usd
    job_sayisi = len(query_df)
    cache_orani = (query_df["cache_hit"] == True).mean() if job_sayisi else 0.0  # noqa: E712

    return {
        "maliyet_usd": maliyet_usd,
        "maliyet_try": maliyet_usd * usd_try,
        "taranan_tib": total_processed / (2**40),
        "cache_orani": cache_orani,
        "job_sayisi": job_sayisi,
    }


def kpis_with_delta(
    jobs_df: pd.DataFrame,
    start: date,
    end: date,
    fiyat_tib_usd: float,
    usd_try: float,
    users: list = None,
    labels: list = None,
) -> tuple:
    """Seçili dönem KPI'ları + önceki eşit uzunluktaki döneme göre delta."""
    current = filter_jobs(jobs_df, start, end, users, labels)
    duration_days = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=duration_days - 1)
    previous = filter_jobs(jobs_df, prev_start, prev_end, users, labels)

    cur_kpi = compute_kpis(current, fiyat_tib_usd, usd_try)
    prev_kpi = compute_kpis(previous, fiyat_tib_usd, usd_try)
    deltas = {k: cur_kpi[k] - prev_kpi[k] for k in cur_kpi}
    return cur_kpi, deltas


def daily_cost_trend(df: pd.DataFrame, fiyat_tib_usd: float) -> pd.DataFrame:
    query_df = df[df["job_type"] == "QUERY"].copy()
    query_df["gun"] = query_df["creation_time"].dt.date
    daily = query_df.groupby("gun").agg(
        faturalanan_bytes=("total_bytes_billed", "sum"),
    ).reset_index()
    daily["maliyet_usd"] = daily["faturalanan_bytes"] / (2**40) * fiyat_tib_usd
    daily = daily.sort_values("gun")
    daily["hareketli_ortalama_7g"] = daily["maliyet_usd"].rolling(7, min_periods=1).mean()
    return daily


def cost_by_user(df: pd.DataFrame, fiyat_tib_usd: float) -> pd.DataFrame:
    query_df = df[df["job_type"] == "QUERY"].copy()
    grp = query_df.groupby("user_email").agg(
        faturalanan_bytes=("total_bytes_billed", "sum"),
        job_sayisi=("job_id", "count"),
    ).reset_index()
    grp["maliyet_usd"] = grp["faturalanan_bytes"] / (2**40) * fiyat_tib_usd
    return grp.sort_values("maliyet_usd", ascending=False)


def cost_by_table(df: pd.DataFrame, fiyat_tib_usd: float) -> pd.DataFrame:
    query_df = df[(df["job_type"] == "QUERY") & (df["referenced_tables"].fillna("") != "")]
    rows = []
    for row in query_df.itertuples():
        tables = row.referenced_tables.split(",")
        processed_share = (row.total_bytes_processed or 0) / max(len(tables), 1)
        for t in tables:
            rows.append({"tablo": t, "bytes_processed": processed_share})
    if not rows:
        return pd.DataFrame(columns=["tablo", "toplam_maliyet_usd"])
    table_df = pd.DataFrame(rows)
    grp = table_df.groupby("tablo").agg(bytes_processed=("bytes_processed", "sum")).reset_index()
    grp["toplam_maliyet_usd"] = grp["bytes_processed"] / (2**40) * fiyat_tib_usd
    return grp.sort_values("toplam_maliyet_usd", ascending=False)


def top_queries(df: pd.DataFrame, fiyat_tib_usd: float, n: int = 20) -> pd.DataFrame:
    query_df = df[df["job_type"] == "QUERY"].copy()
    query_df["maliyet_usd"] = query_df["total_bytes_billed"].fillna(0) / (2**40) * fiyat_tib_usd
    return query_df.sort_values("maliyet_usd", ascending=False).head(n)
