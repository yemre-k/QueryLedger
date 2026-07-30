"""FAZ 1'de src/generate.py içine gömülen 5 maliyet antipattern'inin
src/rules.py kural motoru tarafından tespit edildiğini doğrular."""

import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.rules import (  # noqa: E402
    check_expensive_adhoc,
    check_no_partition_filter,
    check_oversampled_schedule,
    check_repeated_identical,
    check_select_star,
)

JOBS_PARQUET = "data/jobs.parquet"


@pytest.fixture(scope="module")
def jobs_df():
    if not os.path.exists(JOBS_PARQUET):
        from src.generate import main as generate_main

        generate_main()
    return pd.read_parquet(JOBS_PARQUET)


def test_pattern1_looker_select_star_no_partition_filter(jobs_df):
    """looker-sa@ her 15 dk'da events_raw'a partition filtresiz SELECT * atıyor."""
    looker_jobs = jobs_df[
        (jobs_df["user_email"].str.startswith("looker-sa@"))
        & (jobs_df["referenced_tables"] == "raw.events_raw")
    ]
    assert len(looker_jobs) > 100, "looker-sa events_raw job'ları üretilmemiş"

    select_star_ids = set(check_select_star(jobs_df))
    no_partition_ids = set(check_no_partition_filter(jobs_df))

    looker_job_ids = set(looker_jobs["job_id"])
    assert looker_job_ids.issubset(select_star_ids)
    assert looker_job_ids.issubset(no_partition_ids)


def test_pattern2_analyst_adhoc_full_scan(jobs_df):
    """Bir analist günde birkaç kez events_raw'u tam tarayan ad-hoc sorgu koşuyor."""
    adhoc_jobs = jobs_df[
        jobs_df["query"].fillna("").str.contains("oynatma hatalarini arastiriyor")
    ]
    assert len(adhoc_jobs) > 50, "analist ad-hoc job'ları üretilmemiş"

    no_partition_ids = set(check_no_partition_filter(jobs_df))
    expensive_ids = set(check_expensive_adhoc(jobs_df))

    adhoc_job_ids = set(adhoc_jobs["job_id"])
    assert adhoc_job_ids.issubset(no_partition_ids)
    assert adhoc_job_ids.issubset(expensive_ids), "500GB üzeri tarama expensive_adhoc'u tetiklemeli"


def test_pattern3_oversampled_schedule(jobs_df):
    """dataform-sa günde bir güncellenen daily_content_agg'ı saatlik yokluyor."""
    scheduled_jobs = jobs_df[
        jobs_df["query"].fillna("").str.contains(r"agg_date = CURRENT_DATE\(\)", regex=True)
    ]
    assert len(scheduled_jobs) > 100, "oversampled schedule job'ları üretilmemiş"

    matched_ids = set(check_oversampled_schedule(jobs_df))
    scheduled_job_ids = set(scheduled_jobs["job_id"])
    assert scheduled_job_ids.issubset(matched_ids)


def test_pattern4_cache_miss_current_timestamp(jobs_df):
    """CURRENT_TIMESTAMP() içeren sorgu her seferinde cache'i kaçırıyor,
    repeated_identical tarafından yakalanmalı."""
    ts_jobs = jobs_df[jobs_df["query"].fillna("").str.contains("CURRENT_TIMESTAMP")]
    assert len(ts_jobs) > 50, "CURRENT_TIMESTAMP pattern'i üretilmemiş"
    assert (ts_jobs["cache_hit"].dropna() == False).all()  # noqa: E712

    matched_ids = set(check_repeated_identical(jobs_df))
    ts_job_ids = set(ts_jobs[ts_jobs["cache_hit"] == False]["job_id"])  # noqa: E712 -- RUNNING job'lar hariç
    assert ts_job_ids.issubset(matched_ids)


def test_pattern5_duplicate_cte_across_dashboards(jobs_df):
    """4 farklı dashboard'da tekrar eden aynı CTE, repeated_identical'ı tetiklemeli."""
    dash_jobs = jobs_df[
        (jobs_df["query"].fillna("").str.contains("icerik_metrikleri"))
        & (jobs_df["cache_hit"] == False)  # noqa: E712 -- RUNNING (cache_hit=None) job'lar hariç
    ]
    assert len(dash_jobs) > 50, "duplicate CTE dashboard pattern'i üretilmemiş"

    matched_ids = set(check_repeated_identical(jobs_df))
    dash_job_ids = set(dash_jobs["job_id"])
    assert dash_job_ids.issubset(matched_ids)
