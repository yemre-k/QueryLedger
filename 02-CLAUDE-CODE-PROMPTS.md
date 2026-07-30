# QueryLedger — Claude Code Prompt'ları

Kullanım: boş bir klasör aç, içine `00-PLAN.md`, `01-MIMARI.md` ve bu dosyayı koy.
`claude` komutunu çalıştır. Prompt'ları sırayla yapıştır. Her fazın sonunda
`durum-kontrol.md`'yi güncelle ve commit at.

---

## FAZ 0 — İskelet (~30 dk)

```
Bu klasörde 00-PLAN.md ve 01-MIMARI.md var. İkisini de oku.

FAZ 0'ı uygula:
- 01-MIMARI.md bölüm 1'deki dosya ağacını oluştur (boş __init__.py'ler dahil)
- requirements.txt: duckdb, streamlit, plotly, pandas, numpy, pyyaml, pytest
  (sürümleri sabitle)
- config.yaml'ı 01-MIMARI.md bölüm 3'teki içerikle yaz
- rules.yaml'ı 00-PLAN.md bölüm 6'daki 6 kuralla yaz, her kural için
  ad/siddet/aciklama/tasarruf_orani/oneri alanları dolu olsun (Türkçe)
- .gitignore: data/*.parquet, __pycache__, .venv, .streamlit/secrets.toml
- git init + ilk commit

Kod yazma, sadece yapı ve konfigürasyon. Bittiğinde dosya ağacını göster.
```

---

## FAZ 1 — Sentetik Veri Üreteci (~1 sa)

```
src/generate.py'yi yaz.

01-MIMARI.md bölüm 2'deki şemaya BİREBİR uyan iki parquet dosyası üretsin:
data/jobs.parquet ve data/table_stats.parquet

Kritik gereksinimler:
- Kolon adları gerçek BigQuery INFORMATION_SCHEMA.JOBS ile aynı olmalı, sapma yok
- Son 45 gün, ~4000 job
- 01-MIMARI.md bölüm 2.3'teki 6 tablo kullanılsın, boyutları oranlı yansısın
- 00-PLAN.md bölüm 4'teki 5 "suçlu" pattern BİLEREK gömülsün:
  1. looker-sa@ hesabından her 15 dk'da bir koşan, events_raw'a partition
     filtresiz SELECT * atan sorgu
  2. bir analistin günde 3-4 kez koştuğu, events_raw'u tam tarayan ad-hoc sorgu
  3. saatlik koşan ama kaynağı günde 1 güncellenen scheduled query
  4. CURRENT_TIMESTAMP() yüzünden cache'e hiç düşmeyen sorgu
  5. 4 farklı dashboard'da tekrar eden, aynı CTE'yi içeren kopyala-yapıştır sorgular
- Geri kalan job'lar "sağlıklı": partition filtreli, kolon seçimli, %35 cache_hit
- Sorgu metinleri GERÇEKÇİ olsun — çalışabilir görünen, 5-25 satırlık gerçek
  SQL yaz, "SELECT * FROM t" gibi placeholder değil. Streaming platformu
  bağlamına uysun (izlenme, tamamlanma oranı, kohort, içerik türü).
- total_bytes_billed: cache_hit ise 0, değilse processed'ı 10MB'a yukarı yuvarla
- ~%3 job error_result dolu olsun
- Rastgelelik seed'li olsun (seed=42), her çalıştırmada aynı sonuç

table_stats: 45 gün x 6 tablo. İçine 3 bilinçli anomali koy:
- mart.daily_content_agg 2 gün önce güncellenmemiş (tazelik ihlali)
- raw.playback_log'da bir gün row_count %60 düşük
- dim.user_dim'de son 5 günde null_rate_key_column 0.12'ye çıkmış

python -m src.generate ile çalışsın, sonunda özet istatistik bassın.
Yazdıktan sonra çalıştır ve çıktıyı göster.
```

---

## FAZ 2 — SQL İkizleri + DB Katmanı (~1 sa)

