"""Dosyanın durumunu yapılacak işe çevirir: ne eksik, neden önemli, şimdi ne yapmalı, sigortalıya ne yazmalı.

Buradaki metinler sabittir, model yazmaz.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .arama import Arama, Eslesme
from .ihbar import TUR_ADI
from .maskeleme import bul
from .risk import ESIK, Isaret

# Sigortalıya sorulacak soru, eksik bilginin koduna göre
SORU = {"police": "Poliçe numaranız", "police_yok": "Poliçe numaranız ({deger} numarasıyla kayıt bulamadık)",
        "tarih": "Olayın tarihi", "tutar": "Biliyorsanız tahmini hasar tutarı ya da servisin verdiği fiyat",
        "sure": "Olayın tarihi (yazdığınız tarih poliçe süresinin dışında görünüyor)",
        "plaka": "Aracın plakası (yazdığınız plaka poliçedekinden farklı)"}
ARANAN = {"cam": "cam kırılması cam değişimi", "kaza": "kaza ihbar süresi", "calinma": "aracın çalınması",
          "dogal_afet": "sel dolu fırtına", "su": "su hasarı tesisat boru", "hirsizlik": "hırsızlık",
          "elektronik": "elektronik cihaz voltaj", "belirsiz": "gerekli belgeler"}


@dataclass(frozen=True)
class Mesaj:
    kime: str
    konu: str
    metin: str

    @property
    def mailto(self) -> str:
        adres = quote(self.kime) if "@" in self.kime else ""
        return f"mailto:{adres}?subject={quote(self.konu)}&body={quote(self.metin)}"


@dataclass(frozen=True)
class Is:
    oncelik: int
    dosya: dict[str, Any]
    baslik: str
    yap: str
    neden: str
    adimlar: list[str]
    mesaj: Mesaj | None = None
    isaretler: list[Isaret] = field(default_factory=list)


def madde(d: dict[str, Any], arama: Arama | None) -> Eslesme | None:
    """Bu tür hasarla ilgili koşul maddesi. Zayıf eşleşme gösterilmez."""
    bulunan = arama.ara(ARANAN[d["tur"]], 1) if arama else []
    return bulunan[0] if bulunan and bulunan[0].kapsama >= 0.3 else None


def _kime(d: dict[str, Any]) -> str:
    telefon = next((b.deger for b in bul(d["metin"]) if b.tur == "TELEFON"), "")
    return d["gonderen"] or telefon or "Sigortalı"


def _mesaj(d: dict[str, Any], konu: str, govde: str, kurum: str) -> Mesaj:
    return Mesaj(_kime(d), konu, f"Merhaba,\n\n{govde}\n\n{kurum}")


def eksik_isi(d: dict[str, Any], kurum: str) -> Is:
    sorular = "\n".join(f"- {SORU[e.kod].format(deger=d['police_no'])}" for e in d["eksikler"])
    ilk = d["eksikler"][0].mesaj
    kalan = len(d["eksikler"]) - 1
    return Is(2, d, ilk if not kalan else f"{ilk}, {kalan} eksik daha var", "Sigortalıdan iste",
              "Eksikler tamamlanmadan dosya onaylanamaz.",
              ["Önce metne bak. Bilgi yazıyorsa sağdaki kutuya kendin gir.",
               "Yazmıyorsa sigortalıya sor. Mesaj hazır.", "Cevap gelince bilgiyi kutuya yazıp kaydet."],
              _mesaj(d, f"Hasar dosyanız, no {d['id']}", (
                  f"Hasar bildiriminizi aldık, geçmiş olsun. Dosyanızı {d['id']} numarasıyla açtık.\n\n"
                  f"İncelemeye başlayabilmemiz için şunlar eksik:\n{sorular}\n\n"
                  "Bu mesajı yanıtlamanız yeterli, dosyanız hemen incelemeye alınacak."), kurum))


def oncelik_isi(d: dict[str, Any]) -> Is:
    if d["durum"] == "yeni":
        return Is(1, d, "Bu dosyaya önce uzman bakmalı", "İncelemeye al",
                  "Bu işaretler suçlama değildir, yalnızca dikkatli bakılacak yerleri gösterir.",
                  ["Soldaki işaretleri sırayla kontrol et.", "“İncelemeye al” seçip nedenini yaz."],
                  isaretler=d["isaretler"])
    return Is(3, d, "İnceleme sürüyor", "İşaretleri kontrol edip karar ver",
              "Her işaret kontrol edilince karar verilebilir.",
              ["Soldaki işaretleri sırayla kontrol et.", "Gerekçeni yazıp onayla ya da reddet."],
              isaretler=d["isaretler"])


def karar_isi(d: dict[str, Any], m: Eslesme | None) -> Is:
    neden = f"Bilgiler tam. İlgili madde: {m.parca.belge}, {m.parca.bolum}." if m else (
        "Bilgiler tam, ama bu hasarla ilgili madde bulunamadı. Koşullara kendin bak.")
    return Is(4, d, "Karar verebilirsin", f"“{m.parca.bolum}” maddesini oku" if m else "Koşullara kendin bak", neden,
              ["Maddeyi oku, hasar karşılanıyor mu bak.", "Kararını ve gerekçeni yaz."])


def isler(dosyalar: list[dict[str, Any]], kurum: str, arama: Arama | None) -> list[Is]:
    sonuc = []
    for d in dosyalar:
        if d["durum"] in ("onaylandi", "reddedildi"):
            continue
        if d["puan"] >= ESIK or d["durum"] == "incelemede":
            sonuc.append(oncelik_isi(d))
        elif d["eksikler"]:
            sonuc.append(eksik_isi(d, kurum))
        else:
            sonuc.append(karar_isi(d, madde(d, arama)))
    return sorted(sonuc, key=lambda i: (i.oncelik, -i.dosya["puan"], i.dosya["id"]))


def karar_mesaji(d: dict[str, Any], gerekce: str, kurum: str) -> Mesaj | None:
    """Kapanan dosyayı sigortalıya bildiren mektup. Gönderen yine insandır."""
    tur = TUR_ADI[d["tur"]].lower()
    if d["durum"] == "onaylandi":
        return _mesaj(d, f"Hasar dosyanız onaylandı, no {d['id']}", (
            f"{d['id']} numaralı {tur} dosyanızın incelemesi bitti ve talebiniz onaylandı.\n\nGerekçe: {gerekce}\n\n"
            "Ödemenin yatacağı hesabı doğrulamak için sizi arayacağız. Tekrar geçmiş olsun."), kurum)
    if d["durum"] == "reddedildi":
        return _mesaj(d, f"Hasar dosyanızın sonucu, no {d['id']}", (
            f"{d['id']} numaralı {tur} dosyanızı inceledik. Ne yazık ki talebiniz poliçe kapsamında "
            f"karşılanamıyor.\n\nGerekçe: {gerekce}\n\n"
            "Karara katılmıyorsanız bu mesajı yanıtlayarak itiraz edebilirsiniz. İtirazınızı başka bir uzman inceler."),
            kurum)
    return None


def isaretli_metin(d: dict[str, Any]) -> list[tuple[str, str]]:
    """Metni (parça, tür) listesine böler. Türler: okunan alan adı, `gizli` (Claude'a gitmeyen veri) ya da boş."""
    metin, ham, araliklar = d["metin"], d["ham"], []
    for alan in ("police_no", "olay_tarihi", "plaka", "tutar"):
        deger = d["police_no"] if alan == "police_no" else ham.get(alan)
        if deger and (yer := metin.find(str(deger))) >= 0:
            araliklar.append((yer, yer + len(str(deger)), alan))
    for b in bul(metin):
        if not any(b.baslangic < s and i < b.bitis for i, s, _ in araliklar):
            araliklar.append((b.baslangic, b.bitis, "gizli"))
    parcalar, son = [], 0
    for i, s, tur in sorted(araliklar):
        parcalar += [(metin[son:i], ""), (metin[i:s], tur)]
        son = s
    return [p for p in [*parcalar, (metin[son:], "")] if p[0]]
