"""Web arayüzü ve JSON API. Başlatmak için: python -m sigorta_hasar"""

from __future__ import annotations

import io
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from flask import Flask, Response, flash, g, redirect, render_template, request, url_for
from openpyxl import Workbook
from werkzeug.exceptions import HTTPException, NotFound

from .arama import Arama
from .cevap import Asistan, ClaudeYazari, Yazar
from .depo import DURUM_ADI, GECISLER, Depo, KuralHatasi, ornek_yukle
from .dosya_oku import SUTUNLAR, DosyaHatasi, Gelen, ihbar_oku, kosul_oku, police_oku
from .hesap import giris_kur, yonetici_ister
from .ihbar import TUR_ADI, ClaudeOkuyucu
from .rehber import isaretli_metin, isler, karar_mesaji, madde
from .risk import ESIK
from .vt import KayitYok, Vt

VERI = Path(__file__).parent.parent / "veri"
ALAN = {"police_no": "Poliçe no", "olay_tarihi": "Olay tarihi", "plaka": "Plaka", "tutar": "Tutar",
        "gizli": "Kişisel veri, Claude'a gönderilmez"}


def tl(t: int | None) -> str:
    return "" if t is None else f"{t:,}".replace(",", ".")


def gun_yaz(s: str | None) -> str:
    return date.fromisoformat(s).strftime("%d.%m.%Y") if s else ""


