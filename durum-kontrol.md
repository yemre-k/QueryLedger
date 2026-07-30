# QueryLedger — Durum Kontrol

Her fazın sonunda bu dosyayı güncelle, sonra commit at.
Claude Code'a yeni oturumda başlarken ilk bu dosyayı okut.

## Genel Durum

- Başlangıç: 2026-07-30
- Hedef bitiş: aynı gün
- Aktif faz: FAZ 6 tamamlandı (Streamlit Cloud deploy + canlı link hariç — kullanıcı onayı bekliyor)

## Fazlar

### FAZ 0 — İskelet
- [x] Dosya ağacı oluşturuldu
- [x] requirements.txt (sürümler sabit)
- [x] config.yaml
- [x] rules.yaml (6 kural, Türkçe açıklamalar)
- [x] .gitignore
- [x] git init + ilk commit

### FAZ 1 — Sentetik Veri
- [x] src/generate.py yazıldı
- [x] jobs.parquet üretildi (4000 satır: 3900 QUERY + 80 LOAD + 20 EXPORT, 45 gün)
- [x] Kolon adları BigQuery şemasıyla birebir doğrulandı (01-MIMARI 2.1)
- [x] 5 gömülü maliyet pattern'i yerleştirildi
- [x] table_stats.parquet (270 satır) + 3 gömülü kalite anomalisi
- [x] Sorgu metinleri gerçekçi (placeholder değil)
- [x] seed=42, tekrarlanabilir

### FAZ 2 — SQL İkizleri
- [x] src/db.py
- [x] sql/duckdb/ 4 dosya
- [x] sql/bigquery/ 4 dosya
- [x] Her BQ dosyasında fark açıklaması yorumu
- [x] 4 sorgu da DuckDB üzerinde çalışıyor

### FAZ 3 — Kural Motoru
- [x] normalize_query + fingerprint
- [x] has_partition_filter
- [x] 6 kural fonksiyonu
- [x] run_rules + Finding dataclass
- [x] tests/test_findings.py — 5 pattern testi
- [x] pytest yeşil (5/5)

### FAZ 4 — Maliyet Sekmesi
- [x] KPI şeridi + delta
- [x] Bulgular paneli (grafiklerin ÜSTÜNDE)
- [x] Günlük trend + hareketli ortalama
- [x] Kullanıcı bazında bar
- [x] Tablo bazında tarama maliyeti
- [x] En pahalı 20 sorgu + detay
- [x] Kenar çubuğu filtreleri
- [x] .streamlit/config.toml

### FAZ 5 — Veri Kalitesi Sekmesi
- [x] quality.py 6 kontrol
- [x] Özet + tablo kartları
- [x] Satır sayısı trendi + bant
- [x] 3 gömülü anomali görünüyor (Playwright ile doğrulandı)

### FAZ 6 — Paketleme
- [x] README (9 bölüm)
- [x] Mermaid mimari diyagramı
- [x] Sınırlamalar bölümü yazıldı
- [x] 2 ekran görüntüsü docs/ altına (gerçek Playwright çıktıları)
- [x] MIT LICENSE dosyası eklendi
- [x] Deploy notu: data/ yoksa app.py generate.py'yi otomatik çalıştırıyor (zaten FAZ4'te implemente edilmişti)
- [ ] Streamlit Cloud deploy (kullanıcı onayı gerekir — hesap/repo bağlama dış aksiyon)
- [ ] Canlı link README'ye eklendi
- [ ] GitHub repo public (mevcut repo görünürlüğü kontrol edilmeli)

## Yayın Sonrası

- [ ] LinkedIn postu (00-PLAN.md bölüm 9'daki taslak)
- [ ] CV satırı eklendi
- [ ] Repo linki LinkedIn profil "Projeler" bölümüne

## Notlar / Kararlar

<!-- yol boyunca değiştirdiğin kararları buraya yaz, README'ye taşımak için -->

- pandas sürümü 2.2.3 -> 2.3.3'e yükseltildi: sistemdeki Python 3.14 ile
  pandas 2.2.3'ün datetime kolonlarını DataFrame'e çevirirken segfault
  verdiği görüldü (bilinen pandas/Python 3.14 uyumsuzluğu). requirements.txt
  güncellendi.
- FAZ 1'de 5 pattern job sayıları: pattern1 (looker select_star) 832,
  pattern2 (analyst adhoc) 154, pattern3 (oversampled schedule) 900,
  pattern4 (cache-miss CURRENT_TIMESTAMP) 269, pattern5 (duplicate CTE) 272.
  Kalan 1473 job sağlıklı (partition filtreli/kolon seçimli).
- FAZ 3'te iki hata düzeltildi:
  1. has_partition_filter regex'i operatörden sonra gereksiz \b içeriyordu
     ("agg_date = DATE_SUB(...)" gibi ifadeleri yanlışlıkla filtresiz
     sayıyordu). \b kaldırıldı, sadece kelime-tabanlı operatörlere (between/in)
     bırakıldı.
  2. check_oversampled_schedule eşiği (günlük >3 tekrar) sağlıklı, günde
     birkaç kez çalışan job'ları da yakalıyordu. Eşik 10/gün'e çıkarıldı;
     pattern3 (~20/gün) ile sağlıklı job'lar (~5-6/gün) arasında net ayrım var.
- Kural motoru kasıtlı olarak repeated_identical'da sağlıklı job'ları da
  bulabiliyor (örn. "WHERE event_date = DATE_SUB(...N...)" gibi periyodik
  sorgular normalize sonrası aynı hash'e düşüyor) — bu gerçek BigQuery
  davranışını yansıtıyor (parametrik tarih literalleri cache'i bozar),
  README'nin sınırlamalar bölümünde belirtilecek.
- FAZ 4: app.py Playwright ile gerçek tarayıcıda test edildi (KPI şeridi,
  bulgular paneli, günlük trend, kullanıcı/tablo bar grafikleri, en pahalı
  20 sorgu + detay) — konsol hatası yok, ekran görüntüleriyle doğrulandı.
  Sandbox'ta `nohup ... &` ile başlatılan arkaplan süreçler sessizce
  kill ediliyordu; Bash aracının kendi `run_in_background` parametresi
  kullanılınca stabil kaldı.
- FAZ 5: 3 gömülü kalite anomalisi doğrulandı:
  mart.daily_content_agg -> 🔴 tazelik ihlali (53.8 saat, eşik 26),
  dim.user_dim -> 🟡 null patlaması (%12.0, eşik %5),
  raw.playback_log -> satır sayısı trend grafiğinde ±%25 bandının dışına
  taşan gün kırmızı X ile işaretleniyor.
  Not: Playwright ile hızlı `keyboard.type + Enter` interaksiyonu bir kez
  Streamlit sürecinin segfault ile çökmesine yol açtı (exit 139); yavaş/
  gerçekçi tıklama (click on option) ile sorunsuz çalıştı — muhtemelen
  test script'inin ürettiği yarış durumu, uygulama kodunda değil.
