import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
import markdown

if sys.platform == "win32":
    import winreg
else:
    winreg = None

__version__ = "1.0.3"
_EDGE_LOCK = threading.Lock()


STRICT_BW_BIDI_CSS = """
@layer bw-base {
    /* Enforce monochrome output without breaking print_style.css overrides */
    * {
        box-shadow: none;
        text-shadow: none;
    }

    html, body {
        color: #000000;
        background-color: #ffffff;
    }

    body *:not(svg):not(svg *) {
        color: #000000;
        background-color: transparent;
        border-color: #000000;
    }

    body {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
        font-size: var(--base-font-size, 10.5pt);
        line-height: 1.5;
        margin: 0;
    }

    /* Logical alignment following each element's resolved BiDi direction */
    p, h1, h2, h3, h4, h5, h6, li {
        text-align: start;
    }

    h1, h2, h3, h4, h5, h6 {
        break-after: avoid;
        page-break-after: avoid;
    }

    /* Blockquotes: logical start border adapts automatically for RTL/LTR */
    blockquote {
        border: none;
        border-inline-start: 3px solid #000000;
        margin: 1em 0;
        padding-inline-start: 1em;
        padding-inline-end: 0;
    }

    /* Lists: logical start padding matches list's own dir="auto" */
    ul, ol {
        padding-inline-start: 2em;
        padding-inline-end: 0;
        margin: 0.6em 0;
    }

    li > p {
        margin: 0.25em 0;
    }

    /* Tables: auto column sizing with safe wrapping prevents truncation and wasted space */
    table {
        border-collapse: collapse;
        width: 100%;
        max-width: 100%;
        table-layout: auto;
        margin: 1em 0;
        font-size: 0.905em;
        line-height: 1.4;
    }

    thead {
        display: table-header-group;
    }

    tfoot {
        display: table-footer-group;
    }

    tr {
        break-inside: avoid;
        page-break-inside: avoid;
    }

    th, td {
        border: 1px solid #000000;
        padding: 0.42em 0.65em;
        text-align: start;
        vertical-align: top;
        overflow-wrap: anywhere;
        word-break: normal;
    }

    th {
        font-weight: 700;
        border-bottom-width: 2px;
        overflow-wrap: normal;
    }

    /* Legacy HTML align attributes (Python-Markdown 3+ emits inline style="text-align: ...") */
    th[align="left"], td[align="left"] { text-align: left; }
    th[align="center"], td[align="center"] { text-align: center; }
    th[align="right"], td[align="right"] { text-align: right; }

    /* Code blocks: always isolated LTR */
    pre {
        direction: ltr;
        text-align: left;
        unicode-bidi: isolate;
        font-family: Consolas, "Courier New", monospace;
        font-size: 0.86em;
        line-height: 1.45;
        border: 1px solid #000000;
        padding: 0.7em 0.9em;
        margin: 1em 0;
        white-space: pre-wrap;
        overflow-wrap: break-word;
        word-break: normal;
        break-inside: avoid;
        page-break-inside: avoid;
    }

    /* Inline code: isolated LTR so punctuation and identifiers stay intact */
    code {
        font-family: Consolas, "Courier New", monospace;
        font-size: 0.92em;
        direction: ltr;
        unicode-bidi: isolate;
        overflow-wrap: break-word;
    }

    td code {
        overflow-wrap: anywhere;
    }

    pre code {
        font-size: inherit;
        border: none;
        padding: 0;
        overflow-wrap: inherit;
    }

    hr {
        border: none;
        border-top: 1px solid #000000;
        margin: 1.2em 0;
    }

    a {
        text-decoration: underline;
    }

    /* Preserve fine diagram/screenshot detail in monochrome for laser printing */
    img {
        max-width: 100%;
        height: auto;
        filter: grayscale(100%) contrast(1.2);
        break-inside: avoid;
        page-break-inside: avoid;
    }

    svg {
        max-width: 100%;
        height: auto;
    }
}
"""


DEFAULT_FONT_SIZE_PT = 10.5
DEFAULT_FONT_SCALE_PERCENT = 100.0


