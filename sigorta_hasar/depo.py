"""Dosyaları saklar. Karar yalnızca insandan gelir ve gerekçesiz kaydedilmez."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

from .arama import Parca, bol
from .ihbar import TUR_ADI, Ihbar, KuralOkuyucu, tarih_cevir, tutar_cevir
from .risk import ESIK, Eksik, Isaret, Olay, Police, eksikler, isaretler
from .vt import KayitYok, Vt

SEMA = """
CREATE TABLE IF NOT EXISTS police (
  no TEXT PRIMARY KEY, urun TEXT, baslangic TEXT, bitis TEXT, teminat INTEGER, plaka TEXT);
CREATE TABLE IF NOT EXISTS dosya (
  id INTEGER PRIMARY KEY, metin TEXT, gonderen TEXT DEFAULT '', ihbar_tarihi TEXT, ham TEXT, police_no TEXT,
  olay_tarihi TEXT, tur TEXT, plaka TEXT, tutar INTEGER, eksikler TEXT, isaretler TEXT, puan INTEGER,
  durum TEXT DEFAULT 'yeni');
CREATE TABLE IF NOT EXISTS gunluk (
  id INTEGER PRIMARY KEY, dosya_id INTEGER REFERENCES dosya, zaman TEXT, kullanici TEXT, olay TEXT, gerekce TEXT);
