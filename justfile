set shell := ["cmd.exe", "/c"]

run:
    py -3.15 tint.py

build:
    py -3.15 -m pip install -r build-requirements.txt
    py -3.15 -m PyInstaller --clean --noconfirm --onefile --windowed --collect-all tkinterdnd2 --name "PDF CMYK Tint" tint.py
