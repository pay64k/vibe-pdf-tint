# PDF CMYK Tint

A Windows desktop app for previewing a PDF and applying a CMYK color tint. Adjust
Cyan, Magenta, Yellow, Black, and Opacity with sliders, navigate the page
preview, and save a tinted copy. The suggested output name includes the selected
values, for example `document_C0_M25_Y0_K0_Opacity50pct.pdf`. The save
confirmation includes an **Open file** button.
Use the left and right arrow buttons beside a slider to decrease or increase
its value by one percentage point.

Choose a saved tint from the **Preset** dropdown to load it. Use **Save preset...**
to save the current slider values under a name; choosing an existing name asks
before replacing it. **Delete preset** removes the selected preset after
confirmation; at least one preset must remain. Presets are stored in
`%APPDATA%\PDF CMYK Tint\presets.json`. The initial preset is **Pokemon TCG tint 1**
with Cyan 19%, Magenta 29%, Yellow 53%, Black 13%, and Opacity 19%.
Use **Reset to preset defaults** to restore the selected preset's saved values,
or **Reset all values to zero** to clear every tint slider.
Drag and drop a single PDF anywhere in the app window to open it.

The preview initially fits the page in the window. Use the `+` and `−` buttons
to zoom, or hold Ctrl while scrolling the mouse wheel. Scroll normally to move
vertically, Shift-scroll to move horizontally, and drag the preview to pan.
**Reset view** returns the page to fit-to-window.

The tint is saved as a transparent vector overlay on the original pages, so
existing text, vectors, and embedded images are retained rather than flattened
or recompressed. Original image resolution is preserved. The on-screen preview
is scaled to fit the window and does not limit saved output quality.
By default, the current slider values are printed along the bottom of every
saved page, with at least 5 mm clearance from the edge. Uncheck **Print slider
values at page bottom** to omit them, or use `--no-slider-values` in
command-line mode.

## Run the app

### Packaged executable

Build the executable as described below, then launch:

```text
dist\PDF CMYK Tint\PDF CMYK Tint.exe
```

The distribution folder bundles Python and the app's dependencies; Python does
not need to be installed on the computer running it. Keep the folder contents
together when moving or distributing the app.

### Run from Python

Requires Windows, Python 3.15, and the dependencies in `requirements.txt`:

```powershell
py -3.15 -m pip install -r requirements.txt
py -3.15 tint.py
```

Running without arguments opens the desktop window.

With [just](https://just.systems/) installed, use `just run` to launch the app
or `just build` to install build dependencies and create the packaged app.

### Command-line use

```powershell
py -3.15 tint.py input.pdf output.pdf --c 0 --m 25 --y 0 --k 0 --opacity 0.5
```

CMYK values are percentages from `0` to `100`; opacity is from `0.0` to `1.0`.
Run `py -3.15 tint.py --help` to see all options.

## Build the packaged Windows app

Install Python 3.15 and make sure the Windows `py` launcher can find it. From
the project folder, run:

```text
build.bat
```

The script installs the packages listed in `build-requirements.txt` and creates
a windowed app folder at `dist\PDF CMYK Tint`. Run
`dist\PDF CMYK Tint\PDF CMYK Tint.exe` to launch it. To run the equivalent
commands manually:

```powershell
py -3.15 -m pip install -r build-requirements.txt
py -3.15 -m PyInstaller --clean --noconfirm --onedir --windowed --collect-all tkinterdnd2 --name "PDF CMYK Tint" tint.py
```

Build the executable on Windows for Windows; PyInstaller builds for the
platform on which it is run.

## Project files

- `tint.py` — desktop app and command-line entry point.
- `requirements.txt` — runtime dependencies.
- `build-requirements.txt` — runtime dependencies plus PyInstaller.
- `build.bat` — Windows executable build script.
