"""Poliçe sorularına kaynaklı cevap verir ya da bilmediğini söyler."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from .arama import Arama, Parca, kelimeler
from .maskeleme import Maskeleyici

VARSAYILAN_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
BULUNAMADI = "Bu sorunun cevabını poliçe koşullarında bulamadım. Bir hasar uzmanına yönlendirin."


class ModelCevabi(BaseModel):
    yeterli: bool
    metin: str
    kaynaklar: list[int]


@dataclass(frozen=True)
class Cevap:
    metin: str
    kaynaklar: list[Parca]

    @property
    def bulundu(self) -> bool:
        return bool(self.kaynaklar)


class Yazar(Protocol):
    def yaz(self, soru: str, parcalar: list[Parca]) -> ModelCevabi: ...


class AlintiYazari:
    """Modelsiz çalışır: en ilgili bölümden soruyla en çok örtüşen iki cümleyi aynen verir."""

    def yaz(self, soru: str, parcalar: list[Parca]) -> ModelCevabi:
        aranan = set(kelimeler(soru))
        cumleler = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ])", parcalar[0].metin)
        sirali = sorted(range(len(cumleler)), key=lambda i: (-len(aranan & set(kelimeler(cumleler[i]))), i))
        return ModelCevabi(yeterli=True, metin=" ".join(cumleler[i] for i in sorted(sirali[:2])), kaynaklar=[1])


class ClaudeYazari:
    SISTEM = """Sigorta hasar uzmanına yardım ediyorsun. Yalnızca verilen kaynaklardaki bilgiyle, en fazla üç
cümleyle cevap ver. Kullandığın kaynak numaralarını kaynaklar alanına yaz. Kaynaklar soruyu cevaplamıyorsa
yeterli=false döndür; genel bilgini kullanma. Ödeme sözü verme."""

    def __init__(self, istemci: Any = None, model: str = VARSAYILAN_MODEL, anahtar: str = ""):
        if istemci is None:
            import anthropic  # yalnızca gerçek model kullanılacaksa gerekir

            istemci = anthropic.Anthropic(api_key=anahtar or None)
            self.api_hatasi: tuple[type[Exception], ...] = (anthropic.APIError,)
        else:
            self.api_hatasi = ()
        self.istemci, self.model = istemci, model

    def yaz(self, soru: str, parcalar: list[Parca]) -> ModelCevabi:
        kaynak = "\n\n".join(f"[{i}] {p.belge}, {p.bolum}\n{p.metin}" for i, p in enumerate(parcalar, 1))
        try:
            yanit = self.istemci.messages.parse(
                model=self.model, max_tokens=1024, system=self.SISTEM, output_format=ModelCevabi,
                messages=[{"role": "user", "content": f"<kaynaklar>\n{kaynak}\n</kaynaklar>\n\nSoru: {soru}"}],
            )
        except self.api_hatasi:
            return ModelCevabi(yeterli=False, metin="", kaynaklar=[])  # cevap yerine "uzmana sor" çıkar
        if yanit.stop_reason != "end_turn" or yanit.parsed_output is None:
            return ModelCevabi(yeterli=False, metin="", kaynaklar=[])
        return yanit.parsed_output


class Asistan:
    def __init__(self, arama: Arama, yazar: Yazar | None = None, esik: float = 0.3):
        self.arama, self.esik = arama, esik
        self.yazar = yazar or AlintiYazari()

    def sor(self, soru: str) -> Cevap:
        maske = Maskeleyici()
        guvenli = maske.maskele(soru)
        bulunan = self.arama.ara(guvenli)
        # Zayıf eşleşmede modele hiç sorulmaz: hem uydurma riski hem ücret azalır.
        if not bulunan or bulunan[0].kapsama < self.esik:
            return Cevap(BULUNAMADI, [])
        parcalar = [e.parca for e in bulunan]
        c = self.yazar.yaz(guvenli, parcalar)
        gecerli = [n for n in dict.fromkeys(c.kaynaklar) if 1 <= n <= len(parcalar)]
        # Kaynak göstermeyen ya da olmayan kaynağı gösteren cevap kullanıcıya ulaşmaz.
        if not c.yeterli or not gecerli or len(gecerli) != len(set(c.kaynaklar)):
            return Cevap(BULUNAMADI, [])
        return Cevap(maske.geri_ac(c.metin), [parcalar[n - 1] for n in gecerli])
