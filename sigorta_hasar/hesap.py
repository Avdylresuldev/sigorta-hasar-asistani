"""İlk kurulum, giriş ve kullanıcı yönetimi.

Kurulum kodu: program ilk açıldığında yönetici hesabını, terminaldeki kodu bilen kişi açar.
Böylece ağdaki başka biri kurulumu senden önce yapamaz.
"""

from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import timedelta
from functools import wraps
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from .vt import Vt

EN_AZ_PAROLA = 10
SAHTE_OZET = generate_password_hash(secrets.token_hex())  # olmayan kullanıcıda da aynı süre harcansın


class HesapHatasi(ValueError):
    pass


def gizli_anahtar(klasor: Path) -> bytes:
    """Oturum çerezlerini imzalayan anahtar. İlk açılışta üretilir, yeniden başlatınca oturumlar kapanmaz."""
    yol = klasor / "gizli.key"
    if not yol.exists():
        with os.fdopen(os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(secrets.token_bytes(32))
    return yol.read_bytes()


class Hesaplar:
    def __init__(self, vt: Vt):
        self.vt = vt
        self._denemeler: dict[str, list[float]] = defaultdict(list)

    def var_mi(self) -> bool:
        return self.vt.db.execute("SELECT 1 FROM kullanici WHERE aktif = 1").fetchone() is not None

    def ekle(self, ad: str, parola: str, rol: str = "calisan", birim: str = "") -> None:
        ad = ad.strip()
        if not ad:
            raise HesapHatasi("Kullanıcı adı boş olamaz")
        if self._bul(ad):
            raise HesapHatasi("Bu kullanıcı adı zaten var")
        with self.vt.db as db:
            db.execute("INSERT INTO kullanici (ad, parola, rol, birim) VALUES (?,?,?,?)",
                       (ad, self._ozet(parola), rol, birim))

    def parola_degistir(self, ad: str, parola: str) -> None:
        if not self._bul(ad):
            raise HesapHatasi(f"Kullanıcı yok: {ad}")
        with self.vt.db as db:
            db.execute("UPDATE kullanici SET parola = ? WHERE ad = ?", (self._ozet(parola), ad))

    def kapat(self, kimlik: int) -> None:
        kalan = self.vt.db.execute("SELECT COUNT(*) FROM kullanici WHERE rol = 'yonetici' AND aktif = 1 AND id != ?",
                                   (kimlik,)).fetchone()[0]
        if not kalan:
            raise HesapHatasi("Son yönetici hesabı kapatılamaz")
        with self.vt.db as db:
            db.execute("UPDATE kullanici SET aktif = 0 WHERE id = ?", (kimlik,))

    def dene(self, ad: str, parola: str) -> dict[str, Any] | None:
        """Beş yanlış denemeden sonra o kullanıcı adı bir dakika bekletilir."""
        simdi, anahtar = time.monotonic(), ad.strip().lower()
        self._denemeler[anahtar] = [t for t in self._denemeler[anahtar] if simdi - t < 60]
        if len(self._denemeler[anahtar]) >= 5:
            raise HesapHatasi("Çok fazla yanlış deneme. Bir dakika sonra yeniden deneyin.")
        k = self._bul(ad.strip())
        if check_password_hash(k["parola"] if k else SAHTE_OZET, parola) and k and k["aktif"]:
            self._denemeler.pop(anahtar, None)
            return k
        self._denemeler[anahtar].append(simdi)
        return None

    def getir(self, kimlik: int) -> dict[str, Any] | None:
        r = self.vt.db.execute("SELECT * FROM kullanici WHERE id = ? AND aktif = 1", (kimlik,)).fetchone()
        return dict(r) if r else None

    def hepsi(self) -> list[Any]:
        return self.vt.db.execute("SELECT * FROM kullanici WHERE aktif = 1 ORDER BY ad").fetchall()

    def _bul(self, ad: str) -> dict[str, Any] | None:
        r = self.vt.db.execute("SELECT * FROM kullanici WHERE ad = ?", (ad,)).fetchone()
        return dict(r) if r else None

    @staticmethod
    def _ozet(parola: str) -> str:
        if len(parola) < EN_AZ_PAROLA:
            raise HesapHatasi(f"Parola en az {EN_AZ_PAROLA} karakter olmalı")
        return generate_password_hash(parola)


def yonetici_ister(f: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(f)
    def sarili(*a: Any, **k: Any) -> Any:
        if g.kullanici["rol"] != "yonetici":
            abort(403)
        return f(*a, **k)
    return sarili


def giris_kur(app: Flask, vt: Vt, klasor: Path, kurulum_kodu: str, demo: bool = False,
              acik: Iterable[str] = (), birimler: dict[str, str] | None = None) -> Hesaplar:
    """Giriş sayfalarını ekler ve diğer bütün sayfaları girişe bağlar. `acik`: herkese açık sayfa adları."""
    hesaplar = Hesaplar(vt)
    serbest = {"static", "saglik", "giris", "kurulum", *acik}
    app.jinja_env.globals["en_az_parola"] = EN_AZ_PAROLA
    app.secret_key = gizli_anahtar(klasor)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "evet",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=12), MAX_CONTENT_LENGTH=5 * 1024 * 1024)
    if os.environ.get("VEKIL_ARKASINDA") == "evet":  # nginx, Caddy gibi bir sunucunun arkasında
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    @app.context_processor
    def ortak() -> dict[str, Any]:
        return {"kullanici": g.get("kullanici"), "kurum": vt.ayar("kurum"), "demo": demo, "birimler": birimler or {}}

    @app.before_request
    def kapi() -> Any:
        kaynak = request.headers.get("Origin")
        if request.method == "POST" and kaynak and urlsplit(kaynak).netloc != request.host:
            abort(403)  # başka bir sitenin formu bizim adımıza işlem yapamasın
        if demo:
            g.kullanici = {"id": 0, "ad": "demo", "rol": "yonetici", "birim": ""}
            return None
        k = hesaplar.getir(session.get("id", 0))
        g.kullanici = k if k and session.get("iz") == k["parola"][-16:] else None
        if request.endpoint in serbest or request.endpoint is None:
            return None
        if g.kullanici is None:
            return redirect(url_for("giris" if hesaplar.var_mi() else "kurulum"))
        return None

    @app.get("/saglik")
    def saglik() -> dict[str, bool]:
        vt.db.execute("SELECT 1")
        return {"calisiyor": True}

    def oturum_ac(k: dict[str, Any]) -> None:
        session.clear()
        session.permanent = True
        session.update(id=k["id"], iz=k["parola"][-16:])  # parola değişince eski oturumlar düşer

    @app.route("/kurulum", methods=["GET", "POST"])
    def kurulum() -> Any:
        if hesaplar.var_mi():
            return redirect(url_for("giris"))
        kod = request.values.get("kod", "")
        if request.method == "POST":
            f = request.form
            try:
                if not secrets.compare_digest(kod.strip().encode(), kurulum_kodu.encode()):
                    raise HesapHatasi("Kurulum kodu yanlış. Kod, programın açıldığı pencerede yazıyor.")
                if not f.get("kurum", "").strip():
                    raise HesapHatasi("Kurum adını yazın")
                if f.get("parola") != f.get("parola2"):
                    raise HesapHatasi("İki parola aynı değil")
                hesaplar.ekle(f.get("ad", ""), f.get("parola", ""), "yonetici")
            except HesapHatasi as e:
                flash(str(e), "hata")
            else:
                vt.ayar_yaz("kurum", f["kurum"].strip())
                oturum_ac(hesaplar._bul(f["ad"].strip()))
                return redirect("/")
        return render_template("kurulum.html", kod=kod, en_az=EN_AZ_PAROLA)

    @app.route("/giris", methods=["GET", "POST"])
    def giris() -> Any:
        if not hesaplar.var_mi():
            return redirect(url_for("kurulum"))
        if request.method == "POST":
            try:
                if k := hesaplar.dene(request.form.get("ad", ""), request.form.get("parola", "")):
                    oturum_ac(k)
                    return redirect("/")
                flash("Kullanıcı adı ya da parola yanlış", "hata")
            except HesapHatasi as e:
                flash(str(e), "hata")
        return render_template("giris.html")

    @app.post("/cikis")
    def cikis() -> Any:
        session.clear()
        return redirect(url_for("giris"))

    @app.post("/yonetim/kullanici")
    @yonetici_ister
    def kullanici_ekle() -> Any:
        f = request.form
        try:
            hesaplar.ekle(f.get("ad", ""), f.get("parola", ""), "yonetici" if f.get("rol") == "yonetici" else "calisan",
                          f.get("birim", "") if f.get("birim", "") in (birimler or {}) else "")
            flash(f"{f['ad'].strip()} eklendi", "iyi")
        except HesapHatasi as e:
            flash(str(e), "hata")
        return redirect(url_for("yonetim"))

    @app.post("/yonetim/kullanici/<int:kimlik>/kapat")
    @yonetici_ister
    def kullanici_kapat(kimlik: int) -> Any:
        try:
            hesaplar.kapat(kimlik)
            flash("Hesap kapatıldı", "iyi")
        except HesapHatasi as e:
            flash(str(e), "hata")
        return redirect(url_for("yonetim"))

    @app.post("/parola")
    def parola() -> Any:
        try:
            if not hesaplar.dene(g.kullanici["ad"], request.form.get("eski", "")):
                raise HesapHatasi("Şu anki parola yanlış")
            hesaplar.parola_degistir(g.kullanici["ad"], request.form.get("yeni", ""))
            oturum_ac(hesaplar.getir(g.kullanici["id"]))
            flash("Parola değişti", "iyi")
        except HesapHatasi as e:
            flash(str(e), "hata")
        return redirect(url_for("hesabim"))

    @app.get("/hesabim")
    def hesabim() -> str:
        return render_template("hesabim.html", en_az=EN_AZ_PAROLA)

    return hesaplar
