# QueryLedger — Mimari ve Veri Modeli

## 1. Dosya Ağacı

```
QueryLedger/
├── README.md
├── requirements.txt
├── rules.yaml
├── config.yaml
├── app.py                     # Streamlit giriş noktası
├── src/
│   ├── __init__.py
│   ├── generate.py            # sentetik veri üreteci
│   ├── db.py                  # DuckDB bağlantısı, tablo yükleme
│   ├── cost.py                # maliyet metrikleri
│   ├── rules.py               # kural motoru
│   ├── quality.py             # veri kalitesi kontrolleri
│   └── ui.py                  # Streamlit bileşenleri
├── sql/
│   ├── duckdb/
│   │   ├── daily_cost.sql
│   │   ├── cost_by_user.sql
│   │   ├── top_queries.sql
│   │   └── table_scan_profile.sql
│   └── bigquery/
│       ├── daily_cost.sql
│       ├── cost_by_user.sql
│       ├── top_queries.sql
│       └── table_scan_profile.sql
├── data/
│   ├── jobs.parquet           # üretilen, git'e girmez
│   └── table_stats.parquet
├── tests/
│   └── test_findings.py
├── docs/
│   ├── screenshot-cost.png
│   └── screenshot-quality.png
└── .gitignore
```

## 2. Veri Modeli

### 2.1 `jobs` — INFORMATION_SCHEMA.JOBS taklidi

Kolon adları **gerçek BigQuery şemasıyla birebir** olmalı. Bu, SQL ikizinin
çalışmasının tek şartı.

