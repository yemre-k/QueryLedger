"""Veri kalitesi kontrolleri: tazelik, satır sapması, boş yükleme, null
patlaması, PK tekilliği, şema büyümesi. 01-MIMARI.md bölüm 5'i takip eder."""

from datetime import datetime, time as dtime

import pandas as pd

SEMA_BUYUME_KATSAYISI = 2.0
SEVERITY_ORDER = {"hata": 2, "uyari": 1, "ok": 0}


def _with_rolling(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["dataset_id", "table_id", "snapshot_date"]).copy()
    grp = df.groupby(["dataset_id", "table_id"])
    df["row_count_7g_ort"] = grp["row_count"].transform(
        lambda s: s.shift(1).rolling(7, min_periods=1).mean()
    )
    df["size_7g_ort"] = grp["size_bytes"].transform(
        lambda s: s.shift(1).rolling(7, min_periods=1).mean()
    )
    return df


def run_quality_checks(
    table_stats_df: pd.DataFrame, config: dict, reference_date=None
) -> pd.DataFrame:
    """Her tablo için en son snapshot_date'te 6 kontrolü çalıştırır.
    Her satır: dataset, tablo, kontrol_adi, durum (ok/uyari/hata), deger,
    esik, mesaj (Türkçe)."""
    df = _with_rolling(table_stats_df)
    if reference_date is None:
        reference_date = df["snapshot_date"].max()

    sla = config["sla"]
    tazelik_esik_saat = sla["tazelik_saat"]
    sapma_esik_yuzde = sla["satir_sapma_yuzde"]
    null_esik = sla["null_orani_esik"]

    now = datetime.combine(reference_date, dtime(9, 0))

    rows = []
    latest = df[df["snapshot_date"] == reference_date]
    for row in latest.itertuples():
        tablo = f"{row.dataset_id}.{row.table_id}"

        saat_farki = (now - row.last_modified_time).total_seconds() / 3600
        durum = "hata" if saat_farki > tazelik_esik_saat else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="tazelik",
                durum=durum,
                deger=round(saat_farki, 1),
                esik=tazelik_esik_saat,
                mesaj=f"Son güncelleme {saat_farki:.1f} saat önce (eşik {tazelik_esik_saat} saat)",
            )
        )

        if pd.notna(row.row_count_7g_ort) and row.row_count_7g_ort > 0:
            sapma = abs(row.row_count - row.row_count_7g_ort) / row.row_count_7g_ort
        else:
            sapma = 0.0
        durum = "uyari" if sapma * 100 > sapma_esik_yuzde else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="satir_sapmasi",
                durum=durum,
                deger=round(sapma * 100, 1),
                esik=sapma_esik_yuzde,
                mesaj=f"Satır sayısı 7 günlük ortalamadan %{sapma * 100:.1f} sapmış (eşik %{sapma_esik_yuzde})",
            )
        )

        durum = "hata" if row.row_count == 0 else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="bos_yukleme",
                durum=durum,
                deger=row.row_count,
                esik=0,
                mesaj="Tabloya bugün hiç satır yüklenmemiş" if durum == "hata" else "Yükleme normal",
            )
        )

        durum = "uyari" if row.null_rate_key_column > null_esik else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="null_patlamasi",
                durum=durum,
                deger=round(row.null_rate_key_column, 4),
                esik=null_esik,
                mesaj=f"Kritik kolonda null oranı %{row.null_rate_key_column * 100:.1f} (eşik %{null_esik * 100:.0f})",
            )
        )

        durum = "hata" if row.duplicate_pk_count > 0 else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="pk_tekilligi",
                durum=durum,
                deger=row.duplicate_pk_count,
                esik=0,
                mesaj=(
                    f"{row.duplicate_pk_count} adet tekrar eden birincil anahtar bulundu"
                    if durum == "hata"
                    else "Birincil anahtar tekil"
                ),
            )
        )

        if pd.notna(row.size_7g_ort) and row.size_7g_ort > 0:
            oran = row.size_bytes / row.size_7g_ort
        else:
            oran = 1.0
        durum = "uyari" if oran > SEMA_BUYUME_KATSAYISI else "ok"
        rows.append(
            dict(
                dataset=row.dataset_id,
                tablo=tablo,
                kontrol_adi="sema_buyumesi",
                durum=durum,
                deger=round(oran, 2),
                esik=SEMA_BUYUME_KATSAYISI,
                mesaj=f"Tablo boyutu 7 günlük ortalamanın {oran:.1f} katı (eşik {SEMA_BUYUME_KATSAYISI}x)",
            )
        )

    return pd.DataFrame(rows)


def table_summary(checks_df: pd.DataFrame, table_stats_df: pd.DataFrame) -> pd.DataFrame:
    """Her tablo için en kötü durum, son güncelleme ve satır sapması."""
    checks_df = checks_df.copy()
    checks_df["_siddet"] = checks_df["durum"].map(SEVERITY_ORDER)
    worst = checks_df.groupby("tablo")["_siddet"].max().reset_index()
    inv = {v: k for k, v in SEVERITY_ORDER.items()}
    worst["en_kotu_durum"] = worst["_siddet"].map(inv)

    latest_date = table_stats_df["snapshot_date"].max()
    latest = table_stats_df[table_stats_df["snapshot_date"] == latest_date].copy()
    latest["tablo"] = latest["dataset_id"] + "." + latest["table_id"]

    sapma = checks_df[checks_df["kontrol_adi"] == "satir_sapmasi"][["tablo", "deger"]].rename(
        columns={"deger": "satir_sapma_yuzde"}
    )

    result = worst.merge(
        latest[["tablo", "row_count", "last_modified_time"]], on="tablo", how="left"
    ).merge(sapma, on="tablo", how="left")
    return result[
        ["tablo", "en_kotu_durum", "row_count", "satir_sapma_yuzde", "last_modified_time"]
    ].sort_values("en_kotu_durum", key=lambda s: s.map(SEVERITY_ORDER), ascending=False)


def row_count_band(table_stats_df: pd.DataFrame, tablo: str, sapma_esik_yuzde: float) -> pd.DataFrame:
    """Seçili tablo için 45 günlük satır sayısı trendi + ±eşik bandı ve
    anomali günleri işaretlenmiş DataFrame."""
    dataset_id, table_id = tablo.split(".", 1)
    df = table_stats_df[
        (table_stats_df["dataset_id"] == dataset_id) & (table_stats_df["table_id"] == table_id)
    ].copy()
    df = df.sort_values("snapshot_date")
    df["row_count_7g_ort"] = df["row_count"].shift(1).rolling(7, min_periods=1).mean()
    df["band_ust"] = df["row_count_7g_ort"] * (1 + sapma_esik_yuzde / 100)
    df["band_alt"] = df["row_count_7g_ort"] * (1 - sapma_esik_yuzde / 100)
    df["anomali"] = df["row_count_7g_ort"].notna() & (
        (df["row_count"] > df["band_ust"]) | (df["row_count"] < df["band_alt"])
    )
    return df
