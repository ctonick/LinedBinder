# Lined Binder

A macOS digital lined script binder for film editorial. Facing sheets on
the left, the lined script page on the right, bound together by script page
number, in the US film industry layout (facing sheets per script page, US
revision colors). It files the script supervisor's daily PDFs automatically,
keeps up with script revisions, and takes the collated complete lined script
at wrap. Everything stays on your Mac: Lined Binder makes no network
connections, and has no accounts or cloud.

Made for digital paperwork exported from ScriptE. Hand-lined or scanned pages
can be filed by hand but aren't read. Paperwork organized by scene, such as
UK-style continuity sheets, is out of scope.

**Important.** Lined Binder is a free, unsupported personal project provided
"as is" under the MIT License (`LICENSE`). It can misfile, misread or leave out
information, and it isn't a system of record: check it against the script
supervisor's original paperwork, and keep your own backups of the PDFs and of
the library folder. You're responsible for following your production's
confidentiality and security requirements. A diagnostic report can contain
confidential material, including a screenshot if you add one: review it before
sharing it. Issues and pull requests are closed; you're welcome to fork it.
Third-party components and their licenses are listed in
`THIRD_PARTY_NOTICES.md`, with full texts in the release zip's `Licenses`
folder.

Lined Binder isn't affiliated with or endorsed by the makers of ScriptE, Avid
(NEXIS) or any other company. Trademarks belong to their respective owners.

## Download and install

Requires a Mac with Apple Silicon (M1 or later) and macOS 14.4 (Sonoma) or
later.