def build_page_css(
    landscape: bool = False,
    font_scale_percent: float = DEFAULT_FONT_SCALE_PERCENT,
    show_page_numbers: bool = True,
) -> str:
    """Build @page rules (optional centered footer page numbers inside existing margins) and font-size variable."""
    footer_rule = (
        """    @bottom-center {
        content: "Page " counter(page) " of " counter(pages);
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
        font-size: 8.5pt;
        color: #000000;
        vertical-align: middle;
        margin-top: 4mm;
    }"""
        if show_page_numbers
        else ""
    )
    if landscape:
        default_page = f"""@page {{
    size: A4 landscape;
    margin: 15mm;
{footer_rule}
}}"""
    else:
        default_page = f"""@page {{
    size: A4 portrait;
    margin: 18mm;
{footer_rule}
}}"""
    named_landscape = f"""@page landscape {{
    size: A4 landscape;
    margin: 15mm;
{footer_rule}
}}"""
    effective_pt = DEFAULT_FONT_SIZE_PT * (font_scale_percent / 100.0)
    font_var = f":root {{\n    --base-font-size: {effective_pt:.3f}pt;\n}}"
    return f"{default_page}\n\n{named_landscape}\n\n{font_var}"


_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")


def _count_pdf_pages(pdf_path: Path) -> int:
    """Count pages in a Chromium/Edge-generated PDF without external dependencies."""
    try:
        return len(_PDF_PAGE_RE.findall(pdf_path.read_bytes()))
    except OSError:
        return 0


def _build_full_html(
    md_file: Path,
    processed_html: str,
    extra_css: str,
    *,
    landscape: bool,
    font_scale_percent: float,
    show_page_numbers: bool,
    doc_dir: str | None = None,
    doc_lang: str | None = None,
) -> str:
    if doc_dir is None or doc_lang is None:
        detected_dir, detected_lang = _detect_doc_dir_and_lang(processed_html)
        doc_dir = doc_dir or detected_dir
        doc_lang = doc_lang or detected_lang
    page_css = build_page_css(
        landscape=landscape,
        font_scale_percent=font_scale_percent,
        show_page_numbers=show_page_numbers,
    )
    combined_css = "\n\n".join(part for part in (page_css, STRICT_BW_BIDI_CSS, extra_css) if part.strip())
    base_href = html.escape(md_file.parent.as_uri() + "/", quote=True)
    return f"""<!DOCTYPE html>
<html dir="{doc_dir}" lang="{doc_lang}">
<head>
    <meta charset="utf-8">
    <base href="{base_href}">
    <style>{combined_css}</style>
</head>
<body>
{processed_html}
</body>
</html>"""


def _get_persistent_edge_profile() -> Path | None:
    """Return a reusable per-user Edge profile dir to avoid repeated first-run overhead."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return None
    profile_dir = Path(local_app_data) / "md2bwpdf" / "edge_profile"
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        return profile_dir
    except OSError:
        return None


def _log_edge_failure(details: str) -> None:
    """Best-effort diagnostic log for rare headless Edge failures."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return
    try:
        log_path = Path(local_app_data) / "md2bwpdf" / "error.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] v{__version__} {details}\n")
    except OSError:
        pass