| Kolon | Tip | Not |
|---|---|---|
| `job_id` | STRING | `bquxjob_` + rastgele hex |
| `project_id` | STRING | sabit: `tabii-analytics-prod` |
| `user_email` | STRING | analist maili veya servis hesabı |
| `job_type` | STRING | `QUERY` \| `LOAD` \| `EXPORT` |
| `statement_type` | STRING | `SELECT` \| `CREATE_TABLE_AS_SELECT` \| `MERGE` \| `INSERT` |
| `creation_time` | TIMESTAMP | |
| `start_time` | TIMESTAMP | |
| `end_time` | TIMESTAMP | |
| `state` | STRING | `DONE` \| `RUNNING` (çoğu DONE) |
| `error_result` | STRING | NULL veya hata mesajı (~%3) |
| `query` | STRING | sorgu metni |
| `total_bytes_processed` | BIGINT | |
| `total_bytes_billed` | BIGINT | cache_hit ise 0, değilse 10MB'a yuvarlanmış processed |
| `total_slot_ms` | BIGINT | |
| `cache_hit` | BOOLEAN | |
| `destination_table` | STRING | `dataset.table` veya NULL |
| `referenced_tables` | STRING | virgülle ayrılmış tablo listesi (BQ'da ARRAY<STRUCT>, demoda düz string) |
| `labels` | STRING | `looker_studio`, `dataform`, `adhoc`, `scheduled` |

> **Not:** Gerçek BigQuery'de `referenced_tables` bir `ARRAY<STRUCT<project_id,
> dataset_id, table_id>>`. DuckDB ikizinde düz string tutulur; BigQuery sürümündeki
> SQL `UNNEST` kullanır. Bu fark `sql/bigquery/` dosyalarında yorum satırıyla belirtilir.

### 2.2 `table_stats` — veri kalitesi için

Günlük tablo anlık görüntüsü.

| Kolon | Tip |
|---|---|
| `snapshot_date` | DATE |
| `dataset_id` | STRING |
| `table_id` | STRING |
| `row_count` | BIGINT |
| `size_bytes` | BIGINT |
| `last_modified_time` | TIMESTAMP |
| `null_rate_key_column` | DOUBLE |
| `duplicate_pk_count` | BIGINT |

### 2.3 Simüle edilen tablolar

| Tablo | Boyut | Partitionlı | Not |
|---|---|---|---|
| `raw.events_raw` | ~8 TB | evet (`event_date`) | ana maliyet kaynağı |
| `raw.playback_log` | ~2 TB | evet | |
| `mart.daily_content_agg` | ~40 GB | evet | |
| `mart.retention_cohort` | ~12 GB | hayır | |
| `dim.content_dim` | ~800 MB | hayır | |
| `dim.user_dim` | ~3 GB | hayır | |

## 3. Maliyet Hesabı

```
maliyet_usd = total_bytes_billed / 2^40 * FIYAT_TIB
```

`config.yaml`:
```yaml
fiyat_tib_usd: 6.25
usd_try: 41.0          # README'de "elle güncellenmeli" notu
aylik_ucretsiz_tib: 1  # ilk 1 TiB/ay ücretsiz — üst şeritte belirtilir
sla:
  tazelik_saat: 26
  satir_sapma_yuzde: 25
  null_orani_esik: 0.05
```

Sabit sayı koda gömülmez, hep config'ten okunur.

## 4. Kural Motoru Akışı

```
jobs (DataFrame)
   │
   ├─ ön işleme: sorgu normalize (whitespace/literal temizle) → query_hash
   │             referenced_tables parse → liste
   │             tarih filtresi var mı? → regex + partition kolon adı eşleşmesi
   │
   ├─ her kural için: filtre uygula → eşleşen job'lar
   │                  israf_bytes = eşleşen bytes_billed * kural.tasarruf_orani
   │
   └─ Finding listesi
        { kural_id, siddet, job_sayisi, etkilenen_bytes,
          tahmini_aylik_israf_usd, ornek_job_id, ornek_query, oneri }
```

Bulgular `tahmini_aylik_israf_usd` desc sıralanır. Uyarı tipi kurallar
(tasarruf oranı yok) listenin altında ayrı bölümde gösterilir.

**Sorgu normalizasyonu** (repeated_identical kuralı için kritik):
- fazla boşluk/newline tek boşluğa
- string literal → `'?'`
- sayı literal → `?`
- yorum satırları silinir
- lowercase
- sonra md5

Bu sayede `WHERE date = '2026-07-01'` ile `WHERE date = '2026-07-02'`
aynı sorgu şablonu sayılır.

## 5. Veri Kalitesi Kontrolleri

| Kontrol | Mantık | Durum |
|---|---|---|
| Tazelik | `now - last_modified_time > sla.tazelik_saat` | kırmızı |
| Satır sapması | `abs(row_count - 7g_ort) / 7g_ort > %25` | sarı |
| Boş yükleme | `row_count == 0` | kırmızı |
| Null patlaması | `null_rate_key_column > 0.05` | sarı |
| PK tekilliği | `duplicate_pk_count > 0` | kırmızı |
| Şema büyümesi | `size_bytes` 7g ortalamanın 2 katı | sarı |

Her tablo için en kötü durum tablo rozetini belirler.

## 6. UI Yerleşimi

```
┌──────────────────────────────────────────────────────────┐
│  QueryLedger            [Maliyet] [Veri Kalitesi]        │
├──────────────────────────────────────────────────────────┤
│  Kenar çubuğu: tarih aralığı, kullanıcı filtresi,         │
│                etiket filtresi, fiyat/kur ayarı           │
├──────────────────────────────────────────────────────────┤
│  [30g Maliyet]  [Taranan TiB]  [Cache %]  [Job sayısı]   │
│                                                           │
│  ⚠ BULGULAR — tahmini aylık israf: $X                    │
│  ┌────────────────────────────────────────────────────┐  │
│  │ 🔴 Partition filtresiz tarama   184 job   $312/ay │  │
│  │    ▸ örnek sorgu / öneri (genişletilebilir)        │  │
│  │ 🔴 SELECT * geniş tabloda        96 job   $141/ay │  │
│  │ 🟡 Tekrarlayan aynı sorgu       412 job    $88/ay │  │
│  └────────────────────────────────────────────────────┘  │
│                                                           │
│  Günlük maliyet trendi (çizgi)                            │
│  Kullanıcı bazında maliyet (yatay bar)                    │
│  En pahalı 20 sorgu (tablo)                               │
└──────────────────────────────────────────────────────────┘
```

Bulgular paneli **en üstte, grafiklerin üstünde** olmalı. Çoğu dashboard grafikle
başlar ve "ee ne yapmalıyım?" sorusunu cevapsız bırakır. Buradaki fark bu.

## 7. Renk / Tipografi

Tek vurgu rengi + nötr gri iskelet. Şiddet renkleri: kırmızı `#c0392b`,
sarı `#d68910`, yeşil `#1e8449`. Grafiklerde renk paleti kullanma —
tek renk + vurgulanan seri koyu. Streamlit varsayılan temasını bozma,
sadece `.streamlit/config.toml` ile primaryColor ayarla.
