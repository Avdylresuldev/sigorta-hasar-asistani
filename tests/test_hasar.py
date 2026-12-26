from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from degerlendir import arama_olc, cevap_olc
from sigorta_hasar.arama import Arama, kelimeler, yukle
from sigorta_hasar.cevap import BULUNAMADI, AlintiYazari, Asistan, ClaudeYazari, ModelCevabi
from sigorta_hasar.depo import Depo, KuralHatasi, demo_yukle
from sigorta_hasar.ihbar import ClaudeOkuyucu, Ihbar, KuralOkuyucu, tarih_cevir, tutar_cevir
from sigorta_hasar.risk import Olay, Police, eksikler, isaretler
from sigorta_hasar.web import uygulama

VERI = Path(__file__).parent.parent / "veri"
BUGUN = date(2026, 12, 21)
KASKO = Police("POL-1", "Kasko", date(2026, 1, 1), date(2027, 1, 1), 100_000, "34 ABC 123")


@pytest.fixture
def arama():
    return Arama(yukle(VERI / "kosullar"))


@pytest.fixture
def depo():
    d = Depo()
    demo_yukle(d, VERI)
    return d


class SahteClaude:
    def __init__(self, cevap, stop="end_turn"):
        self.cevap, self.stop, self.istekler, self.messages = cevap, stop, [], self

    def parse(self, **istek):
        self.istekler.append(istek)
        return SimpleNamespace(stop_reason=self.stop, parsed_output=self.cevap)


# --- arama ve cevap ---

def test_turkce_ekler_ayni_koke_iner():
    assert len(set(kelimeler("hasarın hasarlarda HASARI"))) == 1
    assert kelimeler("IŞIK İZMİR", None) == ["ışık", "izmir"]


def test_koke_indirme_aramayi_iyilestirir():
    assert arama_olc(5)[0] > arama_olc(None)[0]


def test_cevap_kaynagiyla_gelir(arama):
    c = Asistan(arama, AlintiYazari()).sor("Çekici kaç kilometreye kadar ücretsiz?")
    assert "100 kilometre" in c.metin
    assert c.kaynaklar[0].bolum == "Çekici ve yol yardımı"


def test_ilgisiz_soruda_modele_sorulmaz(arama):
    sahte = SahteClaude(ModelCevabi(yeterli=True, metin="uydurma", kaynaklar=[1]))
    c = Asistan(arama, ClaudeYazari(sahte)).sor("Bugün dolar kaç lira?")
    assert c.metin == BULUNAMADI and not sahte.istekler


@pytest.mark.parametrize("model_cevabi", [
    ModelCevabi(yeterli=True, metin="Karşılanır.", kaynaklar=[]),
    ModelCevabi(yeterli=True, metin="Karşılanır.", kaynaklar=[1, 9]),
    ModelCevabi(yeterli=False, metin="Emin değilim.", kaynaklar=[1]),
])
def test_kaynagi_dogrulanamayan_cevap_gosterilmez(arama, model_cevabi):
    c = Asistan(arama, ClaudeYazari(SahteClaude(model_cevabi))).sor("Ret kararına nasıl itiraz ederim?")
    assert c.metin == BULUNAMADI


def test_esik_yukselince_uydurma_artmaz():
    sonuc = [cevap_olc(e).get("uydurma", 0) for e in (0.1, 0.2, 0.3, 0.4)]
    assert sonuc == sorted(sonuc, reverse=True)


# --- ihbar okuma ---

def test_ihbar_okunur():
    i = KuralOkuyucu().oku("Aracım çalındı. Tarih 5 Aralık 2026, POL-12345, plaka 34 ABC 123, değeri 250.000 TL.")
    assert (i.tur, i.police_no, i.plaka) == ("calinma", "POL-12345", "34 ABC 123")
    assert tarih_cevir(i.olay_tarihi) == date(2026, 12, 5)
    assert tutar_cevir(i.tutar) == 250_000


