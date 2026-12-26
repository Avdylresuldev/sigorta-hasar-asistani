"""Web arayüzü ve JSON API."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from flask import Flask, abort, redirect, render_template, request, url_for

from .arama import Arama, yukle
from .cevap import AlintiYazari, Asistan
from .depo import GECISLER, Depo, KuralHatasi
from .ihbar import TUR_ADI, ClaudeOkuyucu, KuralOkuyucu
from .maskeleme import Maskeleyici
from .risk import ESIK

DURUM_ADI = {"yeni": "Yeni", "incelemede": "İncelemede", "onaylandi": "Onaylandı", "reddedildi": "Reddedildi"}


def uygulama(depo: Depo | None = None, asistan: Asistan | None = None,
             kosullar: Path = Path("veri/kosullar")) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    claude = bool(os.environ.get("ANTHROPIC_API_KEY"))
    depo = depo or Depo(os.environ.get("HASAR_DB", "hasar.db"), ClaudeOkuyucu() if claude else KuralOkuyucu())
    asistan = asistan or Asistan(Arama(yukle(kosullar)))
    yontem = "yerel kurallar" if isinstance(asistan.yazar, AlintiYazari) else "Claude"
    app.jinja_env.globals.update(TUR=TUR_ADI, DURUM=DURUM_ADI, GECIS=GECISLER, ESIK=ESIK, yontem=yontem)
    app.jinja_env.filters["tl"] = lambda t: "yazılmamış" if t is None else f"{t:,} TL".replace(",", ".")

    @app.before_request
    def ayni_kaynak() -> None:
        """Başka bir sitenin formu bu sunucuya istek göndermesin."""
        kaynak = request.headers.get("Origin")
        if request.method == "POST" and kaynak and urlsplit(kaynak).netloc != request.host:
            abort(403)

    def dosya_getir(kimlik: int) -> dict[str, Any]:
        try:
            return depo.getir(kimlik)
        except KeyError:
            abort(404)

    @app.get("/")
    def liste() -> str:
        return render_template("liste.html", dosyalar=depo.listele())

    @app.post("/ihbar")
    def ihbar() -> Any:
        metin = request.form.get("metin", "").strip()
        if not metin:
            abort(400)
        return redirect(url_for("dosya", kimlik=depo.ihbar_al(metin, date.today())))

    @app.get("/dosya/<int:kimlik>")
    def dosya(kimlik: int, hata: str | None = None) -> str:
        d = dosya_getir(kimlik)
        soru = request.args.get("soru", "").strip()
        return render_template("dosya.html", d=d, hata=hata, soru=soru, cevap=asistan.sor(soru) if soru else None,
                               maskeli=Maskeleyici().maskele(d["metin"]), gunluk=depo.gunluk(kimlik))

    @app.post("/dosya/<int:kimlik>/karar")
    def karar(kimlik: int) -> Any:
        dosya_getir(kimlik)
        try:
            depo.karar_ver(kimlik, *(request.form.get(a, "") for a in ("yeni", "kullanici", "gerekce")))
        except KuralHatasi as e:
            return dosya(kimlik, str(e)), 422
        return redirect(url_for("dosya", kimlik=kimlik))

    @app.post("/api/soru")
    def api_soru() -> Any:
        soru = str((request.get_json(silent=True) or {}).get("soru", "")).strip()
        if not soru:
            return {"hata": "soru alanı zorunlu"}, 400
        c = asistan.sor(soru)
        return {"cevap": c.metin, "bulundu": c.bulundu,
                "kaynaklar": [{"belge": p.belge, "bolum": p.bolum} for p in c.kaynaklar]}

    return app