def uygulama(klasor: Path, kurulum_kodu: str = "", demo: bool = False, yazar: Yazar | None = None) -> tuple[Flask, Vt]:
    """yazar yalnızca testte verilir."""
    app = Flask(__name__)
    vt = Vt(klasor / "hasar.db", "")
    giris_kur(app, vt, klasor, kurulum_kodu, demo)
    if demo:
        vt.ayar_yaz("kurum", "Örnek Sigorta A.Ş.")

    def anahtar() -> str:
        return vt.ayar("claude_anahtari") or os.environ.get("ANTHROPIC_API_KEY", "")

    def depo() -> Depo:
        return Depo(vt, ClaudeOkuyucu(anahtar=anahtar()) if anahtar() else None)

    def arama() -> Arama | None:
        parcalar = [p for _, _, liste in depo().kosullar() for p in liste]
        return Arama(parcalar) if parcalar else None

    def sor(soru: str) -> Any:
        a = arama()
        if a is None:
            flash("Önce Poliçeler sayfasından koşul metnini yükle.", "hata")
            return None
        return Asistan(a, yazar or (ClaudeYazari(anahtar=anahtar()) if anahtar() else None)).sor(soru)

    if demo:
        ornek_yukle(depo(), VERI)

    app.jinja_env.globals.update(TUR=TUR_ADI, DURUM=DURUM_ADI, GECIS=GECISLER, ESIK=ESIK, ALAN=ALAN, tl=tl,
                                 gun_yaz=gun_yaz)

    @app.context_processor
    def ek() -> dict[str, Any]:
        return {"okuma": "Claude" if anahtar() else "kurallar"}

    @app.after_request
    def basliklar(y: Response) -> Response:
        y.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "frame-ancestors 'none'; form-action 'self'")
        y.headers["X-Content-Type-Options"] = "nosniff"
        return y

    @app.errorhandler(HTTPException)
    def hata(e: HTTPException) -> Any:
        if request.path.startswith("/api/"):
            return {"hata": e.name}, e.code
        metin = {403: "Bu işlem için yetkin yok.", 404: "Aradığın kayıt burada yok.",
                 413: "Dosya çok büyük, en çok 5 MB olabilir."}
        return render_template("hata.html", metin=metin.get(e.code or 500, "Beklenmeyen bir sorun oluştu.")), e.code

    @app.errorhandler(KayitYok)
    def kayit_yok(_: KayitYok) -> Any:
        return hata(NotFound())

    @app.errorhandler(KuralHatasi)
    def kural_hatasi(e: KuralHatasi) -> Any:
        flash(f"{e}. Hiçbir kayıt değişmedi.", "hata")
        kimlik = (request.view_args or {}).get("kimlik")
        return redirect(url_for("dosya", kimlik=kimlik) if kimlik else "/")

    # --- Dosyalar ---

    @app.get("/")
    def bugun_sayfasi() -> str:
        dosyalar = depo().listele()
        return render_template("bugun.html", isler=isler(dosyalar, vt.ayar("kurum"), arama()), toplam=len(dosyalar),
                               police_var=bool(depo().policeler()), kosul_var=bool(depo().kosullar()))

    @app.post("/ornek")
    def ornek() -> Any:
        ornek_yukle(depo(), VERI)
        return redirect("/")

    @app.post("/yukle")
    def form_yukle() -> Any:
        """E-posta dosyası bırakılır ya da metin yapıştırılır."""
        gelenler: list[Gelen] = []
        if metin := request.form.get("metin", "").strip():
            gelenler.append(Gelen(metin[:20000]))
        for d in request.files.getlist("dosya"):
            if d.filename:
                try:
                    gelenler.append(ihbar_oku(d.filename, d.read()))
                except DosyaHatasi as e:
                    flash(f"{d.filename}: {e}", "hata")
        kimlikler = [depo().ihbar_al(x.metin, x.tarih or date.today(), x.gonderen, g.kullanici["ad"]) for x in gelenler]
        if len(kimlikler) == 1:
            return redirect(url_for("dosya", kimlik=kimlikler[0]))
        if kimlikler:
            flash(f"{len(kimlikler)} dosya açıldı.", "iyi")
        return redirect("/")

    @app.get("/dosyalar")
    def dosyalar() -> str:
        return render_template("dosyalar.html", dosyalar=depo().listele())

    @app.get("/dosyalar.xlsx")
    def dosya_excel() -> Response:
        kitap, cikti = Workbook(), io.BytesIO()
        s = kitap.active
        s.append(["No", "İhbar", "Tür", "Poliçe", "Olay", "Plaka", "Tutar", "Öncelik", "Durum", "Eksikler"])
        for d in depo().listele():
            s.append([d["id"], d["ihbar_tarihi"], TUR_ADI[d["tur"]], d["police_no"], d["olay_tarihi"], d["plaka"],
                      d["tutar"], d["puan"], DURUM_ADI[d["durum"]], "; ".join(map(str, d["eksikler"]))])
            for h in s[s.max_row]:
                if h.data_type == "f":  # "=" ile başlayan metin formül olarak çalışmasın
                    h.data_type = "s"
        kitap.save(cikti)
        return indir(cikti.getvalue(), "hasar-dosyalari.xlsx")

    def indir(veri: bytes, ad: str) -> Response:
        return Response(veri, mimetype="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename={ad}"})

    @app.route("/dosya/<int:kimlik>", methods=["GET", "POST"])
    def dosya(kimlik: int) -> Any:
        if request.method == "POST":
            depo().duzelt(kimlik, request.form.to_dict(), g.kullanici["ad"])
            flash("Kaydedildi, eksikler yeniden kontrol edildi.", "iyi")
            return redirect(url_for("dosya", kimlik=kimlik))
        d, soru, a = depo().getir(kimlik), request.args.get("soru", "").strip()[:500], arama()
        gunluk = depo().gunluk(kimlik)
        return render_template("dosya.html", d=d, parcalar=isaretli_metin(d), madde=madde(d, a), gunluk=gunluk,
                               soru=soru, cevap=sor(soru) if soru else None, police=depo().police(d["police_no"]),
                               isler=isler([d], vt.ayar("kurum"), a),
                               son_mesaj=karar_mesaji(d, gunluk[-1]["gerekce"], vt.ayar("kurum")))

    @app.post("/dosya/<int:kimlik>/karar")
    def karar(kimlik: int) -> Any:
        yeni = request.form.get("yeni", "")
        depo().karar_ver(kimlik, yeni, g.kullanici["ad"], request.form.get("gerekce", ""))
        flash(f"Dosya: {DURUM_ADI[yeni].replace('İ', 'i').lower()}.", "iyi")
        return redirect(url_for("dosya", kimlik=kimlik))

    # --- Soru, poliçe, koşul ---

    @app.get("/sor")
    def soru_sayfasi() -> str:
        soru = request.args.get("soru", "").strip()[:500]
        return render_template("sor.html", soru=soru, cevap=sor(soru) if soru else None)

    @app.get("/policeler")
    def policeler() -> str:
        return render_template("policeler.html", policeler=depo().policeler(), kosullar=depo().kosullar())

    @app.post("/policeler")
    def police_yukle() -> Any:
        try:
            if (d := request.files.get("policeler")) and d.filename:
                liste, hatalar = police_oku(d.filename, d.read())
                for p in liste:
                    depo().police_ekle(**p)
                flash(f"{len(liste)} poliçe alındı.", "iyi")
                for h in hatalar[:20]:
                    flash(h, "hata")
            if (d := request.files.get("kosul")) and d.filename:
                depo().kosul_ekle(Path(d.filename).stem, kosul_oku(d.filename, d.read()))
                flash("Koşul metni alındı. Sorular artık buna göre cevaplanır.", "iyi")
        except DosyaHatasi as e:
            flash(str(e), "hata")
        return redirect(url_for("policeler"))

    @app.post("/kosul/<int:no>/sil")
    @yonetici_ister
    def kosul_sil(no: int) -> Any:
        depo().kosul_sil(no)
        return redirect(url_for("policeler"))

    @app.get("/police-sablonu.xlsx")
    def sablon() -> Response:
        kitap, cikti = Workbook(), io.BytesIO()
        kitap.active.append(list(SUTUNLAR))
        kitap.active.append(["POL-10001", "Kasko", "01.01.2026", "01.01.2027", 250000, "34 ABC 123"])
        kitap.save(cikti)
        return indir(cikti.getvalue(), "police-sablonu.xlsx")

    # --- Yönetim ---

    @app.route("/yonetim", methods=["GET", "POST"])
    @yonetici_ister
    def yonetim() -> Any:
        if request.method == "POST":
            if ad := request.form.get("kurum", "").strip():
                vt.ayar_yaz("kurum", ad)
            if "anahtar" in request.form:
                vt.ayar_yaz("claude_anahtari", request.form["anahtar"].strip())
            flash("Ayarlar kaydedildi.", "iyi")
            return redirect(url_for("yonetim"))
        kullanicilar = vt.db.execute("SELECT * FROM kullanici WHERE aktif = 1 ORDER BY ad").fetchall()
        return render_template("yonetim.html", anahtar=vt.ayar("claude_anahtari"), kullanicilar=kullanicilar,
                               ortamdan=bool(os.environ.get("ANTHROPIC_API_KEY")))

    @app.get("/yedek.db")
    @yonetici_ister
    def yedek() -> Response:
        with tempfile.TemporaryDirectory() as t:
            vt.yedek(Path(t) / "yedek.db")
            return indir((Path(t) / "yedek.db").read_bytes(), f"hasar-yedek-{date.today()}.db")

    @app.post("/api/soru")
    def api_soru() -> Any:
        soru = str((request.get_json(silent=True) or {}).get("soru", "")).strip()
        if not soru:
            return {"hata": "soru alanı zorunlu"}, 400
        if (c := sor(soru)) is None:
            return {"hata": "Koşul metni yüklenmemiş"}, 409
        return {"cevap": c.metin, "bulundu": c.bulundu,
                "kaynaklar": [{"belge": p.belge, "bolum": p.bolum} for p in c.kaynaklar]}

    return app, vt
