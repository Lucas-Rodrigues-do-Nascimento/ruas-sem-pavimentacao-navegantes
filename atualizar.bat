@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Atualizando o mapa de ruas sem pavimentacao...
python -m pip install -q --disable-pip-version-check openpyxl shapely networkx
python ferramentas\gerar.py %*
if errorlevel 1 (
  echo.
  echo Houve um erro. Veja a mensagem acima.
  pause
  exit /b 1
)
echo.
echo Pronto. Abrindo o mapa...
start "" "mapa\index.html"
pause
