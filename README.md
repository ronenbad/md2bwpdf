# md2bwpdf

Convert Markdown (`.md` / `.markdown`) files to pure black-and-white, print-ready PDFs via headless Microsoft Edge.

![Sample B&W PDF output](docs/preview-report.png)

## Features

- Pure black-and-white output (no gray fills or framed inline code).
- Clean multi-page tables (repeating headers, no split rows, safe wrapping).
- Proportional font scaling (`--font-size`, default `100%`).
- Portrait or landscape A4 pages.
- Page numbers (`Page X of Y`) printed automatically only when pages > 1.
- Standalone Windows `.exe` with a File Explorer **Open with** dialog (no Python or admin required).

## Windows Install & Uninstall

### From Release ZIP (recommended)

1. Download **`md2bwpdf-windows-x64.zip`** from the [Releases](https://github.com/ronenbad/md2bwpdf/releases) page and extract it.
2. Double-click **`install.cmd`** (or run from PowerShell):

```powershell
# Install to %LOCALAPPDATA%\Programs\md2bwpdf\ and register "Open with"
.\install.cmd

# Remove "Open with" registration and delete the installed folder
.\uninstall.cmd
```

*(If running `.\install.ps1` directly on a downloaded ZIP, run `Unblock-File .\install.ps1, .\uninstall.ps1, .\md2bwpdf.exe` first.)*

This does **not** change your default `.md` app.

> **Note:** Because the executable is unsigned, Windows SmartScreen may show a warning on first run (*More info → Run anyway*). Release binaries are built directly from this repository's source by GitHub Actions.

### From Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\install_from_source.ps1
```

## Usage

From File Explorer: right-click any `.md` / `.markdown` file → **Open with** → **MD to B&W PDF**.

From a terminal:

```text
md2bwpdf.exe <input.md> [options]
python md2bwpdf.py <input.md> [options]
```

Options:

```text
-o, --output <path>                  Output PDF path (default: <input>.pdf)
--font-size <percent>                Font scale in % (default: 100%, e.g. 85 or 120%)
--landscape                          Use A4 landscape orientation
--page-numbers / --no-page-numbers   Force footer page numbers on/off (default: auto when pages > 1)
--open                               Open the PDF in the default viewer when done
--print                              Send the PDF to the default printer
--gui                                Show the options dialog before converting
--version                            Show version and exit
```

---

## Technical Notes

- **Pipeline:** Normalizes list spacing/indentation → converts Markdown via Python-Markdown (`extra`, `codehilite`, `tables`, `toc`, `sane_lists`) → detects direction and injects BiDi attributes → applies `@page` + `@layer bw-base` + `print_style.css` → renders with headless `msedge.exe`.
- **Edge isolation:** Runs Edge with a temporary `--user-data-dir` and `CREATE_NO_WINDOW` to prevent lock contention with an already-open Edge browser. Set `MSEDGE_PATH` if Edge is in a custom location.
- **Page-number detection:** Auto mode renders with `Page X of Y` first, counts pages (`/Type /Page`), and re-renders without the footer only for 1-page PDFs. The `--gui` dialog runs this check on a background thread to pre-set the checkbox.
- **RTL / BiDi:**
  - Auto-detects overall document direction (`dir="ltr"` / `"rtl"`), ignoring leading `<pre>` code blocks.
  - Sets explicit `dir="rtl"` or `dir="ltr"` on `<ul>`, `<ol>`, and `<table>` using the first strongly directional character (avoids Chromium's `dir="auto"` list-marker clipping bug).
  - Sets `dir="auto"` on `p`, `h1`–`h6`, `li`, `blockquote`, `td`, `th`, and forces `dir="ltr"` + `unicode-bidi: isolate` on inline `code` and `<pre>`.
  - Preserves Markdown column alignments without `!important`.
- **Styling overrides:** Baseline CSS is wrapped in `@layer bw-base` (no `!important`). Place a `print_style.css` next to `md2bwpdf.exe` to customize styles without rebuilding. Utility classes: `.page-break`, `.landscape`, `img.bw-threshold`, `table.compact-table`, `.col-nowrap`.
- **Fonts & scaling:** Default `100%` maps to `10.5pt`; tables, cell padding, and code scale in `em` units. Images use `grayscale(100%) contrast(1.2)`.
- **Requirements:** Windows 10/11 with Microsoft Edge. Running/building from source requires Python 3.10+ and [requirements.txt](requirements.txt).

## License

[MIT](LICENSE)
