"""Kural motoru: sorgu normalizasyonu, partition filtresi tespiti ve
antipattern kontrolleri. 01-MIMARI.md bölüm 4'ü takip eder."""

import hashlib
import re
from dataclasses import dataclass, field
from typing import List, Optional

import pandas as pd
import yaml

RULES_PATH = "rules.yaml"
CONFIG_PATH = "config.yaml"

PARTITION_COLUMNS = {
    "raw.events_raw": "event_date",
    "raw.playback_log": "log_date",
    "mart.daily_content_agg": "agg_date",
}

LARGE_TABLES = {"raw.events_raw", "raw.playback_log"}

_COMMENT_RE = re.compile(r"--.*?$|/\*.*?\*/", re.MULTILINE | re.DOTALL)
_STRING_LITERAL_RE = re.compile(r"'[^']*'")
_NUMBER_LITERAL_RE = re.compile(r"\b\d+(\.\d+)?\b")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_query(sql: Optional[str]) -> str:
    """Yorumları siler, string/sayı literallerini nötrler, whitespace'i
    tekler ve lowercase yapar. Aynı şablona sahip sorgular aynı sonucu üretir."""
    if not sql:
        return ""
    s = _COMMENT_RE.sub(" ", sql)
    s = _STRING_LITERAL_RE.sub("'?'", s)
    s = _NUMBER_LITERAL_RE.sub("?", s)
    s = _WHITESPACE_RE.sub(" ", s).strip().lower()
    return s


def query_fingerprint(sql: Optional[str]) -> str:
    normalized = normalize_query(sql)
    return hashlib.md5(normalized.encode("utf-8")).hexdigest()[:12]


def has_partition_filter(sql: Optional[str], tablo: str) -> bool:
    """tablo partitionlı değilse kontrol dışıdır (True döner). Partitionlıysa
    partition kolonuna WHERE/AND içinde bir karşılaştırma var mı bakar."""
    col = PARTITION_COLUMNS.get(tablo)
    if col is None:
        return True
    if not sql:
        return False
    pattern = rf"\b{re.escape(col)}\b\s*(=|>=|<=|>|<|\bbetween\b|\bin\b)"
    return re.search(pattern, sql, re.IGNORECASE) is not None


def _referenced_table_list(referenced_tables: Optional[str]) -> List[str]:
    if not referenced_tables:
        return []
    return [t.strip() for t in referenced_tables.split(",") if t.strip()]


# ---------------------------------------------------------------------------
# Kural kontrol fonksiyonları — her biri eşleşen job_id listesi döndürür
# ---------------------------------------------------------------------------

def check_select_star(jobs_df: pd.DataFrame) -> List[str]:
    matches = []
    for row in jobs_df.itertuples():
        if row.job_type != "QUERY" or not row.query:
            continue
        if re.search(r"select\s+\*", row.query, re.IGNORECASE):
            tables = set(_referenced_table_list(row.referenced_tables))
            if tables & LARGE_TABLES:
                matches.append(row.job_id)
    return matches


def check_no_partition_filter(jobs_df: pd.DataFrame) -> List[str]:
    matches = []
    for row in jobs_df.itertuples():
        if row.job_type != "QUERY":
            continue
        tables = _referenced_table_list(row.referenced_tables)
        partitioned = [t for t in tables if t in PARTITION_COLUMNS]
        if not partitioned:
            continue
        if any(not has_partition_filter(row.query, t) for t in partitioned):
            matches.append(row.job_id)
    return matches


def check_repeated_identical(jobs_df: pd.DataFrame, min_tekrar: int = 10) -> List[str]:
    df = jobs_df[(jobs_df["job_type"] == "QUERY") & (jobs_df["cache_hit"] == False)].copy()  # noqa: E712
    if df.empty:
        return []
    df["fingerprint"] = df["query"].map(query_fingerprint)
    counts = df.groupby("fingerprint")["job_id"].transform("count")
    return df.loc[counts > min_tekrar, "job_id"].tolist()


def check_oversampled_schedule(jobs_df: pd.DataFrame, gunluk_esik: float = 10.0) -> List[str]:
    df = jobs_df[(jobs_df["job_type"] == "QUERY") & (jobs_df["labels"] == "scheduled")].copy()
    if df.empty:
        return []
    df["fingerprint"] = df["query"].map(query_fingerprint)
    df["gun"] = pd.to_datetime(df["creation_time"]).dt.date
    grp = df.groupby("fingerprint").agg(gun_sayisi=("gun", "nunique"), job_sayisi=("job_id", "count"))
    grp["gunluk_ortalama"] = grp["job_sayisi"] / grp["gun_sayisi"]
    flagged = grp.index[grp["gunluk_ortalama"] > gunluk_esik]
    return df.loc[df["fingerprint"].isin(flagged), "job_id"].tolist()