def _render_html_to_pdf(edge_exe: str, full_html: str, output_pdf: Path, retries: int = 2) -> tuple[bool, str]:
    """
    Render HTML to PDF via a serialized headless Edge subprocess.
    - Writes to a temp PDF first, then replaces output_pdf so locked files give a clear error.
    - Retries with backoff (falling back from --headless=new to --headless on the last retry).
    """
    last_err = ""
    last_rc: int | None = None
    persistent_profile = _get_persistent_edge_profile()

    with _EDGE_LOCK:
        for attempt in range(retries + 1):
            headless_flag = "--headless=new" if attempt < retries or retries == 0 else "--headless"
            with tempfile.TemporaryDirectory(prefix="md2bwpdf_", ignore_cleanup_errors=True) as tmp_dir:
                tmp_path = Path(tmp_dir)
                temp_html = tmp_path / "document.html"
                temp_html.write_text(full_html, encoding="utf-8")
                temp_pdf = tmp_path / "output.pdf"

                if persistent_profile is not None and attempt == 0:
                    edge_profile = persistent_profile
                else:
                    edge_profile = tmp_path / "edge_profile"
                    edge_profile.mkdir(exist_ok=True)

                cmd = [
                    edge_exe,
                    headless_flag,
                    "--disable-gpu",
                    "--no-pdf-header-footer",
                    "--no-first-run",
                    "--disable-extensions",
                    "--disable-sync",
                    "--disable-background-networking",
                    "--disable-default-apps",
                    "--disable-features=msEdgeFirstRunExperience",
                    f"--user-data-dir={edge_profile}",
                    f"--print-to-pdf={temp_pdf}",
                    temp_html.as_uri(),
                ]

                run_kwargs: dict[str, object] = {"capture_output": True, "text": True}
                if sys.platform == "win32":
                    run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

                result = subprocess.run(cmd, **run_kwargs)  # type: ignore[arg-type]
                last_rc = result.returncode
                last_err = (result.stderr or result.stdout or "").strip()

                if result.returncode == 0:
                    # Wait briefly in case Edge exits slightly before flushing the PDF.
                    for _ in range(14):
                        if temp_pdf.exists() and temp_pdf.stat().st_size > 0:
                            try:
                                output_pdf.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(temp_pdf, output_pdf)
                                return True, ""
                            except PermissionError:
                                return (
                                    False,
                                    f"Error: Could not overwrite {output_pdf}.\n"
                                    "Close the PDF in your viewer and try again.",
                                )
                            except OSError as exc:
                                return False, f"Error: Could not save PDF to {output_pdf}: {exc}"
                        time.sleep(0.15)

            _log_edge_failure(
                f"attempt={attempt + 1}/{retries + 1} flag={headless_flag} "
                f"rc={last_rc} out={output_pdf} err={last_err!r}"
            )
            if attempt < retries:
                time.sleep(0.35 * (attempt + 1))

    msg = f"Error: Edge exited successfully but PDF was not created: {output_pdf}"
    if last_rc not in (None, 0):
        msg = f"Error: Edge failed to generate PDF (exit {last_rc})."
    if last_err:
        msg = f"{msg}\n{last_err}"
    return False, msg


def _estimate_page_count(
    md_file: Path,
    *,
    landscape: bool = False,
    font_scale_percent: float = DEFAULT_FONT_SCALE_PERCENT,
) -> int | None:
    """Render to a temp PDF to determine exact page count for the dialog default."""
    edge_exe = find_msedge()
    if not edge_exe or not md_file.exists():
        return None
    try:
        md_text = md_file.read_text(encoding="utf-8-sig")
        md_text = ensure_blank_line_before_lists(md_text)
        raw_html = markdown.markdown(
            md_text,
            extensions=["extra", "codehilite", "tables", "toc", "sane_lists"],
        )
        processed_html = inject_bidi_attributes(raw_html)
        extra_css = _resolve_style_css()
        full_html = _build_full_html(
            md_file,
            processed_html,
            extra_css,
            landscape=landscape,
            font_scale_percent=font_scale_percent,
            show_page_numbers=True,
        )
        with tempfile.TemporaryDirectory(prefix="md2bwpdf_probe_", ignore_cleanup_errors=True) as tmp_dir:
            probe_pdf = Path(tmp_dir) / "probe.pdf"
            ok, _ = _render_html_to_pdf(edge_exe, full_html, probe_pdf, retries=0)
            if not ok:
                return None
            return _count_pdf_pages(probe_pdf)
    except Exception:
        return None


