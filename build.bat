@echo off
REM Gera dist\MapaDeDados\ (modo pasta). O logo.png, se existir, vai embutido como reserva.
python -m pip install -r requirements.txt pyinstaller
set EXTRA=
if exist logo.png set EXTRA=--add-data "logo.png;."
python -m PyInstaller --onedir --windowed --clean --noconfirm --name MapaDeDados ^
  --hidden-import pymysql --hidden-import pymysql.cursors --hidden-import pyodbc ^
  --exclude-module numpy --exclude-module pandas --exclude-module matplotlib ^
  %EXTRA% mapa_dados_app.py
echo.
echo Executavel em dist\MapaDeDados\MapaDeDados.exe
