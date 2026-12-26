"""Dosyaları saklar. Karar yalnızca insandan gelir ve gerekçesiz kaydedilmez."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from .ihbar import Ihbar, KuralOkuyucu, tarih_cevir, tutar_cevir
from .risk import ESIK, Isaret, Olay, Police, eksikler, isaretler

SEMA = """
CREATE TABLE IF NOT EXISTS police (
  no TEXT PRIMARY KEY, urun TEXT, baslangic TEXT, bitis TEXT, teminat INTEGER, plaka TEXT);
CREATE TABLE IF NOT EXISTS dosya (
  id INTEGER PRIMARY KEY, metin TEXT, ihbar_tarihi TEXT, police_no TEXT, olay_tarihi TEXT, tur TEXT,
  plaka TEXT, tutar INTEGER, eksikler TEXT, isaretler TEXT, puan INTEGER, durum TEXT DEFAULT 'yeni');
CREATE TABLE IF NOT EXISTS gunluk (
  id INTEGER PRIMARY KEY, dosya_id INTEGER REFERENCES dosya, zaman TEXT DEFAULT CURRENT_TIMESTAMP,
  kullanici TEXT, eski TEXT, yeni TEXT, gerekce TEXT);
"""
GECISLER = {"yeni": {"incelemede", "onaylandi", "reddedildi"}, "incelemede": {"onaylandi", "reddedildi"},
            "onaylandi": set(), "reddedildi": set()}


class KuralHatasi(ValueError):
    pass


class Okuyucu(Protocol):
    def oku(self, metin: str) -> Ihbar: ...


class Depo:
    def __init__(self, yol: str = ":memory:", okuyucu: Okuyucu | None = None):
        self.db = sqlite3.connect(yol, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SEMA)
        self.okuyucu = okuyucu or KuralOkuyucu()

    def police_ekle(self, **p: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO police VALUES (:no,:urun,:baslangic,:bitis,:teminat,:plaka)", p)
        self.db.commit()

    def police(self, no: str | None) -> Police | None:
        s = self.db.execute("SELECT * FROM police WHERE no = ?", (no,)).fetchone()
        return s and Police(s["no"], s["urun"], date.fromisoformat(s["baslangic"]), date.fromisoformat(s["bitis"]),
                            s["teminat"], s["plaka"])

    def ihbar_al(self, metin: str, bugun: date) -> int:
        i = self.okuyucu.oku(metin)
        olay = Olay(i.police_no, tarih_cevir(i.olay_tarihi), bugun, tutar_cevir(i.tutar), i.plaka)
        p = self.police(olay.police_no)
        isaret = isaretler(olay, p, self._olaylar())
        imlec = self.db.execute(
            "INSERT INTO dosya (metin, ihbar_tarihi, police_no, olay_tarihi, tur, plaka, tutar, eksikler, "
            "isaretler, puan) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (metin, bugun.isoformat(), olay.police_no, olay.olay_tarihi and olay.olay_tarihi.isoformat(), i.tur,
             olay.plaka, olay.tutar, json.dumps(eksikler(olay, p), ensure_ascii=False),
             json.dumps([[x.puan, x.neden] for x in isaret], ensure_ascii=False), sum(x.puan for x in isaret)))
        self.db.commit()
        return imlec.lastrowid

    def karar_ver(self, dosya_id: int, yeni: str, kullanici: str, gerekce: str) -> None:
        d = self.getir(dosya_id)
        if yeni not in GECISLER[d["durum"]]:
            raise KuralHatasi(f"{d['durum']} durumundan {yeni} durumuna geçilemez")
        if not kullanici.strip() or len(gerekce.strip()) < 10:
            raise KuralHatasi("Kararı veren kişi ve en az 10 karakterlik gerekçe zorunlu")
        if yeni == "onaylandi" and d["eksikler"]:
            raise KuralHatasi("Eksikleri olan dosya onaylanamaz")
        if yeni == "onaylandi" and d["durum"] == "yeni" and d["puan"] >= ESIK:
            raise KuralHatasi("Öncelikli dosya önce incelemeye alınmalı")
        self.db.execute("UPDATE dosya SET durum = ? WHERE id = ?", (yeni, dosya_id))
        self.db.execute("INSERT INTO gunluk (dosya_id, kullanici, eski, yeni, gerekce) VALUES (?,?,?,?,?)",
                        (dosya_id, kullanici.strip(), d["durum"], yeni, gerekce.strip()))
        self.db.commit()

    def getir(self, dosya_id: int) -> dict[str, Any]:
        s = self.db.execute("SELECT * FROM dosya WHERE id = ?", (dosya_id,)).fetchone()
        if s is None:
            raise KeyError(dosya_id)
        return self._satir(s)

    def listele(self) -> list[dict[str, Any]]:
        return [self._satir(s) for s in self.db.execute(
            "SELECT * FROM dosya ORDER BY durum IN ('onaylandi', 'reddedildi'), puan DESC, id")]

    def gunluk(self, dosya_id: int) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM gunluk WHERE dosya_id = ? ORDER BY id", (dosya_id,)).fetchall()

    def _olaylar(self) -> list[Olay]:
        return [Olay(s["police_no"], s["olay_tarihi"] and date.fromisoformat(s["olay_tarihi"]),
                     date.fromisoformat(s["ihbar_tarihi"]), s["tutar"], s["plaka"])
                for s in self.db.execute("SELECT * FROM dosya")]

    @staticmethod
    def _satir(s: sqlite3.Row) -> dict[str, Any]:
        d = dict(s)
        d["eksikler"] = json.loads(d["eksikler"])
        d["isaretler"] = [Isaret(*x) for x in json.loads(d["isaretler"])]
        return d


def demo_yukle(depo: Depo, veri: Path) -> None:
    for p in json.loads((veri / "policeler.json").read_text(encoding="utf-8")):
        depo.police_ekle(**p)
    for i in json.loads((veri / "ihbarlar.json").read_text(encoding="utf-8")):
        depo.ihbar_al(i["metin"], date.fromisoformat(i["ihbar_tarihi"]))