def ensure_blank_line_before_lists(text: str) -> str:
    """
    Normalize Markdown lists for Python-Markdown:
    - Insert a blank line when a list starts immediately after a paragraph line.
    - Normalize 1-3 space nested list items under a list item to 4 spaces.
    """
    list_item_re = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
    fence_re = re.compile(r"^\s*(?:```|~~~)")
    lines = text.splitlines()
    out: list[str] = []
    in_fence = False

    for line in lines:
        if fence_re.match(line):
            in_fence = not in_fence
            out.append(line)
            continue

        if not in_fence and out:
            prev = out[-1]
            prev_is_list = bool(list_item_re.match(prev))
            curr_is_list = bool(list_item_re.match(line))
            curr_indent = len(line) - len(line.lstrip())
            if prev.strip() != "" and curr_is_list and not prev_is_list:
                out.append("")
            elif prev_is_list and curr_is_list and 1 <= curr_indent < 4:
                line = "    " + line.lstrip()

        out.append(line)

    return "\n".join(out)


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PRE_BLOCK_RE = re.compile(r"<pre\b[^>]*>.*?</pre>", flags=re.IGNORECASE | re.DOTALL)


def _detect_first_strong_dir(html_fragment: str, default: str = "ltr") -> str:
    """Resolve explicit 'rtl' or 'ltr' from the first strongly directional character."""
    plain = html.unescape(_HTML_TAG_RE.sub(" ", html_fragment))
    for ch in plain:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            return "rtl"
        if bidi == "L":
            return "ltr"
    return default


def _detect_doc_dir_and_lang(html_text: str) -> tuple[str, str]:
    """Detect overall document direction and language, ignoring fenced code blocks."""
    without_pre = _PRE_BLOCK_RE.sub(" ", html_text)
    doc_dir = _detect_first_strong_dir(without_pre, default="ltr")
    if doc_dir == "rtl":
        plain = html.unescape(_HTML_TAG_RE.sub(" ", without_pre))
        for ch in plain:
            cp = ord(ch)
            if 0x0590 <= cp <= 0x05FF:
                return "rtl", "he"
            if 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0x08A0 <= cp <= 0x08FF:
                return "rtl", "ar"
        return "rtl", "he"
    return "ltr", "en"


def inject_bidi_attributes(html_text: str, default_dir: str | None = None) -> str:
    """
    Add dir="auto" to block/cell elements, explicit dir="rtl"|"ltr" to <ul>/<ol>/<table>
    (avoiding Chromium's dir="auto" list-marker clipping bug), and dir="ltr" to <pre>,
    without duplicating any existing dir attribute.
    """
    if default_dir is None:
        default_dir, _ = _detect_doc_dir_and_lang(html_text)

    def _set_explicit_dir(match: re.Match[str]) -> str:
        tag = match.group(1)
        rest = match.group(2)
        end_tag = f"</{tag.lower()}"
        close_idx = html_text.lower().find(end_tag, match.end())
        snippet = html_text[match.end(): close_idx if close_idx != -1 else match.end() + 500]
        resolved = _detect_first_strong_dir(snippet, default=default_dir)
        return f'<{tag} dir="{resolved}"{rest}'

    html_text = re.sub(
        r"<(ul|ol|table)(?![^>]*\bdir=)([\s>])",
        _set_explicit_dir,
        html_text,
        flags=re.IGNORECASE,
    )

    auto_tags = r"p|h[1-6]|li|blockquote|td|th"
    html_text = re.sub(
        rf"<({auto_tags})(?![^>]*\bdir=)([\s>])",
        r'<\1 dir="auto"\2',
        html_text,
        flags=re.IGNORECASE,
    )
    html_text = re.sub(
        r"<pre(?![^>]*\bdir=)([\s>])",
        r'<pre dir="ltr"\1',
        html_text,
        flags=re.IGNORECASE,
    )
    return html_text


def _find_msedge_in_registry() -> str | None:
    if winreg is None:
        return None
    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _ = winreg.QueryValueEx(key, None)
                if value and os.path.isfile(value):
                    return value
        except OSError:
            continue
    return None


