-- BigQuery sürümü. DuckDB ikizinden farkı:
--   * FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
--   * creation_time filtresi zorunlu (partition pruning)
SELECT
  user_email,
  COUNT(*) AS job_sayisi,
  SUM(total_bytes_processed) AS taranan_bytes,
  SUM(total_bytes_billed) AS faturalanan_bytes,
  SUM(total_bytes_billed) / POWER(2, 40) * {fiyat_tib_usd} AS maliyet_usd,
  AVG(CASE WHEN cache_hit THEN 1.0 ELSE 0.0 END) AS cache_orani
FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
WHERE job_type = 'QUERY'
  AND creation_time BETWEEN TIMESTAMP('{start_date}') AND TIMESTAMP('{end_date}')
GROUP BY user_email
ORDER BY maliyet_usd DESC
