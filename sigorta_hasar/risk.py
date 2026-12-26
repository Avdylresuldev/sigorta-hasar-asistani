"""Dosyaları inceleme önceliğine göre sıralar.

Puan bir suçlama ya da ret nedeni değildir; hangi dosyaya önce uzman bakmalı
sorusuna cevap verir. Her puanın yanında nedeni yazar. Kurallar bilerek basit
tutuldu: gerçek etiketli veri olmadan eğitilen bir model burada savunulamazdı.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

ESIK = 40


@dataclass(frozen=True)
class Police:
    no: str
    urun: str
    baslangic: date
    bitis: date
    teminat: int
    plaka: str | None


@dataclass(frozen=True)
class Olay:
    police_no: str | None
    olay_tarihi: date | None
    ihbar_tarihi: date
    tutar: int | None
    plaka: str | None


@dataclass(frozen=True)
class Eksik:
    kod: str
    mesaj: str

    def __str__(self) -> str:
        return self.mesaj


@dataclass(frozen=True)
class Isaret:
    puan: int
    neden: str
    yap: str  # uzmanın bu işaret için bakacağı şey


def eksikler(o: Olay, p: Police | None) -> list[Eksik]:
    """Dosya ilerlemeden önce tamamlanması gerekenler."""
    s = []
    if o.police_no is None:
        s.append(Eksik("police", "Poliçe numarası yazılmamış"))
    elif p is None:
        s.append(Eksik("police_yok", f"{o.police_no} numaralı poliçe bulunamadı"))
    if o.olay_tarihi is None:
        s.append(Eksik("tarih", "Olay tarihi yazılmamış"))
    if o.tutar is None:
        s.append(Eksik("tutar", "Tahmini tutar yazılmamış"))
    if p and o.olay_tarihi and not p.baslangic <= o.olay_tarihi <= p.bitis:
        s.append(Eksik("sure", "Olay tarihi poliçe süresinin dışında"))
    if p and p.plaka and o.plaka and p.plaka != o.plaka:
        s.append(Eksik("plaka", f"Plaka poliçedekiyle uyuşmuyor ({p.plaka})"))
    return s


def isaretler(o: Olay, p: Police | None, onceki: list[Olay]) -> list[Isaret]:
    s = []
    if p and o.olay_tarihi and 0 <= (o.olay_tarihi - p.baslangic).days <= 15:
        s.append(Isaret(25, f"Olay, poliçe başladıktan {(o.olay_tarihi - p.baslangic).days} gün sonra",
                        "Hasarın poliçeden önce olmadığını tutanak ve fotoğraf tarihinden doğrula"))
    if o.olay_tarihi and (gecikme := (o.ihbar_tarihi - o.olay_tarihi).days) > 10:
        s.append(Isaret(15, f"Olaydan {gecikme} gün sonra bildirildi", "Neden geç bildirildiğini sigortalıya sor"))
    if p and o.tutar and o.tutar > 0.8 * p.teminat:
        s.append(Isaret(20, f"Tutar teminatın %{100 * o.tutar // p.teminat} kadarı",
                        "Eksper ata, tutarı onarım teklifiyle karşılaştır"))
    ayni_police = [x for x in onceki if x.police_no and x.police_no == o.police_no
                   and 0 <= (o.ihbar_tarihi - x.ihbar_tarihi).days <= 365]
    if len(ayni_police) >= 2:
        s.append(Isaret(20, f"Son bir yılda aynı poliçeden {len(ayni_police)} dosya daha var",
                        "Önceki dosyaların fotoğraflarıyla karşılaştır, aynı hasar mı"))
    if o.plaka and any(x.plaka == o.plaka and x.police_no != o.police_no for x in onceki):
        s.append(Isaret(25, "Aynı plaka başka bir poliçenin dosyasında geçiyor",
                        "İki dosyayı yan yana aç, aynı olay iki kez bildirilmiş mi"))
    return s