```
src/db.py ve sql/ altındaki 8 dosyayı yaz.

src/db.py:
- DuckDB in-memory bağlantısı aç, data/*.parquet'i view olarak kaydet
  (jobs, table_stats)
- run_sql(dosya_adi, **params) fonksiyonu: sql/duckdb/{ad}.sql oku, parametre
  yerleştir, DataFrame döndür
- config.yaml'ı okuyan get_config()

sql/duckdb/ ve sql/bigquery/ altına AYNI 4 sorgunun ikizlerini yaz:
- daily_cost.sql: gün bazında job sayısı, taranan bytes, faturalanan bytes,
  maliyet USD, cache oranı
- cost_by_user.sql: user_email bazında aynı metrikler, maliyet desc
- top_queries.sql: en pahalı 20 job — job_id, user_email, creation_time,
  bytes_billed, maliyet, sorgu metni, referenced_tables
- table_scan_profile.sql: hangi tablo kaç kez tarandı, toplam ne kadar
  bytes'a mal oldu (referenced_tables üzerinden)

BigQuery sürümleri:
- FROM `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT kullansın
- referenced_tables için UNNEST(referenced_tables) ile CONCAT(dataset_id,'.',table_id)
- her dosyanın başında yorum bloğu: bu sorgunun DuckDB ikizinden farkı ne
- creation_time filtresi partition pruning için mutlaka olsun

Bittiğinde db.py üzerinden 4 sorguyu da çalıştır, ilk 5 satırlarını göster.
```

---

## FAZ 3 — Kural Motoru (~1.5 sa)

```
src/rules.py'yi yaz. 01-MIMARI.md bölüm 4'ü takip et.

Bileşenler:
1. normalize_query(sql) -> str
   yorumları sil, string literal -> '?', sayı -> ?, whitespace tekle,
   lowercase. 01-MIMARI.md bölüm 4'teki kurallara uy.

2. query_fingerprint(sql) -> str  (normalize + md5, ilk 12 hane)

3. has_partition_filter(sql, tablo) -> bool
   tablo partitionlıysa, sorguda o partition kolonuna (event_date vb.)
   WHERE/AND içinde filtre var mı? regex + kolon adı eşleşmesi.

4. Her kural için ayrı fonksiyon: check_select_star, check_no_partition_filter,
   check_repeated_identical, check_oversampled_schedule, check_expensive_adhoc,
   check_cross_join_risk
   Her biri jobs DataFrame alır, eşleşen job_id listesi döndürür.

5. run_rules(jobs_df) -> List[Finding]
   rules.yaml'dan kural metadatasını okur, ilgili check fonksiyonunu çağırır,
   Finding dataclass'ı doldurur:
   kural_id, ad, siddet, job_sayisi, etkilenen_bytes,
   tahmini_aylik_israf_usd, tahmini_aylik_israf_try, ornek_job_id,
   ornek_query, oneri
   tahmini_aylik_israf = etkilenen_bytes * tasarruf_orani -> USD -> 30 güne normalize
   israf desc sırala.

Önemli: tasarruf_orani olmayan kurallar (expensive_adhoc, cross_join_risk)
"uyarı" tipinde işaretlensin, israf hesabına girmesin.

tests/test_findings.py yaz: FAZ 1'de gömülen 5 pattern'in de tespit
edildiğini doğrula. Her pattern için ayrı test. pytest çalıştır, hepsi geçsin.
```

---

## FAZ 4 — Dashboard, Maliyet Sekmesi (~1.5 sa)

```
app.py + src/cost.py + src/ui.py yaz. Sadece Maliyet sekmesi.

01-MIMARI.md bölüm 6'daki yerleşime uy. Sıra kritik:
KPI şeridi -> BULGULAR PANELİ -> grafikler -> tablo

