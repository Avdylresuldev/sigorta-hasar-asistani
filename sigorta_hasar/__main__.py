"""python -m sigorta_hasar --demo   örnek dosyalarla arayüzü açar: http://127.0.0.1:5002"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .depo import Depo, demo_yukle
from .ihbar import ClaudeOkuyucu, KuralOkuyucu
from .web import uygulama


def main() -> None:
    p = argparse.ArgumentParser(description="Sigorta hasar asistanı")
    p.add_argument("--demo", action="store_true", help="örnek dosyaları yükle, kayıt tutma")
    p.add_argument("--port", type=int, default=5002)
    a = p.parse_args()
    okuyucu = ClaudeOkuyucu() if os.environ.get("ANTHROPIC_API_KEY") else KuralOkuyucu()
    depo = Depo(":memory:" if a.demo else os.environ.get("HASAR_DB", "hasar.db"), okuyucu)
    if a.demo:
        demo_yukle(depo, Path("veri"))
    uygulama(depo).run(port=a.port)


if __name__ == "__main__":
    main()