def find_msedge() -> str | None:
    """Locate msedge.exe via env override, PATH, standard/user install dirs, or Windows registry."""
    env_override = os.environ.get("MSEDGE_PATH")
    if env_override and os.path.isfile(env_override):
        return env_override

    for candidate in ("msedge.exe", "msedge"):
        found = shutil.which(candidate)
        if found:
            return found

    env_roots = [
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("PROGRAMFILES"),
        os.environ.get("LOCALAPPDATA"),
    ]
    rel_edge = Path("Microsoft") / "Edge" / "Application" / "msedge.exe"
    for root in env_roots:
        if root:
            candidate = Path(root) / rel_edge
            if candidate.is_file():
                return str(candidate)

    return _find_msedge_in_registry()


def _resolve_style_css() -> str:
    """Load print_style.css from next to the exe (override), PyInstaller bundle, or script dir."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "print_style.css")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "print_style.css")
    else:
        candidates.append(Path(__file__).resolve().parent / "print_style.css")

    for css_file in candidates:
        if css_file.is_file():
            return css_file.read_text(encoding="utf-8")
    return ""


def _show_error_dialog(message: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, "md2bwpdf — Error", 0x10)
    except Exception:
        pass


def _fail(message: str, exit_code: int = 1) -> None:
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if getattr(sys, "frozen", False) and (sys.stderr is None or not sys.stderr.isatty()):
        _show_error_dialog(message)
    sys.exit(exit_code)


def _prompt_options_dialog(
    md_file: Path,
    default_font_scale: float = DEFAULT_FONT_SCALE_PERCENT,
    default_landscape: bool = False,
    default_open_pdf: bool = True,
    default_print: bool = False,
    default_page_numbers: bool | None = None,
) -> tuple[float, bool, bool, bool, bool | None] | None:
    """Show a compact native options dialog. Returns (font_scale, landscape, open_pdf, print_directly, page_numbers) or None."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    result: dict[str, object] = {"value": None}
    state: dict[str, object] = {
        "closed": False,
        "probe_done": default_page_numbers is not None,
        "user_toggled_pages": default_page_numbers is not None,
    }

    root = tk.Tk()
    root.title("MD to B&W PDF")
    root.resizable(False, False)
    root.attributes("-topmost", True)

    style = ttk.Style(root)
    style.configure("TLabel", font=("Segoe UI", 10))
    style.configure("TCheckbutton", font=("Segoe UI", 10))
    style.configure("TButton", font=("Segoe UI", 10), padding=(10, 4))

    frame = ttk.Frame(root, padding=18)
    frame.grid(row=0, column=0, sticky="nsew")

    display_name = md_file.name if len(md_file.name) <= 52 else md_file.name[:49] + "..."
    ttk.Label(frame, text=display_name, font=("Segoe UI", 10, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
    )

    ttk.Label(frame, text="Font size (%):").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=5)
    font_var = tk.StringVar(value=f"{default_font_scale:g}")
    font_spin = ttk.Spinbox(frame, from_=50, to=200, increment=5, textvariable=font_var, width=10, font=("Segoe UI", 10))
    font_spin.grid(row=1, column=1, sticky="w", pady=5)

    landscape_var = tk.BooleanVar(value=default_landscape)
    ttk.Checkbutton(frame, text="Landscape (A4)", variable=landscape_var).grid(
        row=2, column=0, columnspan=2, sticky="w", pady=(10, 3)
    )

    page_numbers_var = tk.BooleanVar(value=bool(default_page_numbers) if default_page_numbers is not None else False)
    pages_row = ttk.Frame(frame)
    pages_row.grid(row=3, column=0, columnspan=2, sticky="w", pady=3)

    def _on_toggle_page_numbers() -> None:
        state["user_toggled_pages"] = True

    ttk.Checkbutton(
        pages_row,
        text="Print page numbers",
        variable=page_numbers_var,
        command=_on_toggle_page_numbers,
    ).grid(row=0, column=0, sticky="w")
    page_hint_var = tk.StringVar(value="" if default_page_numbers is not None else "(checking...)")
    ttk.Label(pages_row, textvariable=page_hint_var, font=("Segoe UI", 9)).grid(row=0, column=1, sticky="w", padx=(6, 0))

    open_var = tk.BooleanVar(value=default_open_pdf)
    ttk.Checkbutton(frame, text="Open PDF when done", variable=open_var).grid(
        row=4, column=0, columnspan=2, sticky="w", pady=3
    )

    print_var = tk.BooleanVar(value=default_print)
    ttk.Checkbutton(frame, text="Send to default printer", variable=print_var).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=(3, 14)
    )

    def _on_convert(_event=None) -> None:
        raw = font_var.get().strip().rstrip("%").strip()
        try:
            scale = float(raw)
        except ValueError:
            messagebox.showerror("Invalid font size", f"'{font_var.get()}' is not a valid percentage.", parent=root)
            font_spin.focus_set()
            return
        if scale <= 0:
            messagebox.showerror("Invalid font size", "Font size percentage must be greater than 0.", parent=root)
            font_spin.focus_set()
            return
        if state["user_toggled_pages"] or state["probe_done"]:
            chosen_page_numbers: bool | None = page_numbers_var.get()
        else:
            chosen_page_numbers = None
        state["closed"] = True
        result["value"] = (scale, landscape_var.get(), open_var.get(), print_var.get(), chosen_page_numbers)
        root.destroy()

    def _on_cancel(_event=None) -> None:
        state["closed"] = True
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=6, column=0, columnspan=2, sticky="e")
    ttk.Button(buttons, text="Cancel", command=_on_cancel).grid(row=0, column=0, padx=(0, 6))
    convert_btn = ttk.Button(buttons, text="Convert", command=_on_convert)
    convert_btn.grid(row=0, column=1)

    root.bind("<Return>", _on_convert)
    root.bind("<Escape>", _on_cancel)
    root.protocol("WM_DELETE_WINDOW", _on_cancel)

    if default_page_numbers is None:
        def _apply_probe(count: int | None) -> None:
            if state["closed"]:
                return
            if count is None or count <= 0:
                page_hint_var.set("")
                return
            state["probe_done"] = True
            page_hint_var.set(f"({count} page)" if count == 1 else f"({count} pages)")
            if not state["user_toggled_pages"]:
                page_numbers_var.set(count > 1)

        def _probe_worker() -> None:
            count = _estimate_page_count(
                md_file,
                landscape=default_landscape,
                font_scale_percent=default_font_scale,
            )
            if not state["closed"]:
                try:
                    root.after(0, _apply_probe, count)
                except tk.TclError:
                    pass

        threading.Thread(target=_probe_worker, daemon=True).start()

    # Center on screen
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = (root.winfo_screenwidth() - w) // 2
    y = (root.winfo_screenheight() - h) // 2
    root.geometry(f"+{x}+{y}")

    font_spin.focus_set()
    font_spin.selection_range(0, "end")
    root.mainloop()
    return result["value"]  # type: ignore[return-value]


