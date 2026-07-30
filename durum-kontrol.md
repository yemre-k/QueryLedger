# QueryLedger — Durum Kontrol

Her fazın sonunda bu dosyayı güncelle, sonra commit at.
Claude Code'a yeni oturumda başlarken ilk bu dosyayı okut.

## Genel Durum

- Başlangıç: 2026-07-30
- Hedef bitiş: aynı gün
- Aktif faz: FAZ 0 tamamlandı, FAZ 1 onay bekliyor

## Fazlar

### FAZ 0 — İskelet
- [x] Dosya ağacı oluşturuldu
- [x] requirements.txt (sürümler sabit)
- [x] config.yaml
- [x] rules.yaml (6 kural, Türkçe açıklamalar)
- [x] .gitignore
- [x] git init + ilk commit

### FAZ 1 — Sentetik Veri
- [ ] src/generate.py yazıldı
- [ ] jobs.parquet üretildi (~4000 satır, 45 gün)
- [ ] Kolon adları BigQuery şemasıyla birebir doğrulandı
- [ ] 5 gömülü maliyet pattern'i yerleştirildi
- [ ] table_stats.parquet + 3 gömülü kalite anomalisi
- [ ] Sorgu metinleri gerçekçi (placeholder değil)
- [ ] seed=42, tekrarlanabilir

### FAZ 2 — SQL İkizleri
- [ ] src/db.py
- [ ] sql/duckdb/ 4 dosya
- [ ] sql/bigquery/ 4 dosya
- [ ] Her BQ dosyasında fark açıklaması yorumu
- [ ] 4 sorgu da DuckDB üzerinde çalışıyor

### FAZ 3 — Kural Motoru
- [ ] normalize_query + fingerprint
- [ ] has_partition_filter
- [ ] 6 kural fonksiyonu
- [ ] run_rules + Finding dataclass
- [ ] tests/test_findings.py — 5 pattern testi
- [ ] pytest yeşil

### FAZ 4 — Maliyet Sekmesi
- [ ] KPI şeridi + delta
- [ ] Bulgular paneli (grafiklerin ÜSTÜNDE)
- [ ] Günlük trend + hareketli ortalama
- [ ] Kullanıcı bazında bar
- [ ] Tablo bazında tarama maliyeti
- [ ] En pahalı 20 sorgu + detay
- [ ] Kenar çubuğu filtreleri
- [ ] .streamlit/config.toml

### FAZ 5 — Veri Kalitesi Sekmesi
- [ ] quality.py 6 kontrol
- [ ] Özet + tablo kartları
- [ ] Satır sayısı trendi + bant
- [ ] 3 gömülü anomali görünüyor

### FAZ 6 — Paketleme
- [ ] README (8 bölüm)
- [ ] Mermaid mimari diyagramı
- [ ] Sınırlamalar bölümü yazıldı
- [ ] 2 ekran görüntüsü docs/ altına
- [ ] Streamlit Cloud deploy
- [ ] Canlı link README'ye eklendi
- [ ] GitHub repo public

## Yayın Sonrası

- [ ] LinkedIn postu (00-PLAN.md bölüm 9'daki taslak)
- [ ] CV satırı eklendi
- [ ] Repo linki LinkedIn profil "Projeler" bölümüne

## Notlar / Kararlar

<!-- yol boyunca değiştirdiğin kararları buraya yaz, README'ye taşımak için -->