CREATE TABLE IF NOT EXISTS kosul (id INTEGER PRIMARY KEY, ad TEXT UNIQUE, metin TEXT);
"""
GECISLER = {"yeni": {"incelemede", "onaylandi", "reddedildi"}, "incelemede": {"onaylandi", "reddedildi"},
            "onaylandi": set(), "reddedildi": set()}
DURUM_ADI = {"yeni": "Yeni", "incelemede": "İncelemede", "onaylandi": "Onaylandı", "reddedildi": "Reddedildi"}


class KuralHatasi(ValueError):
    pass


class Okuyucu(Protocol):
    def oku(self, metin: str) -> Ihbar: ...


class Depo:
    def __init__(self, vt: Vt | None = None, okuyucu: Okuyucu | None = None):
        self.vt = vt or Vt(":memory:", "")
        self.db.executescript(SEMA)
        self.okuyucu = okuyucu or KuralOkuyucu()

    @property
    def db(self) -> sqlite3.Connection:
        return self.vt.db

    # Poliçeler ve koşullar

    def police_ekle(self, **p: Any) -> None:
        with self.db as db:
            db.execute("INSERT OR REPLACE INTO police VALUES (:no,:urun,:baslangic,:bitis,:teminat,:plaka)", p)

    def police(self, no: str | None) -> Police | None:
        s = self.db.execute("SELECT * FROM police WHERE no = ?", (no,)).fetchone()
        return s and Police(s["no"], s["urun"], date.fromisoformat(s["baslangic"]), date.fromisoformat(s["bitis"]),
                            s["teminat"], s["plaka"])

    def policeler(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM police ORDER BY no").fetchall()

    def kosul_ekle(self, ad: str, metin: str) -> None:
        with self.db as db:
            db.execute("INSERT OR REPLACE INTO kosul (ad, metin) VALUES (?,?)", (ad, metin))

    def kosul_sil(self, kimlik: int) -> None:
        with self.db as db:
            db.execute("DELETE FROM kosul WHERE id = ?", (kimlik,))

    def kosullar(self) -> list[tuple[int, str, list[Parca]]]:
        satirlar = self.db.execute("SELECT * FROM kosul ORDER BY ad")
        return [(r["id"], r["ad"], bol(r["metin"], r["ad"])) for r in satirlar]

    # Dosyalar

    def ihbar_al(self, metin: str, bugun: date, gonderen: str = "", kim: str = "program") -> int:
        i = self.okuyucu.oku(metin)
        no = i.police_no if self.police(i.police_no) else self._gecen_police(metin) or i.police_no
        olay = Olay(no, tarih_cevir(i.olay_tarihi), bugun, tutar_cevir(i.tutar), i.plaka)
        with self.db as db:
            kimlik = db.execute("INSERT INTO dosya (metin, gonderen, ihbar_tarihi, ham, tur) VALUES (?,?,?,?,?)",
                                (metin, gonderen, bugun.isoformat(), i.model_dump_json(), i.tur)).lastrowid
            self._degerlendir(kimlik, olay)
            self._yaz(kimlik, kim, "Dosya açıldı", "")
        return kimlik

    def _gecen_police(self, metin: str) -> str | None:
        """Her şirketin numara biçimi farklıdır: metinde kayıtlı poliçelerden birinin numarası geçiyor mu?"""
        duz = re.sub(r"[\s-]", "", metin).upper()
        gecen = [r["no"] for r in self.policeler() if re.sub(r"[\s-]", "", r["no"]).upper() in duz]
        return gecen[0] if len(gecen) == 1 else None

    def duzelt(self, dosya_id: int, alanlar: dict[str, str], kim: str) -> None:
        """Müşteriden gelen bilgi ya da yanlış okunan alan elle girilir; eksikler ve öncelik yeniden hesaplanır."""
        d = self.getir(dosya_id)
        if d["durum"] in ("onaylandi", "reddedildi"):
            raise KuralHatasi("Kapanmış dosya değiştirilemez")
        gun = alanlar.get("olay_tarihi", "").strip()
        if gun and not tarih_cevir(gun):
            raise KuralHatasi("Olay tarihi 15.12.2026 gibi yazılmalı")
        tur = alanlar.get("tur") if alanlar.get("tur") in TUR_ADI else d["tur"]
        yeni = Olay(alanlar.get("police_no", "").strip() or None, tarih_cevir(gun),
                    date.fromisoformat(d["ihbar_tarihi"]), tutar_cevir(alanlar.get("tutar")),
                    alanlar.get("plaka", "").strip().upper() or None)
        eski = {"Poliçe no": d["police_no"], "Olay tarihi": d["olay_tarihi"], "Tutar": d["tutar"], "Plaka": d["plaka"],
                "Tür": TUR_ADI[d["tur"]]}
        son = {"Poliçe no": yeni.police_no, "Olay tarihi": yeni.olay_tarihi and yeni.olay_tarihi.isoformat(),
               "Tutar": yeni.tutar, "Plaka": yeni.plaka, "Tür": TUR_ADI[tur]}
        with self.db as db:
            db.execute("UPDATE dosya SET tur = ? WHERE id = ?", (tur, dosya_id))
            self._degerlendir(dosya_id, yeni)
            self._yaz(dosya_id, kim, "Bilgi değişti", "; ".join(
                f"{a}: {eski[a] or 'boş'} → {son[a] or 'boş'}" for a in eski if eski[a] != son[a]) or "Değişiklik yok")

    def _degerlendir(self, dosya_id: int, o: Olay) -> None:
        p = self.police(o.police_no)
        isaret = isaretler(o, p, self._olaylar(haric=dosya_id))
        self.db.execute(
            "UPDATE dosya SET police_no = ?, olay_tarihi = ?, plaka = ?, tutar = ?, eksikler = ?, isaretler = ?, "
            "puan = ? WHERE id = ?",
            (o.police_no, o.olay_tarihi and o.olay_tarihi.isoformat(), o.plaka, o.tutar,
             json.dumps([[e.kod, e.mesaj] for e in eksikler(o, p)], ensure_ascii=False),
             json.dumps([[x.puan, x.neden, x.yap] for x in isaret], ensure_ascii=False), sum(x.puan for x in isaret),
             dosya_id))

    def karar_ver(self, dosya_id: int, yeni: str, kullanici: str, gerekce: str) -> None:
        d = self.getir(dosya_id)
        if yeni not in GECISLER[d["durum"]]:
            raise KuralHatasi(f"{DURUM_ADI[d['durum']]} durumundan {DURUM_ADI.get(yeni, yeni)} durumuna geçilemez")
        if not kullanici.strip() or len(gerekce.strip()) < 10:
            raise KuralHatasi("Kararı veren kişi ve en az 10 karakterlik gerekçe zorunlu")
        if yeni == "onaylandi" and d["eksikler"]:
            raise KuralHatasi("Eksikleri olan dosya onaylanamaz")
        if yeni == "onaylandi" and d["durum"] == "yeni" and d["puan"] >= ESIK:
            raise KuralHatasi("Öncelikli dosya önce incelemeye alınmalı")
        with self.db as db:
            db.execute("UPDATE dosya SET durum = ? WHERE id = ?", (yeni, dosya_id))
            self._yaz(dosya_id, kullanici.strip(), DURUM_ADI[yeni], gerekce.strip())

    def getir(self, dosya_id: int) -> dict[str, Any]:
        s = self.db.execute("SELECT * FROM dosya WHERE id = ?", (dosya_id,)).fetchone()
        if s is None:
            raise KayitYok(dosya_id)
        return self._satir(s)

    def listele(self) -> list[dict[str, Any]]:
        return [self._satir(s) for s in self.db.execute(
            "SELECT * FROM dosya ORDER BY durum IN ('onaylandi', 'reddedildi'), puan DESC, id")]

    def gunluk(self, dosya_id: int) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM gunluk WHERE dosya_id = ? ORDER BY id", (dosya_id,)).fetchall()

    def _yaz(self, dosya_id: int | None, kim: str, olay: str, gerekce: str) -> None:
        self.db.execute("INSERT INTO gunluk (dosya_id, zaman, kullanici, olay, gerekce) VALUES (?,?,?,?,?)",
                        (dosya_id, datetime.now().strftime("%d.%m.%Y %H:%M"), kim, olay, gerekce))

    def _olaylar(self, haric: int) -> list[Olay]:
        return [Olay(s["police_no"], s["olay_tarihi"] and date.fromisoformat(s["olay_tarihi"]),
                     date.fromisoformat(s["ihbar_tarihi"]), s["tutar"], s["plaka"])
                for s in self.db.execute("SELECT * FROM dosya WHERE id != ?", (haric,))]

    @staticmethod
    def _satir(s: sqlite3.Row) -> dict[str, Any]:
        d = dict(s)
        d["eksikler"] = [Eksik(*x) for x in json.loads(d["eksikler"])]
        d["isaretler"] = [Isaret(*x) for x in json.loads(d["isaretler"])]
        d["ham"] = json.loads(d["ham"])
        return d


def ornek_yukle(depo: Depo, veri: Path) -> None:
    for p in json.loads((veri / "policeler.json").read_text(encoding="utf-8")):
        depo.police_ekle(**p)
    for yol in sorted((veri / "kosullar").glob("*.md")):
        metin = yol.read_text(encoding="utf-8")
        depo.kosul_ekle(metin.splitlines()[0].lstrip("# ").strip(), metin)
    if not depo.listele():
        for i in json.loads((veri / "ihbarlar.json").read_text(encoding="utf-8")):
            depo.ihbar_al(i["metin"], date.fromisoformat(i["ihbar_tarihi"]))
