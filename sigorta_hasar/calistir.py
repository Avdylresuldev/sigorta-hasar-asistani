"""Programı başlatan ortak kısım: ayar dosyası, veri klasörü, sunucu, komutlar."""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
import tempfile
import threading
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path

from flask import Flask

from .hesap import HesapHatasi, Hesaplar
from .vt import Vt


def env_oku(yol: Path = Path(".env")) -> None:
    """.env dosyasındaki AD=değer satırlarını ortama ekler. Var olan değişkeni değiştirmez."""
    if not yol.exists():
        return
    for satir in yol.read_text(encoding="utf-8-sig").splitlines():
        ad, esit, deger = satir.strip().partition("=")
        if esit and not ad.startswith("#"):
            os.environ.setdefault(ad.strip(), deger.strip().strip("\"'"))


def veri_klasoru(ad: str) -> Path:
    if yol := os.environ.get("VERI_KLASORU"):
        return Path(yol)
    if getattr(sys, "frozen", False):  # tek dosyalık .exe: dosya taşınsa da veriler aynı yerde kalır
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / ad
    return Path("kayitlar")


def zaten_acik(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/saglik", timeout=1) as y:
            return y.status == 200
    except OSError:
        return False


def denemek_mi() -> bool:
    print("\n  1  Hemen dene: örnek belgelerle açılır, parola istemez\n  2  Kur: kendi belgelerinle kullan\n")
    try:
        return input("1 ya da 2 yazıp Enter'a bas (boş bırakırsan 1): ").strip() != "2"
    except EOFError:  # klavye bağlı değil: sunucu ya da otomatik deneme
        return False


def baslat(ad: str, port: int, kur: Callable[[Path, str, bool], tuple[Flask, Vt]]) -> None:
    for akis in (sys.stdout, sys.stderr):  # Windows konsolunda Türkçe harf hata vermesin
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8", errors="replace")
    env_oku()
    p = argparse.ArgumentParser(description=ad)
    p.add_argument("komut", nargs="?", choices=["parola"], help="parola: unutulan parolayı yeniler")
    p.add_argument("kullanici", nargs="?")
    p.add_argument("--demo", action="store_true", help="girişsiz, örnek veriyle aç; kapanınca veri silinir")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", port)))
    p.add_argument("--acik", action="store_true", help="ofis ağındaki diğer bilgisayarlar da bağlanabilsin")
    p.add_argument("--ac", action="store_true", help="tarayıcıyı kendiliğinden aç, ilk açılışta ne istediğini sor")
    a = p.parse_args()
    a.ac = a.ac or getattr(sys, "frozen", False)
    if a.demo and a.acik:
        p.error("--demo girişsiz çalışır, bu yüzden ağa açılamaz")

    if not a.komut and zaten_acik(a.port):
        print(f"{ad} zaten açık: http://127.0.0.1:{a.port}/", flush=True)
        if a.ac:
            webbrowser.open(f"http://127.0.0.1:{a.port}/")
        return
    ilk = not (veri_klasoru(ad) / "gizli.key").exists()
    if a.ac and ilk and not (a.demo or a.acik or a.komut) and sys.stdin and sys.stdin.isatty():
        a.demo = denemek_mi()
    klasor = Path(tempfile.mkdtemp()) if a.demo else veri_klasoru(ad)
    klasor.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("Hazırlanıyor…", flush=True)
    kod = os.environ.get("KURULUM_KODU") or secrets.token_hex(4)
    app, vt = kur(klasor, kod, a.demo)
    hesaplar = Hesaplar(vt)

    if a.komut == "parola":
        try:
            hesaplar.parola_degistir(a.kullanici or input("Kullanıcı adı: "), getpass.getpass("Yeni parola: "))
            print("Parola değişti.")
        except HesapHatasi as e:
            sys.exit(str(e))
        return

    adres = f"http://127.0.0.1:{a.port}/"
    if not a.demo and not hesaplar.var_mi():
        adres += f"kurulum?kod={kod}"
        print(f"\nİlk kurulum. Tarayıcıda şu adresi açın:\n  {adres}\nKurulum kodu: {kod}\n", flush=True)
    else:
        print(f"\n{ad} çalışıyor: {adres}\nKapatmak için bu pencereyi kapat.\n", flush=True)
    if a.ac:
        threading.Timer(1.5, webbrowser.open, [adres]).start()
    adres_ip = "0.0.0.0" if a.acik else "127.0.0.1"
    try:
        from waitress import serve
    except ImportError:
        print("waitress kurulu değil, geliştirme sunucusu kullanılıyor.", flush=True)
        app.run(host=adres_ip, port=a.port)
    else:
        serve(app, host=adres_ip, port=a.port, threads=8)
