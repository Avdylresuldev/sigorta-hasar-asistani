"""kvkk-maskeleme projesinin tek dosyalık kopyası (Avdylresuldev/kvkk-maskeleme)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Bulgu:
    tur: str
    baslangic: int
    bitis: int
    deger: str


def _rakamlar(metin: str) -> str:
    return re.sub(r"\D", "", metin)


def tckn_gecerli(deger: str) -> bool:
    """T.C. kimlik numarasının 10. ve 11. hane sağlaması."""
    d = [int(c) for c in _rakamlar(deger)]
    if len(d) != 11 or d[0] == 0:
        return False
    onuncu = (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10
    return d[9] == onuncu and d[10] == sum(d[:10]) % 10


def iban_gecerli(deger: str) -> bool:
    """TR IBAN: 26 karakter ve ISO 7064 mod 97 sağlaması."""
    s = re.sub(r"\s", "", deger).upper()
    if not re.fullmatch(r"TR\d{24}", s):
        return False
    sayi = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(sayi) % 97 == 1


def kart_gecerli(deger: str) -> bool:
    """Luhn sağlaması."""
    d = [int(c) for c in _rakamlar(deger)]
    if not 13 <= len(d) <= 19:
        return False
    toplam = 0
    for i, r in enumerate(reversed(d)):
        if i % 2:
            r = r * 2 - 9 if r > 4 else r * 2
        toplam += r
    return toplam % 10 == 0


def _hep(_: str) -> bool:
    return True


# Sıra önemli: çakışmada listedeki önce gelen tür kazanır.
KURALLAR: list[tuple[str, re.Pattern[str], Callable[[str], bool]]] = [
    ("EPOSTA", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), _hep),
    ("IBAN", re.compile(r"\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.I), iban_gecerli),
    ("KART", re.compile(r"(?<![\dA-Z])(?<![\dA-Z][ -])\d(?:[ -]?\d){12,18}(?![ -]?\d)"), kart_gecerli),
    (
        "TELEFON",
        re.compile(
            r"(?<!\d)(?:(?:\+90|0)[ .-]?\(?[2-5]\d{2}\)?(?:[ .-]?\d{3})(?:[ .-]?\d{2}){2}"
            r"|5\d{2}[ .-]\d{3}[ .-]\d{2}[ .-]\d{2})(?!\d)"
        ),
        _hep,
    ),
    ("TCKN", re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)"), tckn_gecerli),
    (
        "PLAKA",
        re.compile(r"\b(?:0[1-9]|[1-7]\d|8[01])\s(?:[A-Z]\s\d{4,5}|[A-Z]{2}\s\d{3,4}|[A-Z]{3}\s\d{2,3})\b"),
        _hep,
    ),
]


def bul(metin: str) -> list[Bulgu]:
    """Çakışmayan bulguları metindeki sırasıyla döndürür."""
    secilen: list[Bulgu] = []
    for tur, desen, gecerli in KURALLAR:
        for m in desen.finditer(metin):
            if not gecerli(m.group()):
                continue
            if any(m.start() < b.bitis and b.baslangic < m.end() for b in secilen):
                continue
            secilen.append(Bulgu(tur, m.start(), m.end(), m.group()))
    return sorted(secilen, key=lambda b: b.baslangic)


class SizintiHatasi(RuntimeError):
    """Dışarı gidecek metinde maskelenmemiş veri kaldı."""


def _sade(tur: str, deger: str) -> str:
    """Aynı numaranın farklı yazımları aynı etiketi alsın."""
    if tur == "EPOSTA":
        return deger.lower()
    sade = re.sub(r"[\s().-]", "", deger).upper()
    if tur == "TELEFON":
        return sade.removeprefix("+90").removeprefix("0")
    return sade


@dataclass
class Maskeleyici:
    """Bir konuşma boyunca aynı değere hep aynı etiketi verir.

    Eşleme tablosu yalnızca bellekte durur; diske ya da modele gitmez.
    """

    _etiket: dict[tuple[str, str], str] = field(default_factory=dict)
    _asil: dict[str, str] = field(default_factory=dict)
    _sayac: Counter[str] = field(default_factory=Counter)

    def maskele(self, metin: str) -> str:
        parcalar, son = [], 0
        for b in bul(metin):
            anahtar = (b.tur, _sade(b.tur, b.deger))
            if anahtar not in self._etiket:
                self._sayac[b.tur] += 1
                etiket = f"[{b.tur}_{self._sayac[b.tur]}]"
                self._etiket[anahtar] = etiket
                self._asil[etiket] = b.deger
            parcalar += [metin[son : b.baslangic], self._etiket[anahtar]]
            son = b.bitis
        return "".join(parcalar) + metin[son:]

    def geri_ac(self, metin: str) -> str:
        return re.sub(r"\[[A-Z]+_\d+\]", lambda m: self._asil.get(m.group(), m.group()), metin)

    def sizinti_kontrol(self, metin: str) -> None:
        """Gönderimden hemen önceki son kapı."""
        kalan = {b.tur for b in bul(metin)}
        if kalan:
            raise SizintiHatasi(f"Maskelenmemiş veri: {', '.join(sorted(kalan))}")
