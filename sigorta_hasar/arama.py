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


def yukle(klasor: Path) -> list[Parca]:
    parcalar = []
    for yol in sorted(klasor.glob("*.md")):
        metin = yol.read_text(encoding="utf-8")
        belge = metin.splitlines()[0].lstrip("# ").strip()
        for blok in re.split(r"^## ", metin, flags=re.M)[1:]:
            bolum, _, govde = blok.partition("\n")
            parcalar.append(Parca(belge, bolum.strip(), " ".join(govde.split())))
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
