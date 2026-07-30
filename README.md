# QueryLedger

BigQuery iş geçmişini (`INFORMATION_SCHEMA.JOBS`) analiz ederek maliyet
antipattern'lerini tespit eden ve tasarruf potansiyelini önceliklendiren
bir denetim aracı — ikinci sekmede tablo bazlı veri kalitesi bekçisi.

**Canlı demo:** _(Streamlit Community Cloud'a deploy edildikten sonra buraya eklenecek)_

![Maliyet sekmesi](docs/screenshot-cost.png)
![Veri Kalitesi sekmesi](docs/screenshot-quality.png)

## Problem

BigQuery on-demand fiyatlandırmada **taranan veri** üzerinden ücretlendirir
(~$6.25 / TiB). Bir BI ekibinde maliyetin büyük kısmı birkaç kötü yazılmış,
sık çalışan sorgudan gelir: partition filtresiz `SELECT *`, gereğinden sık
çalışan scheduled query'ler, cache'e hiç düşmeyen sorgular. Bu sorguları
bulmak için ayrı bir araca gerek yok — BigQuery zaten her işi
`INFORMATION_SCHEMA.JOBS` view'ında tutuyor, sadece kimse okumuyor.

## Nasıl çalışır

```mermaid
flowchart LR
    A["BigQuery INFORMATION_SCHEMA.JOBS"] -->|"sql/duckdb veya sql/bigquery"| B["Kural Motoru (rules.yaml)"]
    B --> C["Bulgular: antipattern + tasarruf tahmini"]
    C --> D["Streamlit Dashboard — Maliyet"]
    E["table_stats"] --> F["Veri Kalitesi Kontrolleri"]
    F --> G["Streamlit Dashboard — Veri Kalitesi"]
```

Akış: iş geçmişi (gerçek ortamda `INFORMATION_SCHEMA.JOBS`, demoda
`data/jobs.parquet`) okunur → sorgular normalize edilir → 6 kural
(`rules.yaml`) uygulanır → her kural için etkilenen job sayısı ve tahmini
aylık israf hesaplanır → bulgular öncelik sırasına (en yüksek israf en üstte)
dizilip dashboard'da gösterilir.

## Synthetic data notice

Bu demo **sentetik veriyle** çalışır — kurumsal BigQuery verisi paylaşılamaz
ve dışarı çıkamaz. Ancak `data/jobs.parquet` ve `data/table_stats.parquet`
kolon şemaları gerçek BigQuery `INFORMATION_SCHEMA.JOBS` ve tablo
metadata'sıyla **birebir aynı** (bkz. `01-MIMARI.md` bölüm 2).

Bu yüzden proje baştan **iki hedefli** yazıldı:

```
sql/
  duckdb/     <- demoda sentetik veri üzerinde çalışan sürüm
  bigquery/   <- gerçek INFORMATION_SCHEMA üzerinde çalışacak birebir ikiz
```

Aynı kolon adları, aynı mantık, sadece SQL lehçe farkı (`sql/bigquery/*.sql`
dosyalarının başında DuckDB ikizinden farkı açıklayan bir yorum bloğu var).
`sql/bigquery/` altındaki sorgular kopyala-yapıştır bir BigQuery projesinde
çalışır — bu, projeyi "oyuncak demo" olmaktan çıkarıp üretime taşınabilir
hale getiren tasarım kararı.

## Gerçek bir GCP projesine bağlama

Kod değişikliği gerekmez, sadece şu adımlar izlenir:

1. Denetim yapılacak GCP projesinde, denetimi çalıştıracak kullanıcıya/servis
   hesabına **`roles/bigquery.resourceViewer`** (veya en az
   `bigquery.jobs.listAll` içeren özel bir rol) verilir.
2. `sql/bigquery/*.sql` dosyalarındaki `` `region-eu`.INFORMATION_SCHEMA.JOBS_BY_PROJECT ``
   ifadesindeki region, projenin BigQuery veri bölgesine göre değiştirilir
   (ör. `region-us`).
3. Bu sorgular BigQuery konsolunda veya `bq query` ile doğrudan çalıştırılır;
   sonuç bir tabloya yazılıp (`bq query --destination_table=...`) bu tablo
   `data/jobs.parquet` yerine okunacak şekilde `src/db.py`'deki DuckDB
   view tanımı güncellenir — ya da sonuçlar CSV/parquet olarak dışa aktarılıp
   `data/` altına konur.
4. `config.yaml`'daki `fiyat_tib_usd` ve `usd_try` gerçek sözleşme fiyatına
   göre güncellenir.

## Kural referansı

| Kural | Ne arar | Varsayılan tasarruf | Tip |
|---|---|---|---|
| `select_star` | `SELECT *`, geniş tabloda (`raw.events_raw`, `raw.playback_log`) | %60 | bulgu |
| `no_partition_filter` | Partitionlı tabloya tarih filtresiz erişim | %90 | bulgu |
| `repeated_identical` | Aynı normalize edilmiş sorgu hash'i, cache_hit=false, >10 tekrar | %80 | bulgu |
| `oversampled_schedule` | Scheduled query sıklığı kaynağın güncellenme sıklığından fazla | %75 | bulgu |
| `expensive_adhoc` | Tek job > 500 GB tarama | — | uyarı |
| `cross_join_risk` | JOIN var, ON/USING yok | — | uyarı |

`tasarruf_orani` olmayan kurallar (`expensive_adhoc`, `cross_join_risk`)
"uyarı" tipindedir, aylık israf hesabına girmez — sadece gözden geçirilmesi
gereken sorguları işaret eder.

## Sınırlamalar

- **Tasarruf oranları sezgisel tahmindir.** `rules.yaml`'daki yüzdeler
  (%60, %90, %80, %75) geçmiş deneyime dayalı varsayımlardır; gerçek
  tasarruf, önerilen düzeltme uygulandıktan sonra ölçülmelidir.
- **Sadece on-demand fiyatlandırma modellenmiştir.** Slot/reservation
  (kapasite bazlı) fiyatlandırma modeli hesaba katılmamıştır.
- **Partition filtresi tespiti regex tabanlıdır, tam bir SQL parser değil.**
  Alışılmadık yazım biçimleri (ör. alt sorgu içinde dolaylı filtre) yanlış
  negatif üretebilir; karmaşık ifadeler yanlış pozitif üretebilir.
- **`repeated_identical` kuralı, sağlıklı ama parametrik periyodik sorguları
  da yakalayabilir.** Örneğin `WHERE event_date = DATE_SUB(CURRENT_DATE(),
  INTERVAL N DAY)` gibi sadece tarih ofseti değişen sorgular normalize
  sonrası aynı hash'e düşer ve cache_hit=false ile çalışıyorsa bu kural
  tarafından işaretlenir. Bu aslında gerçek bir BigQuery davranışını
  yansıtır (literal tarih değeri değiştiği için cache her seferinde
  kaçırılır) ama her durumda "düzeltilmesi gereken bir hata" anlamına
  gelmeyebilir — bulgu, öneriyle birlikte yorumlanmalıdır.
- **USD/TRY kuru elle güncellenir**, otomatik kur çekme yoktur
  (`config.yaml` → `usd_try`).

## Yerel çalıştırma

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.generate        # sentetik veriyi üretir (data/*.parquet)
streamlit run app.py
```

## Deploy notu

`app.py`, `data/jobs.parquet` veya `data/table_stats.parquet` bulunamazsa
`src/generate.py`'yi otomatik çalıştırıp veriyi üretir (`load_jobs` /
`load_table_stats` fonksiyonları). Bu sayede Streamlit Community Cloud'a
`data/` klasörü olmadan deploy edilebilir; ilk açılışta veri kendiliğinden
oluşturulur.

## Lisans

MIT — bkz. [LICENSE](LICENSE).
