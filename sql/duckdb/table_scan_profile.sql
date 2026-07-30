-- Hangi tablo kaç kez tarandı, toplam ne kadar bytes'a mal oldu (referenced_tables üzerinden)
SELECT
  tablo,
  COUNT(*) AS tarama_sayisi,
  SUM(total_bytes_processed) AS toplam_bytes,
  SUM(total_bytes_processed) / POWER(2, 40) * {fiyat_tib_usd} AS toplam_maliyet_usd
FROM (
  SELECT
    UNNEST(str_split(referenced_tables, ',')) AS tablo,
    total_bytes_processed
  FROM jobs
  WHERE job_type = 'QUERY'
    AND referenced_tables IS NOT NULL
    AND referenced_tables != ''
)
GROUP BY tablo
ORDER BY toplam_maliyet_usd DESC
