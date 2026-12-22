"""
Problem reports for testers: one zip with everything needed to diagnose an
issue, created on this Mac and sent by the tester however they like (email,
AirDrop). Nothing is uploaded. Script text and source PDFs are excluded unless
the tester explicitly includes them, since script paperwork is confidential.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import platform
import zipfile

from . import __version__


def _redacted_index(data: dict, include_text: bool) -> dict:
    d = copy.deepcopy(data)
    if not include_text:
        for it in d.get("items", []):
            if "text" in it:
                it["text"] = f"<{len(it['text'])} characters of script text removed>"
    return d


def library_summary(lib) -> str:
    """Human-readable overview: what's in the binder and how it's filed."""
    if lib is None:
        return "No library open."
    from .library import revision_of
    lines = [f"Library folder name: {os.path.basename(os.path.normpath(lib.root))}",
             f"Mode: {'view only (Picture Editor)' if lib.readonly else 'admin (Assistant Editor)'}",
             f"Items: {len(lib.items)} total, {len(lib.active())} active",
             f"Script pages: {len(lib.script_pages())}",
             f"Revisions present: {', '.join(lib.revisions()) or 'none recognized'}",
             f"Unfiled pages: {len(lib.unfiled())}",
             "", "Imports (oldest first):"]
    for imp in lib.data.get("imports", []):
        lines.append(f"  #{imp['seq']:>3}  {imp['imported_at']}  {imp['file']}  "
                     f"({imp.get('pages', '?')} pages)")
    warned = [(p, w) for p in lib.script_pages() for w in lib.page_warnings(p)]
    lines += ["", f"Pages with warnings: {len({p for p, _ in warned})}"]
    for p, w in warned[:200]:
        lines.append(f"  p.{p}: {w}")
    return "\n".join(lines)


def make_report(out_dir: str, description: str, lib=None, log_file: str = None,
                screenshot_png: bytes = None, include_index: bool = True,
                include_text: bool = False, include_pdfs: bool = False,
                context: dict = None) -> str:
    """Write LinedBinder-Report-<date>.zip in out_dir; return its path."""
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = os.path.join(out_dir, f"LinedBinder-Report-{stamp}.zip")
    ctx = dict(context or {})
    header = [
        "LINED BINDER PROBLEM REPORT",
        f"Created: {_dt.datetime.now():%Y-%m-%d %H:%M}",
        f"App version: {__version__}",
        f"macOS: {platform.mac_ver()[0] or platform.platform()}  ({platform.machine()})",
        f"Python: {platform.python_version()}",
    ] + [f"{k}: {v}" for k, v in ctx.items()] + [
        "",
        "WHAT HAPPENED (from the tester):",
        description.strip() or "(no description given)",
        "",
        "Included: " + ", ".join(x for x, on in (
            ("error log", bool(log_file)), ("screenshot", bool(screenshot_png)),
            ("library index", include_index and lib is not None),
            ("script text", include_text and include_index and lib is not None),
            ("source PDFs", include_pdfs and lib is not None)) if on),
        "",
        library_summary(lib),
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", "\n".join(header))
        if log_file:
            for f in (log_file, log_file + ".1"):
                if os.path.exists(f):
                    z.write(f, os.path.basename(f))
        if screenshot_png:
            z.writestr("screenshot.png", screenshot_png)
        if lib is not None and include_index:
            z.writestr("library.json", json.dumps(
                _redacted_index(lib.data, include_text), indent=1))
        if lib is not None and include_pdfs:
            for imp in lib.data.get("imports", []):
                src = os.path.join(lib.root, imp["source"])
                if os.path.exists(src):
                    z.write(src, os.path.join("deliveries", os.path.basename(src)))
    return path
