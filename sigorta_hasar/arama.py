"""Poliçe koşullarında arama: BM25 ve ilk beş harfe indirgeme.

Türkçe eklemeli bir dildir: "hasarın", "hasarlarda" ve "hasarı" aynı köktendir.
Tam kök çözümleyici yerine kelimenin ilk beş harfi kullanılır. Basittir, bağımlılık
istemez ve etkisi degerlendir.py ile ölçülür.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ONEMSIZ = set("""acaba ama ben bana beni benim bir biri biz bu bunu çok da daha de diye en gibi hangi hem her için ile
ise kaç ki kim mı mi mu mü misiniz mıyım miyim musunuz nasıl ne neden nerede o olan olarak olur siz şu var ve veya
veriyor ya yapılır yok zaman kadar lazım eder ederim öder ödenir""".split())


def kucult(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower().replace("â", "a").replace("î", "i")


def kelimeler(metin: str, govde: int | None = 5) -> list[str]:
    hepsi = [k for k in re.findall(r"\w+", kucult(metin)) if k not in ONEMSIZ and len(k) > 1]
    return [k[:govde] for k in hepsi] if govde else hepsi


@dataclass(frozen=True)
class Parca:
    belge: str
    bolum: str
    metin: str


@dataclass(frozen=True)
class Eslesme:
    parca: Parca
    puan: float
    kapsama: float  # sorudaki ayırt edici kelimelerin ne kadarı bu parçada geçiyor


# "## Cam hasarı", "Madde 4 - Hırsızlık", "A.3. Teminat dışı hâller", "5. İtiraz" ya da tamamı büyük harf kısa satır
NUMARA = r"(?:madde\s+\d+|[A-Z]\.\d+(?:\.\d+)*|\d{1,2}(?:\.\d+)*)"
BASLIK = re.compile(rf"^(?:#{{1,4}}\s+(.+)|({NUMARA}[.)\-– ]+\S.{{2,80}}))$", re.I)


def _baslik(satir: str) -> str | None:
    s = satir.strip()
    if m := BASLIK.match(s):
        return None if s.endswith((",", ";")) or (m[2] and s.endswith(".")) else (m[1] or m[2]).strip()
    return s if 4 < len(s) < 80 and s.isupper() and not s.endswith(".") else None


def bol(metin: str, belge: str, azami: int = 160) -> list[Parca]:
    """Koşul metnini başlıklarına göre böler. Çok uzun bölüm, cümle sınırından parçalara ayrılır."""
    satirlar = metin.splitlines()
    if satirlar and re.match(r"#\s+", satirlar[0]):
        belge, satirlar = satirlar[0].lstrip("# ").strip(), satirlar[1:]
    bolumler: list[tuple[str, list[str]]] = [("Giriş", [])]
    for satir in satirlar:
        if b := _baslik(satir):
            bolumler.append((b, []))
        else:
            bolumler[-1][1].append(satir)
    parcalar = []
    for bolum, govde in bolumler:
        cumleler, grup = re.split(r"(?<=[.!?])\s+", " ".join(" ".join(govde).split())), []
        for c in filter(None, cumleler):
            grup.append(c)
            if len(" ".join(grup).split()) >= azami:
                parcalar.append(Parca(belge, bolum, " ".join(grup)))
                grup = []
        if grup:
            parcalar.append(Parca(belge, bolum, " ".join(grup)))
    return parcalar


def yukle(klasor: Path) -> list[Parca]:
    parcalar = [p for yol in sorted(klasor.glob("*.md")) for p in bol(yol.read_text(encoding="utf-8"), yol.stem)]
    if not parcalar:
        raise FileNotFoundError(f"Koşul metni bulunamadı: {klasor}")
    return parcalar


class Arama:
    def __init__(self, parcalar: list[Parca], govde: int | None = 5, k1: float = 1.4, b: float = 0.6):
        self.parcalar, self.govde, self.k1, self.b = parcalar, govde, k1, b
        # Başlık iki kez sayılır: konu kelimeleri orada toplanır.
        self.sayac = [Counter(kelimeler(f"{p.bolum} {p.bolum} {p.metin}", govde)) for p in parcalar]
        self.uzunluk = [sum(s.values()) for s in self.sayac]
        self.ortalama = sum(self.uzunluk) / len(parcalar)
        gecen = Counter(k for s in self.sayac for k in s)
        self.idf = {k: math.log(1 + (len(parcalar) - n + 0.5) / (n + 0.5)) for k, n in gecen.items()}
        self.bilinmeyen_idf = math.log(1 + (len(parcalar) + 0.5) / 0.5)

    def ara(self, soru: str, adet: int = 3) -> list[Eslesme]:
        aranan = set(kelimeler(soru, self.govde))
        agirlik = sum(self.idf.get(k, self.bilinmeyen_idf) for k in aranan)
        sonuc = []
        for parca, sayac, uzunluk in zip(self.parcalar, self.sayac, self.uzunluk, strict=True):
            ortak = [k for k in aranan if k in sayac]
            if not ortak:
                continue
            norm = self.k1 * (1 - self.b + self.b * uzunluk / self.ortalama)
            puan = sum(self.idf[k] * sayac[k] * (self.k1 + 1) / (sayac[k] + norm) for k in ortak)
            sonuc.append(Eslesme(parca, puan, sum(self.idf[k] for k in ortak) / agirlik))
        return sorted(sonuc, key=lambda e: -e.puan)[:adet]
