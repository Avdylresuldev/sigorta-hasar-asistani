#!/bin/sh
# Mac ve Linux: gerekenleri kurar, programı açar.
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3) || { echo "Python 3.11 ya da daha yenisi gerekli: https://www.python.org/downloads/"; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 ya da daha yenisi gerekli."; exit 1; }
[ -x .venv/bin/python ] || { echo "İlk kurulum, birkaç dakika sürebilir…"; "$PY" -m venv .venv || exit 1; }
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt || exit 1
exec .venv/bin/python -m sigorta_hasar --ac "$@"
