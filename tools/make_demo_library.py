#!/usr/bin/env python3
"""
Builds a demo library from the invented test paperwork in tests/fixtures/pdf,
for README screenshots (no production material anywhere near the camera).

    ./.venv/bin/python tools/make_demo_library.py ["/path/to/MY FILM Demo"]

Default location: "MY FILM Demo" on the Desktop. Then open it in the app with
File ▸ Open Library… as Assistant Editor (Admin).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from linedbinder.library import Library  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(HERE), "tests", "fixtures", "pdf")
# Shooting order. The scanned Day 8 pages are left out (they'd only add to
# Needs Filing). Pages 1-8 have facing sheets and lined pages and no warnings.
ORDER = [
    "MY_FILM_Script_Notes_Day_1_Main_Unit.pdf",
    "MY_FILM_Script_Notes_Day_2_Main_Unit.pdf",
    "MY_FILM_Progress_Report_Day_2_Main_Unit_Rev_001.pdf",
    "MY_FILM_Script_Notes_Day_3_Main_Unit.pdf",
    "MY_FILM_Script_Notes_Day_4_All_Units.pdf",
    "MY_FILM_Script_Notes_Day_5_Main_Unit.pdf",
    "MY_FILM_Script_Notes_Day_6_Main_Unit.pdf",
    "MY_FILM_Other_Layout_Day_7_Main_Unit.pdf",
]


def main():
    dest = sys.argv[1] if len(sys.argv) > 1 else \
        os.path.join(os.path.expanduser("~"), "Desktop", "MY FILM Demo")
    if os.path.exists(os.path.join(dest, "library.json")):
        sys.exit(f"A library already exists at {dest}. Delete it or pick another folder.")
    lib = Library(dest)
    for name in ORDER:
        lib.import_pdf(os.path.join(FIXTURES, name))
    lib.release_lock()
    print(f"Demo library: {dest}")
    print(f"{len(lib.script_pages())} script pages, {len(lib.active())} active sheets, "
          f"{len(lib.unfiled())} in Needs Filing")


if __name__ == "__main__":
    main()
