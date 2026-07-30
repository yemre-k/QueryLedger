-- BigQuery sürümü. DuckDB ikizinden farkı:
--   * FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT (DuckDB'deki parquet tabanlı 'jobs' view'ı yerine)
--   * creation_time filtresi zorunlu: JOBS_BY_PROJECT creation_time'a göre partitionlıdır, filtresiz
--     sorgu tüm proje geçmişini tarar
--   * cache_hit zaten BOOLEAN olarak gelir, CASE dönüşümü mantığı aynı kalır
SELECT
  DATE(creation_time) AS gun,
  COUNT(*) AS job_sayisi,
  SUM(total_bytes_processed) AS taranan_bytes,
  SUM(total_bytes_billed) AS faturalanan_bytes,
  SUM(total_bytes_billed) / POWER(2, 40) * {fiyat_tib_usd} AS maliyet_usd,
  AVG(CASE WHEN cache_hit THEN 1.0 ELSE 0.0 END) AS cache_orani
FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
WHERE job_type = 'QUERY'
  AND creation_time BETWEEN TIMESTAMP('{start_date}') AND TIMESTAMP('{end_date}')
GROUP BY gun
ORDER BY gun
