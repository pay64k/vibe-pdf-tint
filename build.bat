@echo off
setlocal
cd /d "%~dp0"

py -3.15 -m pip install -r build-requirements.txt
if errorlevel 1 (
    echo Failed to install build requirements.
    pause
    exit /b 1
)

py -3.15 -m PyInstaller --clean --noconfirm --onedir --windowed --collect-all tkinterdnd2 --name "PDF CMYK Tint" tint.py
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Packaged application created: dist\PDF CMYK Tint\PDF CMYK Tint.exe
pause
