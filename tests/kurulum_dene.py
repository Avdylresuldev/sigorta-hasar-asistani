"""Çalışan programı dışarıdan dener: kurar, ihbar bırakır, eksiği tamamlar.

python tests/kurulum_dene.py             ilk kurulum
python tests/kurulum_dene.py --tekrar    yeniden başlatınca kayıtlar duruyor mu?

GitHub Actions bunu temiz Windows, Mac ve Linux makinelerinde çalıştırır. Ek kütüphane istemez.
"""

import http.cookiejar
import os
import sys
import time
import urllib.parse
import urllib.request

ADRES = "http://127.0.0.1:5002"
HESAP = {"ad": "deneme", "parola": "yalnizca-deneme-icin"}
acici = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def iste(yol: str, form: dict | None = None) -> str:
    veri = None if form is None else urllib.parse.urlencode(form).encode()
    with acici.open(ADRES + yol, veri, timeout=60) as y:
        return y.read().decode("utf-8", errors="replace")


def bekle(saniye: int = 240) -> None:
    son = time.monotonic() + saniye
    while time.monotonic() < son:
        try:
            iste("/saglik")
            return
        except OSError:
            time.sleep(1)
    sys.exit("Program açılmadı")


if __name__ == "__main__":
    bekle()
    if "--tekrar" in sys.argv:
        iste("/giris", HESAP)
        assert "Karar verebilirsin" in iste("/dosya/25"), "kayıtlar kaybolmuş"
        sys.exit(print("Yeniden başlatınca kayıtlar duruyor"))
    iste("/kurulum", {**HESAP, "parola2": HESAP["parola"], "kurum": "Deneme Sigorta",
                      "kod": os.environ["KURULUM_KODU"]})
    assert "Bugün 24 dosya bekliyor" in iste("/ornek", {}), "örnekler yüklenemedi"
    metin = "Camım çatladı. Olay tarihi 10.12.2026, poliçem POL-10058, plaka 28 DEF 927."
    assert "Tahmini tutar yazılmamış" in iste("/yukle", {"metin": metin}), "eksik bulunamadı"
    bilgi = {"police_no": "POL-10058", "olay_tarihi": "10.12.2026", "plaka": "28 DEF 927", "tutar": "4500"}
    assert "Karar verebilirsin" in iste("/dosya/25", bilgi), "eksik tamamlanamadı"
    print("Kuruldu, eksiği buldu, tamamlanınca dosya karara hazır oldu")
