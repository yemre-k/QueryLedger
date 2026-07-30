# QueryLedger — BigQuery Maliyet & Veri Kalitesi Denetim Aracı

## 1. Problem

BigQuery on-demand fiyatlandırmada **taranan veri** üzerinden ücretlendirir (~$6.25 / TiB).
Bir BI ekibinde maliyetin büyük kısmı birkaç kötü yazılmış, sık çalışan sorgudan gelir:

- `SELECT *` ile tüm kolonların taranması
- Partition kolonuna filtre koymadan tam tablo taraması
- Scheduled query'lerin gereğinden sık çalışması
- Aynı sorgunun cache'e düşmeden defalarca koşması

Bu sorguları bulmak için ayrı bir araç almaya gerek yok: BigQuery kendi çalıştırdığı
her işi `INFORMATION_SCHEMA.JOBS` view'ında tutar. QueryLedger bu view'ı okuyup
maliyet kırılımı + iyileştirme önerisi çıkarır.

İkinci modül olarak aynı altyapı üzerine **veri kalitesi bekçisi** eklenir:
tazelik, satır sayısı anomalisi, null patlaması, tekillik bozulması.

## 2. Kapsam (bugün bitecek)

| Modül | İçerik | Süre |
|---|---|---|
| M0 | Repo iskeleti, sentetik veri üreteci | 1.0 sa |
| M1 | Maliyet denetim sorguları (DuckDB + BigQuery ikizi) | 1.5 sa |
| M2 | Kural motoru: antipattern tespiti + tasarruf tahmini | 1.5 sa |
| M3 | Streamlit dashboard | 1.5 sa |
| M4 | Veri kalitesi bekçisi (2. sekme) | 1.0 sa |
| M5 | README, ekran görüntüleri, LinkedIn/CV metni | 0.5 sa |

**Toplam ~7 saat.** M4 opsiyonel — zaman daralırsa M5'e atla, M4'ü yarın ekle.

## 3. Kritik Tasarım Kararı: İki Yüzlü SQL

Kurum verisine erişim yok, ayrıca kurum verisi dışarı çıkamaz. Bu yüzden proje
**baştan iki hedefli** yazılır:

```
sql/
  bigquery/     <- TRT'de gerçek INFORMATION_SCHEMA üzerinde çalışacak sürüm
  duckdb/       <- demoda sentetik veri üzerinde çalışan birebir ikizi
```

Aynı kolon adları, aynı mantık, sadece lehçe farkı. README'de bu açıkça yazılır.
Bu, projeyi "oyuncak demo" olmaktan çıkarıp "üretime taşınabilir" hale getirir —
mülakatta anlatılacak asıl şey budur.

## 4. Sentetik Veri Senaryosu

Gerçekçi olması için veri rastgele değil, **kurgulanmış** üretilir. Tabii benzeri
bir streaming platformunun BI ekibi taklit edilir:

- 6 kullanıcı: `looker-sa@`, `dataform-sa@`, 3 analist, 1 data engineer
- 45 gün, ~4.000 job
- Tablolar: `events_raw` (partitionlı, çok büyük), `content_dim`, `user_dim`,
  `daily_content_agg`, `retention_cohort`
- İçine bilerek yerleştirilen 5 "suçlu":
  1. Looker Studio'nun her 15 dk'da koştuğu, partition filtresiz `SELECT *`
  2. Bir analistin `events_raw`'u tam tarayan ad-hoc sorgusu (günde 3-4 kez)
  3. Saatlik çalışan ama kaynağı günde 1 güncellenen scheduled query
  4. Cache'i kaçıran, sadece `CURRENT_TIMESTAMP()` yüzünden her seferinde
     yeniden koşan sorgu
  5. Aynı CTE'yi 4 farklı dashboard'da tekrar eden kopyala-yapıştır sorgular

Dashboard bu 5'ini bulup sıralayabiliyorsa proje çalışıyor demektir.
Bu, aynı zamanda projenin **testi**: `tests/test_findings.py` bu 5 bulgunun
tespit edildiğini doğrular.

## 5. Çıktı: Ne Gösteriyor?

**Sekme 1 — Maliyet**
- Üst şerit: 30 günlük tahmini maliyet, taranan toplam TiB, cache oranı, job sayısı
- Günlük maliyet trendi (çizgi)
- Kullanıcı/servis hesabı bazında maliyet (bar)
- En pahalı 20 sorgu tablosu (sorgu metni kısaltılmış, tıklayınca açılıyor)
- **Bulgular paneli**: her antipattern için satır — kural, etkilenen job sayısı,
  aylık tahmini israf ($ ve ₺), önerilen düzeltme

