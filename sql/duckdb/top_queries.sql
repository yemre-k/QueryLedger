-- En pahalı 20 job: job_id, user_email, creation_time, bytes_billed, maliyet, sorgu metni, referenced_tables
SELECT
  job_id,
  user_email,
  creation_time,
  total_bytes_billed,
  total_bytes_billed / POWER(2, 40) * {fiyat_tib_usd} AS maliyet_usd,
  query,
  referenced_tables
FROM jobs
WHERE job_type = 'QUERY'
ORDER BY total_bytes_billed DESC
LIMIT 20
