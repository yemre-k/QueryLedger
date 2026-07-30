-- BigQuery sürümü. DuckDB ikizinden farkı:
--   * FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
--   * referenced_tables gerçek BigQuery'de ARRAY<STRUCT<project_id, dataset_id, table_id>>.
--     DuckDB ikizinde düz virgüllü string; burada UNNEST + CONCAT(dataset_id, '.', table_id)
--     ile aynı "dataset.table" formatına getirilir.
--   * creation_time filtresi zorunlu (partition pruning)
SELECT
  CONCAT(t.dataset_id, '.', t.table_id) AS tablo,
  COUNT(*) AS tarama_sayisi,
  SUM(total_bytes_processed) AS toplam_bytes,
  SUM(total_bytes_processed) / POWER(2, 40) * {fiyat_tib_usd} AS toplam_maliyet_usd
FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT,
  UNNEST(referenced_tables) AS t
WHERE job_type = 'QUERY'
  AND creation_time BETWEEN TIMESTAMP('{start_date}') AND TIMESTAMP('{end_date}')
GROUP BY tablo
ORDER BY toplam_maliyet_usd DESC
