@echo off
rem Cift tikla: gerekenleri kurar, programi acar.
chcp 65002 >nul
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY goto python_yok
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" || goto python_yok
if not exist .venv\Scripts\python.exe (
  echo Ilk kurulum, birkac dakika surebilir...
  %PY% -m venv .venv || goto hata
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto hata
.venv\Scripts\python -m sigorta_hasar --ac %*
goto son

:python_yok
echo Python 3.11 ya da daha yenisi gerekli: https://www.python.org/downloads/
echo Kurarken "Add python.exe to PATH" kutusunu isaretle, sonra bu dosyaya yeniden cift tikla.
goto son

:hata
echo Kurulum tamamlanamadi. Internet baglantisini kontrol edip yeniden dene.

:son
pause