def check_expensive_adhoc(jobs_df: pd.DataFrame, esik_bytes: int = 500 * 1024**3) -> List[str]:
    df = jobs_df[(jobs_df["job_type"] == "QUERY") & (jobs_df["total_bytes_processed"] > esik_bytes)]
    return df["job_id"].tolist()


def check_cross_join_risk(jobs_df: pd.DataFrame) -> List[str]:
    matches = []
    join_re = re.compile(r"\bjoin\b", re.IGNORECASE)
    on_using_re = re.compile(r"\b(on|using)\b", re.IGNORECASE)
    for row in jobs_df.itertuples():
        if row.job_type != "QUERY" or not row.query:
            continue
        positions = [m.start() for m in join_re.finditer(row.query)]
        if not positions:
            continue
        for i, pos in enumerate(positions):
            end = positions[i + 1] if i + 1 < len(positions) else len(row.query)
            segment = row.query[pos:end]
            if not on_using_re.search(segment):
                matches.append(row.job_id)
                break
    return matches


CHECK_FUNCS = {
    "select_star": check_select_star,
    "no_partition_filter": check_no_partition_filter,
    "repeated_identical": check_repeated_identical,
    "oversampled_schedule": check_oversampled_schedule,
    "expensive_adhoc": check_expensive_adhoc,
    "cross_join_risk": check_cross_join_risk,
}


@dataclass
class Finding:
    kural_id: str
    ad: str
    siddet: str
    tip: str
    job_sayisi: int
    etkilenen_bytes: int
    tahmini_aylik_israf_usd: float
    tahmini_aylik_israf_try: float
    ornek_job_id: Optional[str]
    ornek_query: Optional[str]
    oneri: str
    aciklama: str = ""
    ilgili_job_idleri: List[str] = field(default_factory=list)


def _load_rules(rules_path: str = RULES_PATH) -> List[dict]:
    with open(rules_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_config(config_path: str = CONFIG_PATH) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_rules(
    jobs_df: pd.DataFrame,
    rules_path: str = RULES_PATH,
    config_path: str = CONFIG_PATH,
    fiyat_tib_usd: float = None,
    usd_try: float = None,
) -> List[Finding]:
    rules = _load_rules(rules_path)
    config = _load_config(config_path)
    fiyat_tib_usd = fiyat_tib_usd if fiyat_tib_usd is not None else config["fiyat_tib_usd"]
    usd_try = usd_try if usd_try is not None else config["usd_try"]

    span_days = max(1, (jobs_df["creation_time"].max() - jobs_df["creation_time"].min()).days + 1)
    scale_to_30 = 30 / span_days

    findings = []
    for rule in rules:
        check_func = CHECK_FUNCS[rule["id"]]
        job_ids = check_func(jobs_df)
        subset = jobs_df[jobs_df["job_id"].isin(job_ids)]

        etkilenen_bytes = int(subset["total_bytes_billed"].fillna(subset["total_bytes_processed"]).sum())
        tasarruf_orani = rule.get("tasarruf_orani")

        if tasarruf_orani is not None and len(subset) > 0:
            israf_bytes = etkilenen_bytes * tasarruf_orani
            aylik_israf_usd = israf_bytes / (2**40) * fiyat_tib_usd * scale_to_30
            aylik_israf_try = aylik_israf_usd * usd_try
        else:
            aylik_israf_usd = 0.0
            aylik_israf_try = 0.0

        ornek_job_id = None
        ornek_query = None
        if len(subset) > 0:
            ornek_row = subset.loc[subset["total_bytes_processed"].idxmax()]
            ornek_job_id = ornek_row["job_id"]
            ornek_query = ornek_row["query"]

        findings.append(
            Finding(
                kural_id=rule["id"],
                ad=rule["ad"],
                siddet=rule["siddet"],
                tip=rule.get("tip", "bulgu"),
                job_sayisi=len(subset),
                etkilenen_bytes=etkilenen_bytes,
                tahmini_aylik_israf_usd=aylik_israf_usd,
                tahmini_aylik_israf_try=aylik_israf_try,
                ornek_job_id=ornek_job_id,
                ornek_query=ornek_query,
                oneri=rule["oneri"],
                aciklama=rule["aciklama"],
                ilgili_job_idleri=job_ids,
            )
        )

    findings.sort(key=lambda f: f.tahmini_aylik_israf_usd, reverse=True)
    return findings


if __name__ == "__main__":
    from src.db import get_connection

    con = get_connection()
    jobs_df = con.execute("SELECT * FROM jobs").fetchdf()
    for finding in run_rules(jobs_df):
        print(
            f"[{finding.tip}] {finding.ad}: {finding.job_sayisi} job, "
            f"~${finding.tahmini_aylik_israf_usd:,.2f}/ay"
        )
