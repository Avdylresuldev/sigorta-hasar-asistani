"""Programın bütünü: kurulum, ihbar bırakma, eksik tamamlama, karar."""

import io
from datetime import date
from email.message import EmailMessage

import pytest
from openpyxl import Workbook, load_workbook

from sigorta_hasar.arama import Arama, bol
from sigorta_hasar.depo import Depo
from sigorta_hasar.dosya_oku import DosyaHatasi, ihbar_oku, kosul_oku, police_oku
from sigorta_hasar.rehber import SORU, isaretli_metin, isler
from sigorta_hasar.web import uygulama

KOD, PAROLA = "deneme-kodu", "uzun-bir-parola"


@pytest.fixture
def kurulu(tmp_path):
    app, vt = uygulama(tmp_path, KOD)
    c = app.test_client()
    c.post("/kurulum", data={"kod": KOD, "kurum": "Örnek Sigorta", "ad": "Avdy", "parola": PAROLA, "parola2": PAROLA})
    return app, vt, c


@pytest.fixture
def demo(tmp_path):
    return uygulama(tmp_path, demo=True)[0].test_client()


def excel(*satirlar):
    k, c = Workbook(), io.BytesIO()
    for s in satirlar:
        k.active.append(s)
    k.save(c)
    return c.getvalue()


BASLIK = ["Poliçe no", "Ürün", "Başlangıç", "Bitiş", "Teminat (TL)", "Plaka"]


def police_yukle(c, *satirlar):
    return c.post("/policeler", data={"policeler": (io.BytesIO(excel(BASLIK, *satirlar)), "p.xlsx")},
                  follow_redirects=True).text


# --- Kurulum ve giriş ---

def test_kurulmadan_hicbir_sayfa_acilmaz(tmp_path):
    c = uygulama(tmp_path, KOD)[0].test_client()
    for yol in ("/", "/dosyalar.xlsx", "/policeler", "/yedek.db"):
        assert c.get(yol).headers["Location"] == "/kurulum"
    assert c.post("/api/soru", json={"soru": "x"}).status_code == 302
    assert "kodu yanlış" in c.post("/kurulum", data={"kod": "tahmin", "kurum": "x", "ad": "a", "parola": PAROLA,
                                                    "parola2": PAROLA}).text


def test_calisan_yonetime_giremez(kurulu):
    app, _, yonetici = kurulu
    yonetici.post("/yonetim/kullanici", data={"ad": "Deniz", "parola": PAROLA, "rol": "calisan"})
    c = app.test_client()
    c.post("/giris", data={"ad": "Deniz", "parola": PAROLA})
    assert c.get("/").status_code == 200
    assert c.get("/yonetim").status_code == c.post("/kosul/1/sil").status_code == 403


def test_baska_sitenin_formu_reddedilir(kurulu):
    assert kurulu[2].post("/yukle", headers={"Origin": "https://baska.example"}).status_code == 403


# --- Baştan sona ---

def test_ihbardan_karara(kurulu):
    c = kurulu[2]
    assert "Başlamadan önce" in c.get("/").text
    satir = ["HK/77-5", "Kasko", "01.01.2026", date(2027, 1, 1), 100000, "34 ABC 123"]
    assert "1 poliçe alındı" in police_yukle(c, satir)
    c.post("/policeler", data={"kosul": (io.BytesIO(("Madde 1 - Cam hasarı\nCam kırılması bir kez ücretsiz karşılanır. "
                                                    "Sonraki cam değişiminde 500 TL muafiyet vardır. " * 3).encode()),
                                         "kasko.txt")})
    sayfa = c.post("/yukle", data={"metin": "Camım kırıldı. Tarih 05.12.2026, poliçem HK/77-5, plaka 34 ABC 123."},
                   follow_redirects=True).text
    assert "Tahmini tutar yazılmamış" in sayfa and "Cam hasarı" in sayfa  # farklı biçimdeki poliçe no tanındı
    red = c.post("/dosya/1/karar", data={"yeni": "onaylandi", "gerekce": "Madde 1'e göre uygun."},
                 follow_redirects=True)
    assert "Eksikleri olan dosya onaylanamaz" in red.text
    sayfa = c.post("/dosya/1", data={"police_no": "HK/77-5", "olay_tarihi": "05.12.2026", "plaka": "34 ABC 123",
                                     "tutar": "4.500", "tur": "cam"}, follow_redirects=True).text
    assert "Karar verebilirsin" in sayfa and "Tutar: boş → 4500" in sayfa
    sayfa = c.post("/dosya/1/karar", data={"yeni": "onaylandi", "gerekce": "Madde 1'e göre uygun."},
                   follow_redirects=True).text
    assert "talebiniz onaylandı" in sayfa and "Avdy: Onaylandı" in sayfa
    assert "Bekleyen dosya yok" in c.get("/").text
    kapali = c.post("/dosya/1", data={"tutar": "9"}, follow_redirects=True).text
    assert "Kapanmış dosya değiştirilemez" in kapali