1. Download the Lined Binder zip from the latest
   [release](https://github.com/ctonick/LinedBinder/releases/latest), under
   Assets.
2. Unzip it and drag **Lined Binder** into your Applications folder.
3. Double-click it. The app is signed and notarized by Apple, so it opens
   without a security warning. The first time, it shows the notice above
   (also under Help ▸ Important Notice…).

The zip also holds **Read Me First.txt**, the full user guide (also under
Help ▸ Lined Binder Read Me in the app). To update later, replace the app in
Applications; libraries live in their own folders and aren't affected.

## Getting started

1. **New Library…**, type the project name, and choose where the library
   folder goes: shared storage (e.g. a NEXIS workspace) to share it with the
   cutting room, or somewhere like Documents. Use one library per project.
2. Choose a role. One person per project manages the binder (**Assistant
   Editor — Admin Mode**); everyone else opens it as **Picture Editor —
   View this Binder**, which never writes to the library and picks up new
   pages a few seconds after they're filed.
3. **Import** (⌘I) the script supervisor's PDFs, oldest shoot day first, or
   set an inbox folder (Binder ▸ Set Inbox Folder…) and drop each day's PDF
   into it.
4. Check the banner over each spread: amber ⚠ warnings are worth a look
   (facing sheets with nothing lined yet, lines with no facing sheet), blue ℹ
   notes are usually harmless.

Before relying on it for a new show, import the first delivery and compare a
few pages against the PDF.

## What it does

* **Binding:** facing sheets build up per script page; lined pages stack with
  their "(cont)" / "(dup)" overflow sheets. A newer delivery's lined page
  replaces the older one (kept in History). An older facing sheet is replaced
  only when every slate on it is on the newer delivery's sheets for that page.
  A supervisor's numbered set ("Page 1 of 5" to "5 of 5") stays in their order.
* **Continuation pages:** a page whose lines continue from an earlier page
  shows that page's facing sheets, marked "↩ from p.32".
* **Reports:** progress reports and editor logs get their own sections, one
  entry per shoot day and unit. A "(REVISED)" report wins in either import
  order; an "All Units" report replaces the unit reports it fully covers.
* **Script revisions:** when new-color pages (e.g. GOLDENROD after YELLOW)
  re-line older ones, the app offers to conform: older pages are retired to
  History once every line and scene on them has arrived on new pages, and
  their facing sheets move to the new page numbers. Pages not yet re-lined
  stay behind the new ones, like a paper binder ("PREVIOUS DRAFT").
* **Complete lined script:** the collated document sent at wrap replaces the
  earlier deliveries' sheets wherever they're filed, keeping the shoot days
  and units the binder already had. Import it after the dailies.
* **Special pages:** merged pages (`25-26`), extra scenes with no page number
  (`SC 999`), and unlined pages are filed and labeled as such.
* **Finding things:** search a slate (`38A`), page (`p25`), scene (`sc 49`) or
  any facing-sheet text; Advanced search (⌘⇧F) finds scenes by location,
  speaking character, INT/EXT, time of day and keywords. Pages | Scenes
  switches the list between page and scene order.
* **Fixing mistakes:** right-click any page to file it elsewhere, return it to
  its original page, remove it (kept in History) or open it in Preview. ⌘Z
  undoes the last few changes, including a whole import; History (⌘Y) shows
  every delivered version of a page.
* **Export** (⌘E): one PDF of the whole binder as facing/lined spreads.
* **Looks:** View ▸ UI Theme (Standard, Standard Dark, Retro, Starship) and
  View ▸ Page Appearance (Normal, Dark, Dim; display only).
* **Safety:** Lined Binder is designed to keep a copy of every imported PDF
  and every earlier version of a page (removing or replacing a page doesn't
  erase it; undoing an import removes that import's copies), but it is not a
  substitute for your own backups. `library.json` is the index, with
  `library.json.bak` and the index from before each of the last 10 imports in
  `backups/`; a damaged index is restored from the newest good backup. The
  error log is at `~/Library/Logs/LinedBinder/lined_binder.log`.
* **Diagnostic reports:** Help ▸ Save Diagnostic Report… writes a zip to the
  Desktop with your description, the error log and the binder's structure
  (page numbers, slates, days, file names, the script's title). A screenshot,
  script text and the original PDFs are added only if you tick them. Nothing
  is sent anywhere; review the zip before sharing it.

## Known limitations

* Digital lined scripts only. Scanned or hand-lined pages go to Needs Filing
  and are filed by hand (right-click ▸ File as…), with their lined setups
  ticked in; the app can't check them against each other.
* Tested on ScriptE exports from several shows and layouts. Other apps or
  templates may not be read; unrecognized pages go to Needs Filing.
* Setup labels drawn by hand on an otherwise digital page can't be read; set
  them with right-click ▸ Set Lined Setups….
* Circled takes are drawn graphics and can't be searched. Where the
  supervisor types "FAV" in the comments, searching `FAV` finds them.
* Everyone sharing a binder should use the same version; an older copy
  refuses a library written by a newer one rather than misreading it.

---

## Building from source

For forks and anyone who'd rather run it from source. Needs Python 3.10–3.13
(tested with 3.13; `python3 --version`) and, the first time, network access to
download PySide6, pypdf and NumPy from PyPI.

    cd LinedBinder
    bash setup.sh            # once: creates .venv and installs requirements.txt
    bash run.sh              # starts the app (or double-click Lined Binder.command)

`bash build_app.sh` builds `dist/Lined Binder.app` and a shareable
`dist/Lined Binder <version>.zip` (the app, `Read Me First.txt` from
`README_APP.txt`, and the licenses). Without signing settings the app is
signed ad hoc: fine on the Mac that built it, but other Macs need System
Settings ▸ Privacy & Security ▸ Open Anyway the first time. To sign and
notarize with your own Apple Developer ID, set `SIGN_ID` (the name shown by
`security find-identity -v -p codesigning`) and `NOTARY_PROFILE` (created
with `xcrun notarytool store-credentials`); see the comments at the top of
`build_app.sh`. `--public` builds the unsupported public edition
(`linedbinder/build_info.py`); `--universal` builds for Apple Silicon and
Intel if the Python and PySide6 in `.venv` are universal2.

**New paperwork layouts:** `bash inspect.sh delivery.pdf` lists every page of
a PDF with its detected type, script page, sheet "x of y", shoot day and
slates, and the spreads it would build, without touching any library
(`--text 8` prints each page's raw text). The patterns are in `PROFILE` at the
top of `linedbinder/parser.py`.

**Tests:** `./.venv/bin/python tests/run_tests.py` runs the non-GUI regression
suite on invented paperwork for an invented film ("MY FILM": Ray, Gene and
Rod) in `tests/fixtures/pdf/`, generated by `tests/fixtures/make_fixtures.py`
(needs `tests/requirements-dev.txt`). All of its text, scenes, slates and dates
were written for the tests. `tools/make_demo_library.py` builds a library
from the invented paperwork, and `tools/release_scan.py` checks a copy of the
project for email addresses, phone numbers, local paths and words from a list
you supply, including text inside PDFs, before you publish it.

**Notes for maintainers:**

* The parser works with pypdf 5.x and 6.x; newer pypdf runs neighboring text
  together ("79B79C79C"), so slate rows tolerate missing spaces and setup
  labels are read from the PDF's individual text pieces. `requirements.txt`
  pins the line the app was built and tested with.
* Library layout: `library.json` (index), `pages/` (one PDF per filed page),
  `sources/` (every delivered PDF, untouched), `backups/`. A library records
  the schema and app version that wrote it.
* When a new version reads labels or reports differently, the first Admin
  open re-reads what's already stored once (`LABEL_READER`, `REPORT_READER`
  in `linedbinder/library.py`) and logs each change.
* Theme stylesheets are in `app.py` (`STARSHIP_QSS` and friends; per-theme
  settings in `STYLED`). Page Appearance is applied in `Renderer.pixmap`; Dark
  maps each pixel to `c + 255 − max − min` (hue kept) and needs NumPy.
