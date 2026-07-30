"""Sentetik BigQuery INFORMATION_SCHEMA.JOBS + tablo istatistiği üreteci.

Kolon adları gerçek BigQuery INFORMATION_SCHEMA.JOBS şemasıyla birebir
uyumludur (bkz. 01-MIMARI.md bölüm 2). Çıktı: data/jobs.parquet ve
data/table_stats.parquet. seed=42 ile her çalıştırmada aynı sonucu üretir.

Kurgu: "tabii" benzeri bir streaming platformunun BI ekibi. 6 kullanıcı,
45 gün, ~4000 job. İçine 5 bilinçli maliyet antipattern'i ve 3 bilinçli
veri kalitesi anomalisi gömülüdür (bkz. 00-PLAN.md bölüm 4).
"""

import math
import random
import string
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

SEED = 42
PROJECT_ID = "tabii-analytics-prod"
DAYS = 45
END_DATE = datetime(2026, 7, 30, 0, 0, 0)
START_DATE = END_DATE - timedelta(days=DAYS - 1)

TEN_MB = 10 * 1024 * 1024
GB = 1024**3
TB = 1024**4

OUT_JOBS = "data/jobs.parquet"
OUT_TABLE_STATS = "data/table_stats.parquet"

USERS = {
    "looker_sa": "looker-sa@tabii-analytics-prod.iam.gserviceaccount.com",
    "dataform_sa": "dataform-sa@tabii-analytics-prod.iam.gserviceaccount.com",
    "analyst1": "ayse.yilmaz@tabii.com",
    "analyst2": "mehmet.demir@tabii.com",
    "analyst3": "zeynep.kaya@tabii.com",
    "engineer": "can.ozturk@tabii.com",
}
ANALYSTS = ["analyst1", "analyst2", "analyst3"]

TABLES = {
    "raw.events_raw": {"partitioned": True, "partition_col": "event_date", "full_bytes": 8 * TB},
    "raw.playback_log": {"partitioned": True, "partition_col": "log_date", "full_bytes": 2 * TB},
    "mart.daily_content_agg": {"partitioned": True, "partition_col": "agg_date", "full_bytes": 40 * GB},
    "mart.retention_cohort": {"partitioned": False, "partition_col": None, "full_bytes": 12 * GB},
    "dim.content_dim": {"partitioned": False, "partition_col": None, "full_bytes": 800 * (1024**2)},
    "dim.user_dim": {"partitioned": False, "partition_col": None, "full_bytes": 3 * GB},
}

CONTENT_TYPES = ["dizi", "film", "belgesel", "yerli_yapim"]
DEVICE_TYPES = ["mobile", "tv", "web", "tablet"]
DASHBOARDS = ["ana_sayfa_widget", "mobil_ozet", "tv_app_paneli", "haftalik_rapor"]

ERROR_MESSAGES = [
    "Query exceeded resource limits",
    "Not found: Table tabii-analytics-prod:raw.events_raw was not found",
    "Syntax error: Unexpected keyword FORM at [3:1]",
    "Resources exceeded during query execution: The query could not be executed within the requested resources",
]


def fq(table_key: str) -> str:
    return f"`{PROJECT_ID}.{table_key}`"


def random_hex(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.hexdigits.lower()[:16]) for _ in range(n))


def bill_bytes(processed: int, cache_hit: bool) -> int:
    if cache_hit:
        return 0
    return math.ceil(processed / TEN_MB) * TEN_MB