**Sekme 2 — Veri Kalitesi**
- Tablo bazında tazelik (son yükleme kaç saat önce, SLA aşıldı mı)
- Satır sayısı 7 günlük ortalamaya göre sapma (%)
- Kritik kolonlarda null oranı ve eşik aşımı
- Birincil anahtar tekillik kontrolü
- Kırmızı/sarı/yeşil durum rozetleri

## 6. Kural Motoru

Kurallar `rules.yaml` içinde tanımlı, kod içinde gömülü değil. Her kural:

```yaml
- id: no_partition_filter
  ad: "Partition filtresi olmayan tarama"
  siddet: yuksek
  aciklama: >
    Partitionlı bir tabloyu partition kolonuna filtre koymadan sorgulamak
    tüm tarihi tarar. Filtre eklendiğinde tarama %90+ azalır.
  tasarruf_orani: 0.90
  oneri: "WHERE event_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY) ekle"
```

Kurallar:
| id | Ne arar | Varsayılan tasarruf |
|---|---|---|
| `select_star` | Sorgu metninde `SELECT *`, geniş tabloda | %60 |
| `no_partition_filter` | Partitionlı tabloya tarih filtresiz erişim | %90 |
| `repeated_identical` | Aynı sorgu hash'i, cache_hit=false, >10 tekrar | %80 |
| `oversampled_schedule` | Çalışma sıklığı > kaynak tazelenme sıklığı | %75 |
| `expensive_adhoc` | Tek job > 500 GB tarama | — (uyarı) |
| `cross_join_risk` | JOIN var, ON/USING yok | — (uyarı) |

Tasarruf oranları **varsayım** — README'de açıkça "tahmindir, gerçek ölçüm
düzeltme sonrası yapılmalı" yazılır. Bu dürüstlük mülakatta puan getirir,
abartılı rakam ise zarar verir.

## 7. Stack

- Python 3.11
- **DuckDB** — sentetik veri motoru (BigQuery SQL'ine en yakın lehçe, kurulum yok)
- **Streamlit** — dashboard
- **Plotly** — grafikler
- pandas, numpy, pyyaml
- pytest — bulgu testleri

Neden Looker Studio değil: Looker Studio dosya olarak repo'ya konamaz, paylaşılamaz,
versiyonlanamaz. Streamlit tek komutla ayağa kalkar, GitHub'da görünür,
Streamlit Cloud'a ücretsiz deploy edilip LinkedIn'e canlı link verilebilir.
Kurum içinde aynı sorgular Looker Studio'ya bağlanır — README'de bu belirtilir.

## 8. Deploy

- GitHub repo: `QueryLedger`, MIT lisans
- Streamlit Community Cloud'a bağla → canlı demo linki (ücretsiz)
- README'nin en üstüne canlı demo rozeti + 2 ekran görüntüsü

## 9. CV / LinkedIn Metni

**CV satırı:**
> BigQuery iş geçmişini (`INFORMATION_SCHEMA.JOBS`) analiz ederek maliyet
> antipattern'lerini (partition filtresiz tarama, `SELECT *`, aşırı sık scheduled
> query) tespit eden ve tasarruf potansiyelini önceliklendiren bir denetim aracı
> geliştirdim. Kural motoru YAML tabanlı, sorgular BigQuery ve DuckDB için ikiz
> yazıldı; demo sentetik veriyle çalışır.

**LinkedIn post açılışı:**
> BI ekiplerinde en sessiz maliyet kalemi, kimsenin bakmadığı sorgu geçmişi.
> BigQuery bunu zaten `INFORMATION_SCHEMA.JOBS` içinde tutuyor — sadece kimse
> okumuyor. Hafta sonu bunu okuyan küçük bir araç yazdım.

**Mülakatta anlatım sırası:**
1. Problem: taranan veri = para, ama kimse hangi sorgunun ne kadar yaktığını bilmiyor
2. Veri kaynağı: ekstra araç gerekmiyor, BigQuery zaten tutuyor
3. Zor kısım: "pahalı sorgu" listelemek kolay, **düzeltilebilir** olanı ayırmak zor
   → kural motoru burada devreye giriyor
4. Dürüstlük: tasarruf rakamları tahmin, doğrulama düzeltme sonrası ölçümle olur
5. Taşınabilirlik: SQL ikizi sayesinde kurum ortamına kopyala-yapıştır geçiyor

## 10. Yapılmayacaklar (kapsam koruması)

- Gerçek GCP bağlantısı / auth akışı (README'de nasıl bağlanacağı anlatılır, kod yazılmaz)
- Kullanıcı yönetimi, login
- Otomatik sorgu düzeltme / rewrite
- Slack entegrasyonu (kancası bırakılır, implemente edilmez)
- Slot/reservation fiyatlandırma modeli (sadece on-demand)
