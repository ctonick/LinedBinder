#!/usr/bin/env python3
"""
Dry run: show how Lined Binder would file every page of one or more PDFs,
without touching any library. Run this on each new production's first
script supervisor delivery before trusting the importer.

    python3 inspect_pdf.py path/to/file.pdf [more.pdf ...] [--text N]

--text N prints the first N extracted lines of each page (for adjusting
the patterns in linedbinder/parser.py).
"""
import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from linedbinder.parser import parse_pdf, file_context  # noqa: E402
from linedbinder.library import Library  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--text", type=int, default=0)
    a = ap.parse_args()
    missing = [p for p in a.pdfs if not os.path.isfile(p)]
    for p in missing:
        print(f"! Not found, skipped: {p}")
    a.pdfs = [p for p in a.pdfs if os.path.isfile(p)]
    if not a.pdfs:
        return

    for path in a.pdfs:
        print(f"\n=== {os.path.basename(path)}")
        infos = parse_pdf(path)
        day, unit, src = file_context(path, infos)
        print(f"Delivery: {day or '?'} / {unit or '?'}  (from {src})")
        print(f"{'src':>4}  {'type':7} {'scr p.':6} {'sheet':6} {'days':8} {'printed':9} slates / setup labels")
        for info in infos:
            sheet = (f"{info.sheet_index}/{info.sheet_count}" if info.sheet_index
                     else (f"({info.overflow})" if info.overflow else ""))
            what = (", ".join(info.slates) if info.kind == "facing"
                    else info.report_type if info.kind == "report"
                    else ", ".join(info.labels))
            print(f"{info.source_index + 1:>4}  {info.kind:7} {info.script_page or '-':6} "
                  f"{sheet:6} {'/'.join(d.replace('Day ', 'D') for d in info.shoot_days)[:8]:8} "
                  f"{(info.date or '')[:9]:9} {what}")
            for w in info.warnings:
                print(f"{'':6}! {w}")
            if a.text:
                for ln in [l for l in info.text.splitlines() if l.strip()][: a.text]:
                    print(f"{'':6}| {ln}")

    # Simulated binder built from these files, in the order given.
    with tempfile.TemporaryDirectory() as tmp:
        lib = Library(tmp)
        for path in a.pdfs:
            print("\n" + lib.import_pdf(path).summary())
        print("\n=== Binder spreads")
        for page in lib.script_pages():
            sheets = lib.lined_sheets(page)
            facing = lib.facing_for(page)
            left = "; ".join(f"{'/'.join(f.get('slates', [])[:3])}{'…' if len(f.get('slates', [])) > 3 else ''}"
                             f" [{', '.join(f.get('shoot_days') or ['?'])}]"
                             for f in facing) or "(none - lines continue from an earlier page)"
            print(f"p.{page:<5} lined sheets={len(sheets)}  facing: {left}")
            if not facing:
                carried = lib.carried_facing(page)
                if carried:
                    print(f"{'':8}  shows carried sheets from p."
                          + ", p.".join(sorted({f['script_page'] for f in carried})))
            for w in lib.page_warnings(page):
                print(f"{'':8}! {w}")
            for n in lib.page_notes(page):
                print(f"{'':8}  note: {n}")
        for day, unit in lib.report_days():
            r = lib.reports_for(day, unit)
            kinds = sorted({x.get("report_type") for x in r})
            print(f"Reports {day} / {unit}: {len(r)} page(s) - {', '.join(kinds)}")
        unf = lib.unfiled()
        if unf:
            print(f"\n{len(unf)} page(s) could not be classified and would need manual filing.")


if __name__ == "__main__":
    main()