def convert_md_to_bw_pdf(
    input_md_path: str,
    output_pdf_path: str | None = None,
    print_directly: bool = False,
    landscape: bool = False,
    font_scale_percent: float = DEFAULT_FONT_SCALE_PERCENT,
    open_pdf: bool = False,
    page_numbers: bool | None = None,
) -> Path:
    if font_scale_percent <= 0:
        _fail(f"Error: font size percentage must be positive, got {font_scale_percent}%.")

    md_file = Path(input_md_path).resolve()
    if not md_file.exists():
        _fail(f"Error: file not found: {md_file}")

    edge_exe = find_msedge()
    if not edge_exe:
        _fail(
            "Error: msedge.exe not found (checked MSEDGE_PATH, PATH, "
            "Program Files, LocalAppData, and Windows Registry)."
        )

    if output_pdf_path is None:
        output_pdf = md_file.with_suffix(".pdf")
    else:
        output_pdf = Path(output_pdf_path).resolve()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    md_text = md_file.read_text(encoding="utf-8-sig")
    md_text = ensure_blank_line_before_lists(md_text)

    raw_html = markdown.markdown(
        md_text,
        extensions=["extra", "codehilite", "tables", "toc", "sane_lists"],
    )
    processed_html = inject_bidi_attributes(raw_html)
    extra_css = _resolve_style_css()

    # Auto mode (None): render with page numbers first; only re-render without if single-page.
    initial_show_numbers = True if page_numbers is None else page_numbers
    full_html = _build_full_html(
        md_file,
        processed_html,
        extra_css,
        landscape=landscape,
        font_scale_percent=font_scale_percent,
        show_page_numbers=initial_show_numbers,
    )
    ok, err_msg = _render_html_to_pdf(edge_exe, full_html, output_pdf)
    if not ok:
        _fail(err_msg)

    if page_numbers is None and _count_pdf_pages(output_pdf) <= 1:
        no_num_html = _build_full_html(
            md_file,
            processed_html,
            extra_css,
            landscape=landscape,
            font_scale_percent=font_scale_percent,
            show_page_numbers=False,
        )
        ok, err_msg = _render_html_to_pdf(edge_exe, no_num_html, output_pdf)
        if not ok:
            _fail(err_msg)

    if sys.stdout is not None:
        print(f"Created B&W PDF: {output_pdf}")

    if open_pdf and sys.platform == "win32":
        os.startfile(str(output_pdf))

    if print_directly:
        if sys.stdout is not None:
            print("Sending to default printer...")
        escaped_path = str(output_pdf).replace("'", "''")
        ps_cmd = f"Start-Process -FilePath '{escaped_path}' -Verb Print"
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True)

    return output_pdf


