"""SQLite bağlantısı. Web sunucusu birden çok iş parçacığı kullandığı için her birine ayrı bağlantı açılır."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

ORTAK_SEMA = """
CREATE TABLE IF NOT EXISTS kullanici (
  id INTEGER PRIMARY KEY, ad TEXT UNIQUE COLLATE NOCASE, parola TEXT, rol TEXT DEFAULT 'calisan',
  birim TEXT DEFAULT '', aktif INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS ayar (anahtar TEXT PRIMARY KEY, deger TEXT);
"""


class KayitYok(KeyError):
    pass


class Vt:
    def __init__(self, yol: str | Path, sema: str):
        self.yol, self._yerel = str(yol), threading.local()
        self.db.executescript(ORTAK_SEMA + sema)

    @property
    def db(self) -> sqlite3.Connection:
        if not hasattr(self._yerel, "db"):
            db = sqlite3.connect(self.yol, timeout=10)
            db.row_factory = sqlite3.Row
            db.executescript("PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;")
            self._yerel.db = db
        return self._yerel.db

    def ayar(self, anahtar: str, varsayilan: str = "") -> str:
        r = self.db.execute("SELECT deger FROM ayar WHERE anahtar = ?", (anahtar,)).fetchone()
        return r["deger"] if r else varsayilan

    def ayar_yaz(self, anahtar: str, deger: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO ayar VALUES (?, ?)", (anahtar, deger))

    def yedek(self, hedef: Path) -> None:
        """Çalışan veritabanının tutarlı kopyasını yazar. API anahtarı yedeğe girmez."""
        with sqlite3.connect(hedef) as kopya:
            self.db.backup(kopya)
            kopya.execute("DELETE FROM ayar WHERE anahtar LIKE '%anahtar%'")
        kopya.execute("VACUUM")  # SQLite silinen satırı dosyada bırakır, VACUUM onu da temizler
        kopya.close()
