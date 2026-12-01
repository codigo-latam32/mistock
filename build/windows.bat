@echo off
rem Genera MiStock portable para Windows (carpeta + ZIP + SHA-256).
setlocal
cd /d "%~dp0.."

set "PYTHON=.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

echo Usando %PYTHON%
if exist build\pyinstaller rmdir /s /q build\pyinstaller
if exist dist rmdir /s /q dist

"%PYTHON%" -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller mistock.spec
if errorlevel 1 exit /b 1

"%PYTHON%" build\package.py dist\MiStock
if errorlevel 1 exit /b 1

echo.
echo Listo. Revisa la carpeta dist.
dir dist
endlocal
