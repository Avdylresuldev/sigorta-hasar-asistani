"""python -m sigorta_hasar          kendi verinle kur ve çalıştır
python -m sigorta_hasar --demo   girişsiz, örnek dosyalarla dene
"""

from sigorta_hasar.calistir import baslat
from sigorta_hasar.web import uygulama

if __name__ == "__main__":
    baslat("Hasar Asistanı", 5002, uygulama)
