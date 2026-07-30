-- BigQuery sürümü. DuckDB ikizinden farkı:
--   * FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
--   * creation_time filtresi zorunlu (partition pruning) — filtresiz sorgu tüm job geçmişini tarar
--   * referenced_tables burada ham ARRAY<STRUCT> olarak döner; DuckDB ikizinde virgüllü düz string
SELECT
  job_id,
  user_email,
  creation_time,
  total_bytes_billed,
  total_bytes_billed / POWER(2, 40) * {fiyat_tib_usd} AS maliyet_usd,
  query,
  referenced_tables
FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
WHERE job_type = 'QUERY'
  AND creation_time BETWEEN TIMESTAMP('{start_date}') AND TIMESTAMP('{end_date}')
ORDER BY total_bytes_billed DESC
LIMIT 20
