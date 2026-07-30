"""DuckDB bağlantı katmanı: parquet'leri view olarak açar, sql/duckdb/
altındaki sorguları parametreleyip DataFrame olarak döndürür."""

import duckdb
import pandas as pd
import yaml

JOBS_PARQUET = "data/jobs.parquet"
TABLE_STATS_PARQUET = "data/table_stats.parquet"
SQL_DIR = "sql/duckdb"
CONFIG_PATH = "config.yaml"


def get_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database=":memory:")
    con.execute(f"CREATE VIEW jobs AS SELECT * FROM read_parquet('{JOBS_PARQUET}')")
    con.execute(f"CREATE VIEW table_stats AS SELECT * FROM read_parquet('{TABLE_STATS_PARQUET}')")
    return con


def get_config(path: str = CONFIG_PATH) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_sql(dosya_adi: str, con: duckdb.DuckDBPyConnection = None, **params) -> pd.DataFrame:
    """sql/duckdb/{dosya_adi}.sql dosyasını okur, {param} yer tutucularını
    doldurur ve sonucu DataFrame olarak döndürür."""
    own_connection = con is None
    if own_connection:
        con = get_connection()
    with open(f"{SQL_DIR}/{dosya_adi}.sql", "r", encoding="utf-8") as f:
        sql = f.read()
    sql = sql.format(**params)
    return con.execute(sql).fetchdf()


if __name__ == "__main__":
    config = get_config()
    con = get_connection()
    params = {
        "fiyat_tib_usd": config["fiyat_tib_usd"],
        "start_date": "2026-06-16",
        "end_date": "2026-07-30",
    }
    for name in ["daily_cost", "cost_by_user", "top_queries", "table_scan_profile"]:
        print(f"=== {name} ===")
        df = run_sql(name, con=con, **params)
        print(df.head(5).to_string())
        print()
