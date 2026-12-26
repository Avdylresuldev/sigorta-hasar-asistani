"""Arama, cevap ve ihbar okuma kalitesini ölçer: python degerlendir.py"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ornek_uret import uret
from sigorta_hasar.arama import Arama, yukle
from sigorta_hasar.cevap import AlintiYazari, Asistan
from sigorta_hasar.ihbar import KuralOkuyucu, tarih_cevir, tutar_cevir

VERI = Path(__file__).parent / "veri"


def arama_olc(govde: int | None) -> tuple[int, int, int]:
    arama = Arama(yukle(VERI / "kosullar"), govde)
    sorular = [s for s in json.loads((VERI / "sorular.json").read_text(encoding="utf-8")) if s["bolum"]]
    sira = [[e.parca.bolum for e in arama.ara(s["soru"], 3)] for s in sorular]
    ilk = sum(b[:1] == [s["bolum"]] for b, s in zip(sira, sorular, strict=True))
    uc = sum(s["bolum"] in b for b, s in zip(sira, sorular, strict=True))
    return ilk, uc, len(sorular)


def cevap_olc(esik: float) -> dict[str, int]:
    asistan = Asistan(Arama(yukle(VERI / "kosullar")), AlintiYazari(), esik)
    sayac: Counter[str] = Counter()
    for s in json.loads((VERI / "sorular.json").read_text(encoding="utf-8")):
        c = asistan.sor(s["soru"])
        if s["bolum"] is None:
            sayac["uydurma" if c.bulundu else "dogru_ret"] += 1
        elif not c.bulundu:
            sayac["gereksiz_ret"] += 1
        else:
            sayac["dogru" if c.kaynaklar[0].bolum == s["bolum"] else "yanlis"] += 1
    return dict(sayac)


def ihbar_olc(adet: int = 400, tohum: int = 99) -> dict[str, float]:
    dogru: Counter[str] = Counter()
    for i in uret(adet, tohum)[1]:
        o, d = KuralOkuyucu().oku(i["metin"]), i["dogru"]
        gun = tarih_cevir(o.olay_tarihi)
        okunan = {"tur": o.tur, "police_no": o.police_no, "plaka": o.plaka, "tutar": tutar_cevir(o.tutar),
                  "olay_tarihi": gun and gun.isoformat()}
        dogru.update(a for a in d if okunan[a] == d[a])
    return {a: dogru[a] / adet for a in ("tur", "olay_tarihi", "police_no", "plaka", "tutar")}


if __name__ == "__main__":
    print("ARAMA (cevabı olan sorular)")
    for ad, govde in (("Kelime olduğu gibi", None), ("İlk 5 harf", 5)):
        ilk, uc, n = arama_olc(govde)
        print(f"  {ad:<20} ilk sırada {ilk}/{n}   ilk üçte {uc}/{n}")
    print("\nCEVAP (eşik yükseldikçe daha az cevap, daha az hata)")
    print(f"  {'Eşik':<6}{'Doğru':>7}{'Yanlış':>8}{'Gereksiz ret':>14}{'Doğru ret':>11}{'Uydurma':>9}")
    for esik in (0.1, 0.2, 0.3, 0.4):
        s = cevap_olc(esik)
        print(f"  {esik:<6}{s.get('dogru', 0):>7}{s.get('yanlis', 0):>8}{s.get('gereksiz_ret', 0):>14}"
              f"{s.get('dogru_ret', 0):>11}{s.get('uydurma', 0):>9}")
    print("\nİHBAR OKUMA (400 yapay ihbar, kural tabanlı okuyucu)")
    for alan, oran in ihbar_olc().items():
        print(f"  {alan:<14}{oran:.1%}")