def test_demo_sayfalari(demo):
    for yol in ("/", "/dosyalar", "/dosya/1", "/sor", "/policeler", "/yonetim", "/hesabim"):
        assert demo.get(yol).status_code == 200, yol
    assert demo.get("/dosya/999").status_code == 404
    ana = demo.get("/").text
    assert "önce uzman bakmalı" in ana and "Poliçe numaranız" in ana and "Mesajı kopyala" in ana
    assert "100 kilometre" in demo.get("/sor?soru=Çekici kaç kilometreye kadar ücretsiz?").text
    assert "bulamadım" in demo.get("/sor?soru=Bugün dolar kaç lira?").text
    assert demo.post("/api/soru", json={}).status_code == 400
    assert demo.post("/api/soru", json={"soru": "Ret kararına nasıl itiraz ederim?"}).json["bulundu"] is True
    satirlar = list(load_workbook(io.BytesIO(demo.get("/dosyalar.xlsx").data)).active.values)
    assert len(satirlar) == 25


def test_metin_sayfada_kod_olarak_calismaz(demo):
    sayfa = demo.post("/yukle", data={"metin": "<script>alert(1)</script> kaza yaptım"}, follow_redirects=True).text
    assert "<script>alert" not in sayfa and "&lt;script&gt;" in sayfa


def test_her_eksigin_sorusu_var(demo):
    from sigorta_hasar.risk import Olay, Police, eksikler

    p = Police("P", "Kasko", date(2026, 1, 1), date(2026, 2, 1), 1, "A")
    hepsi = [*eksikler(Olay(None, None, date.today(), None, None), None),
             *eksikler(Olay("X", None, date.today(), None, None), None),
             *eksikler(Olay("P", date(2025, 1, 1), date.today(), None, "B"), p)]
    assert {e.kod for e in hepsi} == set(SORU)


def test_en_onemli_dosya_ustte(tmp_path):
    vt = uygulama(tmp_path, demo=True)[1]
    liste = isler(Depo(vt).listele(), "Biz", None)
    assert liste[0].oncelik == 1 and liste[0].dosya["puan"] == max(i.dosya["puan"] for i in liste)


def test_okunan_ve_gizli_yerler_isaretlenir():
    d = Depo()
    k = d.ihbar_al("Kaza. POL-12345, 05.12.2026, plaka 34 ABC 123, 4.500 TL. Tel 0532 000 00 00.", date(2026, 12, 6))
    parcalar = isaretli_metin(d.getir(k))
    assert "".join(m for m, _ in parcalar) == d.getir(k)["metin"]
    assert {t: m for m, t in parcalar if t} == {"police_no": "POL-12345", "olay_tarihi": "05.12.2026",
                                                "plaka": "34 ABC 123", "tutar": "4.500", "gizli": "0532 000 00 00"}


# --- Dosya biçimleri ---

@pytest.mark.parametrize("html", [False, True])
def test_eposta_okunur(html):
    e = EmailMessage()
    e["From"], e["Subject"] = "Deniz <deniz@example.com>", "Kaza bildirimi"
    e["Date"] = "Sat, 05 Dec 2026 10:00:00 +0300"
    if html:
        e.set_content("<style>p{}</style><p>Kaza yaptım &amp; tampon kırıldı</p>", subtype="html")
    else:
        e.set_content("Kaza yaptım & tampon kırıldı")
    g = ihbar_oku("a.eml", e.as_bytes())
    assert g.gonderen == "deniz@example.com" and g.tarih == date(2026, 12, 5)
    assert g.metin.startswith("Kaza bildirimi") and "Kaza yaptım & tampon" in g.metin and "p{}" not in g.metin


@pytest.mark.parametrize(("oku", "ad", "icerik"), [
    (ihbar_oku, "a.exe", b"x"), (ihbar_oku, "a.eml", b"Subject: bos\n\n"), (kosul_oku, "a.pdf", b"bozuk"),
    (kosul_oku, "a.txt", b"kisa"), (police_oku, "a.xlsx", b"bozuk"), (police_oku, "a.csv", b"a;b\n1;2\n"),
])
def test_yanlis_dosya_anlasilir_hata_verir(oku, ad, icerik):
    with pytest.raises(DosyaHatasi):
        oku(ad, icerik)


def test_police_listesinde_hatali_satir_digerlerini_engellemez():
    liste, hatalar = police_oku("p.csv", (";".join(BASLIK) + "\nA1;Kasko;01.01.2026;01.01.2027;250.000 TL;34 abc 1\n"
                                          "A2;Kasko;dün;01.01.2027;1;\nA3;Konut;01.01.2026;01.01.2025;1;\n").encode("cp1254"))
    assert [(p["no"], p["teminat"], p["plaka"]) for p in liste] == [("A1", 250000, "34 ABC 1")]
    assert ["Satır 3" in hatalar[0], "bitiş tarihi" in hatalar[1]] == [True, True]


@pytest.mark.parametrize("baslik", [
    "## Cam hasarı", "Madde 4 - Cam hasarı", "A.3. Cam hasarı", "5. Cam hasarı", "CAM HASARI"])
def test_kosul_basliklari_taninir(baslik):
    parcalar = bol(f"Genel açıklama burada.\n{baslik}\nCam kırılması karşılanır.\n1.500 TL üzeri ekspere gider.", "x")
    assert len(parcalar) == 2 and "Cam" in parcalar[1].bolum.title()
    assert Arama(parcalar).ara("cam kırıldı")[0].parca is parcalar[1]


def test_uzun_bolum_bolunur():
    assert len(bol("## Uzun\n" + "Bu bir cümledir ve on kelime kadar sürer, evet. " * 60, "x")) > 2