class JobFactory:
    """job_id + zamanlama gibi ortak alanları üretir, satırları biriktirir."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.rows = []

    def add(
        self,
        creation_time,
        user_key,
        query,
        referenced_tables,
        processed_bytes,
        cache_hit,
        labels,
        statement_type="SELECT",
        destination_table=None,
        duration_seconds=None,
    ):
        rng = self.rng
        job_id = f"bquxjob_{random_hex(rng, 16)}"
        billed = bill_bytes(processed_bytes, cache_hit)
        if duration_seconds is None:
            duration_seconds = max(0.4, processed_bytes / GB * rng.uniform(0.15, 0.6))
        start_time = creation_time + timedelta(milliseconds=rng.randint(50, 800))
        is_running = rng.random() < 0.01
        end_time = None if is_running else start_time + timedelta(seconds=duration_seconds)
        state = "RUNNING" if is_running else "DONE"
        has_error = (not is_running) and rng.random() < 0.03
        error_result = rng.choice(ERROR_MESSAGES) if has_error else None
        slot_ms = int(processed_bytes / (1024 * 1024) * rng.uniform(20, 90))

        self.rows.append(
            {
                "job_id": job_id,
                "project_id": PROJECT_ID,
                "user_email": USERS[user_key],
                "job_type": "QUERY",
                "statement_type": statement_type,
                "creation_time": creation_time,
                "start_time": start_time,
                "end_time": end_time,
                "state": state,
                "error_result": error_result,
                "query": query,
                "total_bytes_processed": int(processed_bytes),
                "total_bytes_billed": int(billed) if not is_running else None,
                "total_slot_ms": slot_ms,
                "cache_hit": bool(cache_hit) if not is_running else None,
                "destination_table": destination_table,
                "referenced_tables": ",".join(referenced_tables),
                "labels": labels,
            }
        )


def daytime(day_index: int, hour: int, minute: int, rng: random.Random) -> datetime:
    return START_DATE + timedelta(days=day_index, hours=hour, minutes=minute, seconds=rng.randint(0, 59))


# ---------------------------------------------------------------------------
# 5 bilinçli maliyet antipattern'i
# ---------------------------------------------------------------------------

def gen_pattern1_looker_select_star(rng: random.Random, factory: JobFactory):
    """Looker Studio, aktif saatlerde 15 dk'da bir events_raw'a partition
    filtresiz SELECT * atıyor. select_star + no_partition_filter kurallarını
    tetikler."""
    slots = list(range(9 * 60, 14 * 60, 15))  # 09:00-14:00, 15 dk grid
    query = (
        "SELECT *\n"
        "FROM {t}\n"
        "WHERE event_type IN ('play_start', 'play_complete', 'pause', 'seek')\n"
        "ORDER BY event_timestamp DESC\n"
        "LIMIT 10000"
    ).format(t=fq("raw.events_raw"))
    for day in range(DAYS):
        chosen = rng.sample(slots, k=rng.randint(17, 20))
        for m in chosen:
            ts = daytime(day, m // 60, m % 60, rng)
            processed = rng.uniform(150, 450) * GB
            factory.add(
                creation_time=ts,
                user_key="looker_sa",
                query=query,
                referenced_tables=["raw.events_raw"],
                processed_bytes=processed,
                cache_hit=False,
                labels="looker_studio",
            )


def gen_pattern2_analyst_adhoc_full_scan(rng: random.Random, factory: JobFactory):
    """Bir analist günde 3-4 kez events_raw'u tam tarayan ad-hoc sorgu
    çalıştırıyor (hata araştırması). no_partition_filter + expensive_adhoc."""
    query_tpl = (
        "-- {analyst} - oynatma hatalarini arastiriyor\n"
        "WITH playback_errors AS (\n"
        "  SELECT\n"
        "    user_id,\n"
        "    content_id,\n"
        "    device_type,\n"
        "    event_timestamp,\n"
        "    error_code\n"
        "  FROM {t}\n"
        "  WHERE event_type = 'playback_error'\n"
        "    AND error_code IS NOT NULL\n"
        ")\n"
        "SELECT\n"
        "  content_id,\n"
        "  device_type,\n"
        "  COUNT(*) AS hata_sayisi,\n"
        "  COUNT(DISTINCT user_id) AS etkilenen_kullanici\n"
        "FROM playback_errors\n"
        "GROUP BY content_id, device_type\n"
        "ORDER BY hata_sayisi DESC\n"
        "LIMIT {limit}"
    )
    analyst = "analyst2"  # tek bir analist tekrarlayan davranış sergiliyor
    for day in range(DAYS):
        n = rng.randint(3, 4)
        hours = rng.sample(range(9, 19), k=min(n, 10))
        for h in hours:
            ts = daytime(day, h, rng.randint(0, 59), rng)
            query = query_tpl.format(analyst=USERS[analyst], t=fq("raw.events_raw"), limit=rng.choice([100, 200, 500]))
            processed = rng.uniform(800, 2500) * GB
            factory.add(
                creation_time=ts,
                user_key=analyst,
                query=query,
                referenced_tables=["raw.events_raw"],
                processed_bytes=processed,
                cache_hit=False,
                labels="adhoc",
                statement_type="SELECT",
            )


def gen_pattern3_oversampled_schedule(rng: random.Random, factory: JobFactory):
    """dataform-sa saatlik calisiyor ama mart.daily_content_agg gunde bir kez
    guncelleniyor. Sorgunun kendisi partition filtreli (agg_date), yani
    no_partition_filter tetiklemez -- sadece oversampled_schedule tetiklenir."""
    query = (
        "SELECT\n"
        "  content_id,\n"
        "  content_title,\n"
        "  content_type,\n"
        "  SUM(izlenme_sayisi) AS toplam_izlenme,\n"
        "  AVG(tamamlanma_orani) AS ort_tamamlanma_orani\n"
        "FROM {t}\n"
        "WHERE agg_date = CURRENT_DATE()\n"
        "GROUP BY content_id, content_title, content_type\n"
        "ORDER BY toplam_izlenme DESC\n"
        "LIMIT 50"
    ).format(t=fq("mart.daily_content_agg"))
    for day in range(DAYS):
        hours = rng.sample(range(24), k=20)  # 24 saatte 20'si -- gunde bir guncellenen kaynagi saatlik yoklar
        for h in hours:
            ts = daytime(day, h, rng.randint(0, 5), rng)
            processed = rng.uniform(2, 8) * GB
            cache_hit = rng.random() < 0.15
            factory.add(
                creation_time=ts,
                user_key="dataform_sa",
                query=query,
                referenced_tables=["mart.daily_content_agg"],
                processed_bytes=processed,
                cache_hit=cache_hit,
                labels="scheduled",
            )


def gen_pattern4_cache_miss_current_timestamp(rng: random.Random, factory: JobFactory):
    """CURRENT_TIMESTAMP() iceren sorgu her seferinde cache'i kaciriyor.
    repeated_identical kuralini tetikler (ayni normalize hash, cache_hit=false,
    cok tekrar)."""
    query = (
        "SELECT\n"
        "  content_id,\n"
        "  content_title,\n"
        "  COUNT(*) AS son_izlenme,\n"
        "  CURRENT_TIMESTAMP() AS hesaplama_zamani\n"
        "FROM {r} r\n"
        "JOIN {c} c USING (content_id)\n"
        "WHERE r.cohort_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)\n"
        "GROUP BY content_id, content_title\n"
        "ORDER BY son_izlenme DESC"
    ).format(r=fq("mart.retention_cohort"), c=fq("dim.content_dim"))
    for day in range(DAYS):
        hours = rng.sample(range(24), k=rng.randint(5, 7))
        for h in hours:
            ts = daytime(day, h, rng.randint(0, 59), rng)
            processed = rng.uniform(5, 20) * GB
            factory.add(
                creation_time=ts,
                user_key="engineer",
                query=query,
                referenced_tables=["mart.retention_cohort", "dim.content_dim"],
                processed_bytes=processed,
                cache_hit=False,
                labels="scheduled",
            )


def gen_pattern5_duplicate_cte_dashboards(rng: random.Random, factory: JobFactory):
    """Ayni CTE, 4 farkli dashboard'da kopyala-yapistir. Sadece LIMIT ve
    yorum degisiyor -- normalize sonrasi ayni hash. repeated_identical."""
    query_tpl = (
        "-- {dash} icerik performans widgeti\n"
        "WITH icerik_metrikleri AS (\n"
        "  SELECT\n"
        "    c.content_id,\n"
        "    c.content_title,\n"
        "    c.content_type,\n"
        "    COUNT(DISTINCT e.user_id) AS izleyici_sayisi,\n"
        "    AVG(e.completion_ratio) AS ort_tamamlanma\n"
        "  FROM {p} e\n"
        "  JOIN {c} c ON e.content_id = c.content_id\n"
        "  WHERE e.log_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)\n"
        "  GROUP BY c.content_id, c.content_title, c.content_type\n"
        ")\n"
        "SELECT *\n"
        "FROM icerik_metrikleri\n"
        "ORDER BY izleyici_sayisi DESC\n"
        "LIMIT {limit}"
    )
    limits = {"ana_sayfa_widget": 10, "mobil_ozet": 20, "tv_app_paneli": 15, "haftalik_rapor": 50}
    for day in range(DAYS):
        for dash in DASHBOARDS:
            n_runs = rng.randint(1, 2)
            for _ in range(n_runs):
                h = rng.randint(6, 23)
                ts = daytime(day, h, rng.randint(0, 59), rng)
                query = query_tpl.format(dash=dash, p=fq("raw.playback_log"), c=fq("dim.content_dim"), limit=limits[dash])
                processed = rng.uniform(10, 50) * GB
                factory.add(
                    creation_time=ts,
                    user_key="looker_sa",
                    query=query,
                    referenced_tables=["raw.playback_log", "dim.content_dim"],
                    processed_bytes=processed,
                    cache_hit=False,
                    labels="looker_studio",
                )


# ---------------------------------------------------------------------------
# Sağlıklı job'lar
# ---------------------------------------------------------------------------

def gen_healthy_jobs(rng: random.Random, factory: JobFactory, count: int):
    templates = [
        {
            "user": "analyst1",
            "labels": "adhoc",
            "table": "raw.events_raw",
            "refs": ["raw.events_raw"],
            "bytes": (5, 40),
            "sql": (
                "SELECT\n"
                "  device_type,\n"
                "  COUNT(DISTINCT user_id) AS gunluk_aktif_kullanici\n"
                "FROM {t}\n"
                "WHERE event_date = DATE_SUB(CURRENT_DATE(), INTERVAL {d} DAY)\n"
                "  AND event_type = 'play_start'\n"
                "GROUP BY device_type\n"
                "ORDER BY gunluk_aktif_kullanici DESC"
            ),
        },
        {
            "user": "analyst3",
            "labels": "adhoc",
            "table": "raw.playback_log",
            "refs": ["raw.playback_log", "dim.content_dim"],
            "bytes": (2, 15),
            "sql": (
                "SELECT\n"
                "  c.content_type,\n"
                "  AVG(p.completion_ratio) AS ort_tamamlanma_orani\n"
                "FROM {t} p\n"
                "JOIN {t2} c ON p.content_id = c.content_id\n"
                "WHERE p.log_date >= DATE_SUB(CURRENT_DATE(), INTERVAL {d} DAY)\n"
                "GROUP BY c.content_type\n"
                "ORDER BY ort_tamamlanma_orani DESC"
            ),
        },
        {
            "user": "dataform_sa",
            "labels": "dataform",
            "table": "mart.daily_content_agg",
            "refs": ["mart.daily_content_agg"],
            "bytes": (0.5, 3),
            "sql": (
                "CREATE TABLE `{dest}` AS\n"
                "SELECT\n"
                "  content_id,\n"
                "  content_title,\n"
                "  content_type,\n"
                "  SUM(izlenme_sayisi) AS toplam_izlenme\n"
                "FROM {t}\n"
                "WHERE agg_date = DATE_SUB(CURRENT_DATE(), INTERVAL {d} DAY)\n"
                "GROUP BY content_id, content_title, content_type"
            ),
            "statement_type": "CREATE_TABLE_AS_SELECT",
            "destination": "mart.top_content_daily",
        },
        {
            "user": "engineer",
            "labels": "scheduled",
            "table": "mart.retention_cohort",
            "refs": ["mart.retention_cohort"],
            "bytes": (1, 8),
            "sql": (
                "SELECT\n"
                "  cohort_date,\n"
                "  COUNT(DISTINCT user_id) AS kohort_buyuklugu,\n"
                "  SUM(CASE WHEN retained_flag THEN 1 ELSE 0 END) / COUNT(*) AS elde_tutma_orani\n"
                "FROM {t}\n"
                "WHERE cohort_date >= DATE_SUB(CURRENT_DATE(), INTERVAL {d} DAY)\n"
                "GROUP BY cohort_date\n"
                "ORDER BY cohort_date"
            ),
        },
        {
            "user": "analyst2",
            "labels": "adhoc",
            "table": "dim.user_dim",
            "refs": ["dim.user_dim"],
            "bytes": (0.3, 2),
            "sql": (
                "SELECT\n"
                "  plan_type,\n"
                "  region,\n"
                "  COUNT(*) AS kullanici_sayisi\n"
                "FROM {t}\n"
                "WHERE is_active = TRUE\n"
                "GROUP BY plan_type, region\n"
                "ORDER BY kullanici_sayisi DESC"
            ),
        },
        {
            "user": "engineer",
            "labels": "scheduled",
            "table": "raw.events_raw",
            "refs": ["raw.events_raw", "dim.content_dim"],
            "bytes": (8, 60),
            "sql": (
                "SELECT\n"
                "  c.content_type,\n"
                "  e.device_type,\n"
                "  COUNT(*) AS oynatma_sayisi\n"
                "FROM {t} e\n"
                "JOIN {t2} c ON e.content_id = c.content_id\n"
                "WHERE e.event_date = DATE_SUB(CURRENT_DATE(), INTERVAL {d} DAY)\n"
                "  AND e.event_type = 'play_complete'\n"
                "GROUP BY c.content_type, e.device_type"
            ),
        },
    ]

    for _ in range(count):
        tpl = rng.choice(templates)
        day = rng.randint(0, DAYS - 1)
        h = rng.randint(6, 23)
        ts = daytime(day, h, rng.randint(0, 59), rng)
        d_offset = rng.randint(1, 7)
        sql = tpl["sql"].format(
            t=fq(tpl["table"]),
            t2=fq(tpl["refs"][1]) if len(tpl["refs"]) > 1 else "",
            d=d_offset,
            dest=fq(tpl.get("destination", "")) if tpl.get("destination") else "",
        )
        lo, hi = tpl["bytes"]
        processed = rng.uniform(lo, hi) * GB
        cache_hit = rng.random() < 0.35
        factory.add(
            creation_time=ts,
            user_key=tpl["user"],
            query=sql,
            referenced_tables=tpl["refs"],
            processed_bytes=processed,
            cache_hit=cache_hit,
            labels=tpl["labels"],
            statement_type=tpl.get("statement_type", "SELECT"),
            destination_table=tpl.get("destination"),
        )


def gen_load_export_jobs(rng: random.Random, count_load: int, count_export: int):
    rows = []
    load_targets = ["raw.events_raw", "raw.playback_log", "dim.user_dim", "dim.content_dim"]
    for _ in range(count_load):
        day = rng.randint(0, DAYS - 1)
        ts = daytime(day, rng.randint(1, 5), rng.randint(0, 59), rng)
        dest = rng.choice(load_targets)
        processed = rng.uniform(0.5, 5) * GB
        job_id = f"bquxjob_{random_hex(rng, 16)}"
        start = ts + timedelta(seconds=1)
        dur = rng.uniform(20, 300)
        rows.append(
            {
                "job_id": job_id,
                "project_id": PROJECT_ID,
                "user_email": USERS["engineer"],
                "job_type": "LOAD",
                "statement_type": None,
                "creation_time": ts,
                "start_time": start,
                "end_time": start + timedelta(seconds=dur),
                "state": "DONE",
                "error_result": None,
                "query": None,
                "total_bytes_processed": int(processed),
                "total_bytes_billed": 0,
                "total_slot_ms": int(processed / (1024 * 1024) * rng.uniform(5, 15)),
                "cache_hit": False,
                "destination_table": dest,
                "referenced_tables": "",
                "labels": "load",
            }
        )
    for _ in range(count_export):
        day = rng.randint(0, DAYS - 1)
        ts = daytime(day, rng.randint(20, 23), rng.randint(0, 59), rng)
        src = rng.choice(load_targets)
        processed = rng.uniform(0.1, 2) * GB
        job_id = f"bquxjob_{random_hex(rng, 16)}"
        start = ts + timedelta(seconds=1)
        dur = rng.uniform(10, 90)
        rows.append(
            {
                "job_id": job_id,
                "project_id": PROJECT_ID,
                "user_email": USERS["engineer"],
                "job_type": "EXPORT",
                "statement_type": None,
                "creation_time": ts,
                "start_time": start,
                "end_time": start + timedelta(seconds=dur),
                "state": "DONE",
                "error_result": None,
                "query": None,
                "total_bytes_processed": int(processed),
                "total_bytes_billed": 0,
                "total_slot_ms": int(processed / (1024 * 1024) * rng.uniform(5, 15)),
                "cache_hit": False,
                "destination_table": None,
                "referenced_tables": src,
                "labels": "export",
            }
        )
    return rows


# ---------------------------------------------------------------------------
# table_stats + 3 bilinçli kalite anomalisi
# ---------------------------------------------------------------------------

def gen_table_stats(rng: random.Random) -> pd.DataFrame:
    baselines = {
        "raw.events_raw": {"row_count": 45_000_000, "null_key": 0.01},
        "raw.playback_log": {"row_count": 12_000_000, "null_key": 0.008},
        "mart.daily_content_agg": {"row_count": 8_000, "null_key": 0.0},
        "mart.retention_cohort": {"row_count": 3_000, "null_key": 0.005},
        "dim.content_dim": {"row_count": 1_200, "null_key": 0.0},
        "dim.user_dim": {"row_count": 900_000, "null_key": 0.015},
    }

    playback_drop_day = 30  # gomulu anomali: %60 dusuk row_count
    user_dim_null_spike_start = DAYS - 5  # gomulu anomali: son 5 gunde null_rate 0.12

    rows = []
    for table_key, base in baselines.items():
        dataset_id, table_id = table_key.split(".")
        for day in range(DAYS):
            snapshot_date = (START_DATE + timedelta(days=day)).date()
            noise = rng.uniform(0.97, 1.03)
            row_count = int(base["row_count"] * noise)

            if table_key == "raw.playback_log" and day == playback_drop_day:
                row_count = int(base["row_count"] * 0.40)  # %60 dusus

            size_bytes = int(TABLES[table_key]["full_bytes"] * rng.uniform(0.96, 1.04))

            null_rate = base["null_key"] * rng.uniform(0.8, 1.2)
            if table_key == "dim.user_dim" and day >= user_dim_null_spike_start:
                null_rate = rng.uniform(0.11, 0.13)  # null patlamasi

            last_modified = datetime.combine(snapshot_date, datetime.min.time()) + timedelta(
                hours=rng.randint(1, 6), minutes=rng.randint(0, 59)
            )
            if table_key == "mart.daily_content_agg" and day >= DAYS - 2:
                # son 2 gundur guncellenmemis (tazelik ihlali): last_modified_time donuyor
                frozen_date = START_DATE + timedelta(days=DAYS - 3)
                last_modified = frozen_date.replace(hour=3, minute=15)

            rows.append(
                {
                    "snapshot_date": snapshot_date,
                    "dataset_id": dataset_id,
                    "table_id": table_id,
                    "row_count": row_count,
                    "size_bytes": size_bytes,
                    "last_modified_time": last_modified,
                    "null_rate_key_column": round(null_rate, 4),
                    "duplicate_pk_count": 0,
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    random.seed(SEED)
    np.random.seed(SEED)
    rng = random.Random(SEED)

    factory = JobFactory(rng)
    gen_pattern1_looker_select_star(rng, factory)
    gen_pattern2_analyst_adhoc_full_scan(rng, factory)
    gen_pattern3_oversampled_schedule(rng, factory)
    gen_pattern4_cache_miss_current_timestamp(rng, factory)
    gen_pattern5_duplicate_cte_dashboards(rng, factory)

    n_pattern_jobs = len(factory.rows)
    n_healthy = max(0, 3900 - n_pattern_jobs)
    gen_healthy_jobs(rng, factory, n_healthy)

    load_export_rows = gen_load_export_jobs(rng, count_load=80, count_export=20)

    jobs_df = pd.DataFrame(factory.rows + load_export_rows)
    jobs_df = jobs_df.sort_values("creation_time").reset_index(drop=True)

    import os

    os.makedirs("data", exist_ok=True)
    jobs_df.to_parquet(OUT_JOBS, index=False)

    table_stats_df = gen_table_stats(rng)
    table_stats_df.to_parquet(OUT_TABLE_STATS, index=False)

    print("=== QueryLedger sentetik veri özeti ===")
    print(f"jobs.parquet: {len(jobs_df)} satır")
    print(f"  QUERY: {(jobs_df.job_type == 'QUERY').sum()}  LOAD: {(jobs_df.job_type == 'LOAD').sum()}  EXPORT: {(jobs_df.job_type == 'EXPORT').sum()}")
    print(f"  Tarih aralığı: {jobs_df.creation_time.min()} -> {jobs_df.creation_time.max()}")
    print(f"  cache_hit oranı: {jobs_df.cache_hit.mean():.2%}")
    print(f"  error_result dolu: {jobs_df.error_result.notna().mean():.2%}")
    print("  labels dağılımı:")
    print(jobs_df.labels.value_counts().to_string())
    print()
    print(f"table_stats.parquet: {len(table_stats_df)} satır ({DAYS} gün x {len(TABLES)} tablo)")
    print("Gömülü anomaliler:")
    print("  - mart.daily_content_agg: son 2 gün last_modified_time donuk (tazelik ihlali)")
    print("  - raw.playback_log: gün", playback_drop_day_str(), "row_count %60 düşük")
    print("  - dim.user_dim: son 5 günde null_rate_key_column ~0.12")


def playback_drop_day_str():
    d = START_DATE + timedelta(days=30)
    return d.date().isoformat()


if __name__ == "__main__":
    main()