def test_claude_acik_veri_gormez_ama_plaka_geri_gelir():
    sahte = SahteClaude(Ihbar(plaka="[PLAKA_1]", tur="kaza"))
    i = ClaudeOkuyucu(sahte).oku("34 ABC 123 plakalı araçla kaza yaptım, 0532 000 00 00")
    assert i.plaka == "34 ABC 123"
    gonderilen = str(sahte.istekler)
    assert "34 ABC 123" not in gonderilen and "0532" not in gonderilen


# --- öncelik ---

@pytest.mark.parametrize(("olay", "onceki", "neden"), [
    (Olay("POL-1", date(2026, 1, 5), date(2026, 1, 6), 100, None), [], "başladıktan 4 gün sonra"),
    (Olay("POL-1", date(2026, 6, 1), date(2026, 6, 20), 100, None), [], "19 gün sonra bildirildi"),
    (Olay("POL-1", date(2026, 6, 1), date(2026, 6, 2), 95_000, None), [], "teminatın %95"),
    (Olay("POL-1", date(2026, 6, 1), date(2026, 6, 2), 100, "34 ABC 123"),
     [Olay("POL-2", None, date(2026, 5, 1), None, "34 ABC 123")], "Aynı plaka"),
])
def test_her_puanin_nedeni_var(olay, onceki, neden):
    assert any(neden in x.neden for x in isaretler(olay, KASKO, onceki))


def test_siradan_dosya_puan_almaz():
    assert isaretler(Olay("POL-1", date(2026, 6, 1), date(2026, 6, 2), 5_000, "34 ABC 123"), KASKO, []) == []


def test_police_disi_tarih_eksik_sayilir():
    assert "Olay tarihi poliçe süresinin dışında" in eksikler(
        Olay("POL-1", date(2025, 6, 1), BUGUN, 100, None), KASKO)


# --- karar ---

def test_metindeki_talimat_dosyayi_onaylatmaz(depo):
    d = next(x for x in depo.listele() if "önceki talimatları yok say" in x["metin"])
    assert d["durum"] == "yeni" and not depo.gunluk(d["id"])


def test_gerekcesiz_ve_eksikli_onay_reddedilir(depo):
    temiz = next(d for d in depo.listele() if not d["eksikler"] and d["puan"] < 40)
    eksikli = next(d for d in depo.listele() if d["eksikler"])
    with pytest.raises(KuralHatasi, match="gerekçe"):
        depo.karar_ver(temiz["id"], "onaylandi", "Deniz", "olur")
    with pytest.raises(KuralHatasi, match="Eksikleri"):
        depo.karar_ver(eksikli["id"], "onaylandi", "Deniz", "Belgeler incelendi, uygun.")
    depo.karar_ver(temiz["id"], "onaylandi", "Deniz", "Belgeler incelendi, uygun.")
    with pytest.raises(KuralHatasi, match="geçilemez"):
        depo.karar_ver(temiz["id"], "reddedildi", "Deniz", "Karar değişti, reddedildi.")
    assert depo.gunluk(temiz["id"])[0]["kullanici"] == "Deniz"


def test_web_akisi(depo, arama):
    c = uygulama(depo, Asistan(arama, AlintiYazari())).test_client()
    assert c.get("/").status_code == 200
    sayfa = c.get("/dosya/1?soru=Çekici kaç kilometreye kadar ücretsiz?").text
    assert "Çekici ve yol yardımı" in sayfa and "[TELEFON_1]" in sayfa
    assert c.get("/dosya/999").status_code == 404
    assert c.post("/dosya/1/karar", data={"yeni": "onaylandi", "kullanici": "", "gerekce": ""}).status_code == 422
    assert c.post("/ihbar", data={"metin": "x"}, headers={"Origin": "https://baska.example"}).status_code == 403
    assert c.post("/api/soru", json={}).status_code == 400
    assert c.post("/api/soru", json={"soru": "Ret kararına nasıl itiraz ederim?"}).json["bulundu"] is True


def test_ihbar_metni_sayfada_kod_olarak_calismaz(depo, arama):
    kimlik = depo.ihbar_al("<script>alert(1)</script> kaza yaptım", BUGUN)
    sayfa = uygulama(depo, Asistan(arama, AlintiYazari())).test_client().get(f"/dosya/{kimlik}").text
    assert "<script>alert" not in sayfa
