-- Gün bazında job sayısı, taranan/faturalanan bytes, maliyet, cache oranı
SELECT
  CAST(creation_time AS DATE) AS gun,
  COUNT(*) AS job_sayisi,
  SUM(total_bytes_processed) AS taranan_bytes,
  SUM(total_bytes_billed) AS faturalanan_bytes,
  SUM(total_bytes_billed) / POWER(2, 40) * {fiyat_tib_usd} AS maliyet_usd,
  AVG(CASE WHEN cache_hit THEN 1.0 ELSE 0.0 END) AS cache_orani
FROM jobs
WHERE job_type = 'QUERY'
GROUP BY gun
ORDER BY gun
