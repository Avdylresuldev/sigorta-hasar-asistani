"""Dışarıdan gelen dosyalar: e-posta (.eml), koşul metni (.pdf, .txt, .md) ve poliçe listesi (.xlsx, .csv)."""

from __future__ import annotations

import csv
import html
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any

from openpyxl import load_workbook
from pypdf import PdfReader

from .arama import kucult
from .ihbar import tarih_cevir, tutar_cevir

SUTUNLAR = {"Poliçe no": "no", "Ürün": "urun", "Başlangıç": "baslangic", "Bitiş": "bitis", "Teminat (TL)": "teminat",
            "Plaka": "plaka"}


class DosyaHatasi(ValueError):
    pass


@dataclass(frozen=True)
class Gelen:
    metin: str
    gonderen: str = ""
    tarih: date | None = None


def yazi(icerik: bytes) -> str:
    try:
        return icerik.decode("utf-8-sig")
    except UnicodeDecodeError:
        return icerik.decode("cp1254", errors="replace")


def ihbar_oku(ad: str, icerik: bytes) -> Gelen:
    if ad.lower().endswith(".txt"):
        return Gelen(yazi(icerik).strip())
    if not ad.lower().endswith(".eml"):
        raise DosyaHatasi("İhbar .eml ya da .txt dosyası olmalı")
    e = message_from_bytes(icerik, policy=policy.default)
    govde = e.get_body(preferencelist=("plain", "html"))
    metin = govde.get_content() if govde else ""
    if govde and govde.get_content_type() == "text/html":
        metin = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", metin)))
    if not metin.strip():
        raise DosyaHatasi("E-postanın içinde yazı yok")
    try:
        gun = parsedate_to_datetime(e["Date"]).date() if e["Date"] else None
    except ValueError:
        gun = None
    konu = str(e["Subject"] or "").strip()
    return Gelen(f"{konu}\n\n{metin.strip()}" if konu else metin.strip(), parseaddr(str(e["From"] or ""))[1], gun)


def kosul_oku(ad: str, icerik: bytes) -> str:
    if ad.lower().endswith((".md", ".txt")):
        metin = yazi(icerik)
    elif ad.lower().endswith(".pdf"):
        try:
            metin = "\n".join(s.extract_text() for s in PdfReader(io.BytesIO(icerik)).pages)
        except Exception as e:  # pypdf bozuk dosyada çok farklı hatalar verir
            raise DosyaHatasi("PDF okunamadı") from e
    else:
        raise DosyaHatasi("Koşul metni .pdf, .txt ya da .md olmalı")
    if len(metin.split()) < 20:
        raise DosyaHatasi("Dosyada yazı bulunamadı. Taranmış bir resim olabilir.")
    return metin


def _gun(d: Any) -> str | None:
    if isinstance(d, datetime):
        return d.date().isoformat()
    return g.isoformat() if (g := tarih_cevir(str(d or ""))) else None


def police_oku(ad: str, icerik: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """(poliçeler, alınamayan satırların nedeni) döndürür."""
    if ad.lower().endswith(".xlsx"):
        try:
            kitap = load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
            satirlar = kitap.active.iter_rows(values_only=True)
        except Exception as e:  # openpyxl bozuk dosyada çok farklı hatalar verir
            raise DosyaHatasi("Excel dosyası açılamadı. Excel'de açıp yeniden kaydet.") from e
    elif ad.lower().endswith(".csv"):
        metin = yazi(icerik)
        satirlar = csv.reader(io.StringIO(metin), delimiter=max(";\t,", key=metin[:2000].count))
    else:
        raise DosyaHatasi("Poliçe listesi .xlsx ya da .csv olmalı")

    def sade(s: Any) -> str:
        return re.sub(r"[^a-zçğıöşü]", "", kucult(str(s or "")).replace("tl", ""))

    satirlar = iter(satirlar)
    bilinen = {sade(b): a for b, a in SUTUNLAR.items()}
    basliklar = [bilinen.get(sade(h)) for h in next(satirlar, ())]
    if eksik := [b for b, a in SUTUNLAR.items() if a != "plaka" and a not in basliklar]:
        raise DosyaHatasi(f"Şu başlıklar bulunamadı: {', '.join(eksik)}. Boş şablonu indirip onu doldur.")
    policeler, hatalar = [], []
    for sira, satir in enumerate(satirlar, 2):
        h = {b: d for b, d in zip(basliklar, satir, strict=False) if b}
        if not any(str(d or "").strip() for d in h.values()):
            continue
        tutar = h["teminat"]
        p = {"no": str(h["no"] or "").strip(), "urun": str(h["urun"] or "").strip(), "baslangic": _gun(h["baslangic"]),
             "bitis": _gun(h["bitis"]), "teminat": int(tutar) if isinstance(tutar, int | float) else
             tutar_cevir(str(tutar or "")), "plaka": str(h.get("plaka") or "").strip().upper() or None}
        if eksik := [b for b, a in SUTUNLAR.items() if a != "plaka" and not p[a]]:
            hatalar.append(f"Satır {sira} alınmadı: {', '.join(eksik)} boş ya da okunamadı")
        elif p["bitis"] < p["baslangic"]:
            hatalar.append(f"Satır {sira} alınmadı: bitiş tarihi başlangıçtan önce")
        else:
            policeler.append(p)
    return policeler, hatalar