def _parse_font_size_percent(value: str) -> float:
    cleaned = value.strip()
    if cleaned.endswith("%"):
        cleaned = cleaned[:-1].strip()
    try:
        percent = float(cleaned)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid font size '{value}'. Use a percentage (e.g. 85 or 120%)."
        ) from exc
    if percent <= 0:
        raise argparse.ArgumentTypeError(f"Font size percentage must be positive, got {percent}%.")
    return percent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert Markdown to pure black-and-white BiDi PDF via headless Microsoft Edge."
    )
    parser.add_argument("input_md", help="Path to the input Markdown file.")
    parser.add_argument("-o", "--output", default=None, help="Optional output PDF path.")
    parser.add_argument("--print", dest="print_directly", action="store_true", help="Send PDF to default printer.")
    parser.add_argument("--landscape", action="store_true", help="Render pages in A4 landscape orientation.")
    parser.add_argument(
        "--font-size",
        type=_parse_font_size_percent,
        default=DEFAULT_FONT_SCALE_PERCENT,
        help="Font size scale in percent (default: 100%%, which equals 10.5pt). Example: --font-size 85 or 120%%.",
    )
    parser.add_argument(
        "--open",
        dest="open_pdf",
        action="store_true",
        help="Open the generated PDF in the default viewer when finished.",
    )
    parser.add_argument(
        "--page-numbers",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Show 'Page X of Y' footer. Default: automatic (only when pages > 1).",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Show a compact options dialog (font size, landscape, page numbers, open/print) before converting.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


if __name__ == "__main__":
    raw_argv = sys.argv[1:]
    args = parse_args(raw_argv)

    md_path = Path(args.input_md).resolve()
    if not md_path.exists():
        _fail(f"Error: file not found: {md_path}")

    font_scale = args.font_size
    landscape = args.landscape
    open_pdf = args.open_pdf
    print_directly = args.print_directly
    page_numbers = args.page_numbers

    # Automatically show the dialog when launched from Explorer (frozen exe with just a file path)
    auto_gui = getattr(sys, "frozen", False) and len(raw_argv) == 1
    if args.gui or auto_gui:
        chosen = _prompt_options_dialog(
            md_path,
            default_font_scale=font_scale,
            default_landscape=landscape,
            default_open_pdf=True if auto_gui and not open_pdf else open_pdf,
            default_print=print_directly,
            default_page_numbers=page_numbers,
        )
        if chosen is None:
            sys.exit(0)
        font_scale, landscape, open_pdf, print_directly, page_numbers = chosen

    convert_md_to_bw_pdf(
        str(md_path),
        output_pdf_path=args.output,
        print_directly=print_directly,
        landscape=landscape,
        font_scale_percent=font_scale,
        open_pdf=open_pdf,
        page_numbers=page_numbers,
    )