Kenar çubuğu: tarih aralığı slider, kullanıcı multiselect, etiket multiselect,
fiyat_tib_usd ve usd_try number_input (config'ten default).

KPI şeridi (4 metrik, st.columns):
seçili dönem maliyeti (USD ve ₺), taranan TiB, cache isabet oranı,
job sayısı. Her birinde önceki eşit uzunluktaki döneme göre delta.

Bulgular paneli:
her bulgu bir st.expander. Başlık: şiddet emojisi + kural adı +
"N job" + "~$X/ay". Açılınca: açıklama, öneri, örnek sorgu (st.code).
Uyarı tipi bulgular ayrı bir bölümde, altta.
En üstte toplam: "Tespit edilen aylık iyileştirme potansiyeli: $X (₺Y)"

Grafikler (plotly):
- günlük maliyet çizgisi, 7 günlük hareketli ortalama ikinci seri olarak
- kullanıcı bazında yatay bar, maliyet desc
- tablo bazında tarama maliyeti (treemap veya bar)

En pahalı 20 sorgu: st.dataframe, sorgu metni kısaltılmış.
Altında selectbox ile job seçilip tam sorgu st.code ile gösterilsin.

.streamlit/config.toml ile primaryColor ayarla. Nötr, tek vurgu rengi.
Emoji kullanma (şiddet rozetleri hariç).

streamlit run app.py ile çalıştır, hata varsa düzelt.
```

---

## FAZ 5 — Veri Kalitesi Sekmesi (~1 sa)

```
src/quality.py + app.py'ye ikinci sekme.

01-MIMARI.md bölüm 5'teki 6 kontrolü uygula. table_stats üzerinden çalışsın,
eşikler config.yaml'dan gelsin.

run_quality_checks(table_stats_df, config) -> DataFrame
her satır: dataset, tablo, kontrol_adi, durum (ok/uyari/hata),
deger, esik, mesaj (Türkçe)

UI:
- Üstte özet: kaç tablo sağlıklı / uyarıda / hatada
- Tablo bazında kart listesi: tablo adı, en kötü durum rozeti,
  son güncelleme, satır sayısı + 7g ortalamaya göre % sapma
- Kart açılınca o tablonun tüm kontrolleri detay tabloda
- Altta: seçili tablo için 45 günlük satır sayısı trendi,
  ±%25 bant gölgeli olarak çizilsin, anomali günler işaretli

FAZ 1'de gömülen 3 anomalinin de görünür olduğunu doğrula ve bana söyle.
```

---

## FAZ 6 — README ve Paketleme (~30 dk)

```
README.md yaz. İngilizce. Bölümler:

1. Tek cümlelik ne olduğu + canlı demo linki placeholder + 2 ekran görüntüsü
   placeholder (docs/screenshot-cost.png, docs/screenshot-quality.png)
2. Problem: BigQuery on-demand'de taranan veri = para, ama sorgu geçmişini
   kimse okumuyor
3. Nasıl çalışır: mimari diyagramı (mermaid), INFORMATION_SCHEMA.JOBS -> kural
   motoru -> önceliklendirilmiş bulgular
4. "Synthetic data notice": demo sentetik veriyle çalışır, kolon şeması gerçek
   BigQuery şemasıyla birebir, sql/bigquery/ altındaki ikizler gerçek bir
   projede doğrudan çalışır. Neden sentetik: kurumsal veri paylaşılamaz.
5. Gerçek bir GCP projesine bağlama: hangi IAM rolü gerekli
   (roles/bigquery.resourceViewer), hangi region view'ı, sql/bigquery/
   dosyalarını nasıl koşacağı. KOD YAZMA, sadece talimat.
6. Kural referansı: rules.yaml'daki 6 kural tablo halinde, tasarruf oranlarıyla
7. Sınırlamalar bölümü — DÜRÜST OL:
   - tasarruf oranları sezgisel tahmindir, düzeltme sonrası ölçülmelidir
   - sadece on-demand fiyatlandırma, slot/reservation modellenmedi
   - partition filtresi tespiti regex tabanlı, SQL parse değil, false positive olabilir
   - USD/TRY kuru elle güncellenir
8. Yerel çalıştırma: 4 komut
9. Lisans MIT

Ayrıca:
- streamlit cloud deploy için gereken düzeltmeler (data/ yoksa generate.py'yi
  otomatik çalıştır)
- son commit
```

---

## Zaman Daralırsa

Kesme sırası: FAZ 5 → FAZ 3'teki `cross_join_risk` ve `oversampled_schedule`
kuralları → grafik sayısını 3'ten 2'ye indir.

**Asla kesme:** FAZ 1'deki gömülü pattern'ler, bulgular paneli, README'nin
7. bölümü (sınırlamalar). Projenin tüm değeri bu üçünde.

---

## Takıldığın Noktalar İçin

**DuckDB parquet okumuyor:** `CREATE VIEW jobs AS SELECT * FROM read_parquet('data/jobs.parquet')`

**Streamlit her etkileşimde yeniden hesaplıyor:** `@st.cache_data` ile
`load_jobs()` ve `run_rules()` sar. `ttl` verme, veri statik.

**Kural motoru çok yavaş:** normalize_query'yi her satırda değil, bir kez
vektörel uygula ve DataFrame'e kolon olarak ekle.

**Plotly grafiği taşıyor:** `use_container_width=True`.
