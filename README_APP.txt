LINED BINDER — READ ME FIRST
============================

A digital lined script binder: facing pages on the left, lined script pages
on the right, filed automatically from the script supervisor's daily PDFs.
Everything stays on your Mac: Lined Binder makes no network connections.

Builds a US film industry style lined script: one facing sheet (or more)
per script page, bound to that page's lined script page, with US script
revision colors. Paperwork organized another way, such as continuity sheets
grouped by scene, isn't supported.

Made for digital paperwork: facing pages and lined script pages exported
as PDFs from a script supervisor app such as ScriptE. Hand-lined pages
(lines drawn on paper, then scanned) and other handwritten paperwork
aren't read. They land in Needs Filing, and you file each page by hand
(see Fixing Mistakes).

Requires a Mac with Apple Silicon (an "M" chip: Apple menu > About This Mac)
and macOS 14.4 (Sonoma) or later.


IMPORTANT
---------
Lined Binder is a free, unsupported personal project provided "as is"
under the MIT License. It can misfile, misread or leave out information,
and it isn't a system of record: check it against the script supervisor's
original paperwork, and keep your own backups of the PDFs and of the
library folder.

You're responsible for following your production's confidentiality and
security requirements. A diagnostic report can contain confidential
material, including a screenshot if you add one: review it before sharing
it.

Lined Binder isn't affiliated with or endorsed by the makers of ScriptE,
Avid (NEXIS) or any other company. Trademarks belong to their respective
owners.

The app shows this notice the first time it opens; read it again any time
under Help > Important Notice….


1. INSTALL (once)
-----------------
1. Drag "Lined Binder" into your Applications folder.
2. Double-click it. The app is signed and notarized by Apple, so it opens
   without a security warning. (A copy you built yourself, or got from
   someone else, may instead need System Settings > Privacy & Security >
   Open Anyway the first time.)


2. SET UP A PROJECT
-------------------
Lined Binder keeps each project in a "library": a folder holding the
project's imported pages and everything the app needs to display them.
Use a separate library for every project.

Assistant Editor (manages the binder):
1. Choose New Library…
2. Type the project name (for example, the film's title).
3. Choose where the library folder goes. To share it with the cutting
   room, put it on the shared storage (e.g. a NEXIS workspace the editor
   can see); otherwise e.g. Documents > Lined Binder.

Picture Editor (views the binder):
1. Choose Open Library… and select the project's library folder on the
   shared storage.
2. Choose "Picture Editor — View this Binder".
   New pages appear automatically, a few seconds after your assistant
   files them. Nothing you do can change the binder.

The first time a library is opened on a Mac, the app asks which role you
have; the choice is remembered. Change it with Binder > Change Role for
This Binder…

IMPORTANT: Only one person per project should manage the binder (Admin
Mode). Two people managing the same binder at once can overwrite each
other's changes. The app warns if a binder is already being managed on
another Mac. Everyone else opens it as Picture Editor.

Everyone sharing a binder should use the same version of Lined Binder.

3. DAILY USE
------------
Assistant Editor: Import (⌘I) the script supervisor's PDFs, oldest shoot
day first.
Pages are filed automatically: facing sheets on the left, lined pages on
the right, progress reports and editor logs in their own sections.

Optional: Binder > Set Inbox Folder… — any PDF saved into that folder is
imported automatically.

Getting around
  Click a page in the list, or use the ‹ › buttons (or arrow keys).
  Pages | Scenes (top of the list) switches the list between script pages
  and scene numbers. A scene opens on the first page it appears on;
  ‹ › then step scene by scene. Omitted scenes are shown in gray.
  Search (⌘F): a slate (38A), a page (p25), a scene (sc 49), or any text.
  Advanced… (⌘⇧F, next to the search box) finds scenes by screenplay
  fields: location, speaking character, INT/EXT, time of day, keywords,
  and "shot scenes only". One place often has several names in a script
  ("RAY'S HOUSE / BATHROOM", "RAY'S HOME OFFICE"…): tick every name you
  want in the Locations list, or type alternatives separated by commas
  ("ray's house, ray's home"). Results update as you type; click a row
  to open that scene. "Copy List" copies the results as text.
  Shortcut in the search box: loc:ray's house char:gene kw:phone
  Click a section heading (Lined Script, Progress Reports, Editor Logs) to
  open or close it.
  Fit Page / Fit Width / − / + to zoom; pinch or ⌘-scroll also zoom.
  ⌘1 shows or hides the page list. ⌘0 hides it for a full-width view.
  View > UI Theme switches between Standard (follows macOS Light/Dark),
  Standard Dark, Retro and Starship.
  View > Page Appearance changes how the pages themselves look:
    Normal - as printed.
    Dark   - dark paper, light text; red and blue lines stay red and blue.
    Dim    - paper tinted gray to cut glare; nothing inverted.
  This only changes the screen: Export and Open in Preview show the
  original pages.

What the page list tells you (gray text on the right)
  "2 facing"      facing sheets filed on this page
  "+1"            an extra lined sheet ("cont" or "dup" overflow page)
  "cont. ← 32"    no facing sheet of its own; its lines continue from an
                  earlier page, and those facing sheets are shown, marked
                  "↩ from p.32"
  "unlined"       a script page with no setups lined on it yet
  ⚠               the page has a warning

Anything worth knowing about a page appears in a banner across the top of
the pages: amber ⚠ for warnings (something to check), blue ℹ for notes
(usually harmless, e.g. a setup label the app couldn't read). "Show all"
expands it when there's more than one.

Pages you may see
  38-39           pages merged by a script revision; searching p38 or p39
                  finds it
  SC 200          an extra scene with no script page (e.g. establishing
                  shots); listed at the end
  PREVIOUS DRAFT  when a new revision's page (e.g. GOLDENROD) arrives without
                  all the takes lined on the old page (e.g. YELLOW), the old
                  page stays filed behind the new one, just like in a paper
                  binder. Scroll down in the lined pane to see it; the page
                  list shows "prev draft". It's filed away automatically
                  (with Conform) once all its takes are re-lined.

Reports
  Progress Reports and Editor Logs have their own sections, one entry per
  day. A progress report marked "(REVISED)" replaces the original, in
  whichever order they're imported.
  When a second unit shoots, the paperwork may include one report per unit
  plus an "All Units" report. If the All Units report lists every setup
  from the unit reports, only it is shown; the unit reports stay in
  History. If something is missing from it, all of them are kept and the
  import says what's missing.


SCRIPT REVISIONS (Assistant Editor)
Revision colors go: White, Blue, Pink, Yellow, Green, Goldenrod, Buff,
Salmon, Cherry, then Tan, Gray, Ivory on longer shows; then the second
round starts again (Double White, Double Blue / 2nd Blue, 2nd Pink, …).
Shows that skip colors (straight from Cherry to 2nd Blue, say) work too.
When pages in a new revision color arrive (e.g. GOLDENROD after YELLOW),
page numbers can change and the script supervisor re-lines shot scenes onto
the new pages. As soon as an import brings new-color pages that fully
re-line older ones, the app asks whether to conform now. Conforming retires
those old pages (kept in History) and moves their facing sheets to the new
pages ("moved from p.84 (GOLDENROD)"). Click "Show Details…" to see exactly
what will change. An old page is only filed away once every scene on it has
arrived on new-color pages and every take on it has been re-lined there.
It can be undone (⌘Z), and run later from Binder > Conform to Script
Revision….

At wrap, the script supervisor's complete (collated) lined script can be
imported on top of the dailies: it replaces the earlier facing and lined
sheets wherever they are filed and keeps their shoot days. Reports stay,
and so do sheets you filed by hand, unless it brings a new version of
their page. ⌘Z undoes it.


4. FIXING MISTAKES (Assistant Editor)
------------------------------------
Undo (⌘Z) reverts the last few changes, including a whole import.
Right-click any page for: File as… (move it to another page), Return to
original page, Remove from binder, History, Open in Preview.
History (⌘Y) shows every delivered version of a page and can restore one.

Hand-lined pages. When the supervisor draws the lines and labels by hand
(for example on a newly written scene typed up outside ScriptE), the app
can't read which setups are lined, and the page usually lands in Needs
Filing. Right-click it ▸ File as lined page…, type the page number (add
"cont" for a second sheet of the same page, e.g. 5A cont), and tick the
setups lined on it. The list shows the slates from that day's facing
sheets; likely ones are pre-ticked from the handwriting, so check them
against the page. Then move the matching facing sheet to the same page
(right-click ▸ File as facing sheet…). To change the setups later:
right-click the lined page ▸ Set Lined Setups…

If a later day delivers a new copy of a page you filed by hand (same typed
text, more lines drawn on it), the app offers after the import to file it
in the same place, replacing the earlier copy (kept in History). It carries
over your setups, adds that day's slates for the same scene, and moves
their facing sheets. Check the setups against the page: a slate lined on
only one of two pages gets listed on both. Undo reverts all of it.

The library is saved after every change. Lined Binder is designed to keep
a copy of every imported PDF and every earlier version of a page (only
undoing an import removes that import's copies), and it keeps backups of
its index from before each of the last 10 imports. It is not a substitute
for your own backups: keep the original PDFs, and back up the library
folder.


5. EXPORT / PRINT
-----------------
Export… (⌘E) creates one PDF of the whole binder as facing/lined spreads.
Keep "Start with a cover page" on if you'll view it in Preview
(View > Two Pages).


6. IF SOMETHING GOES WRONG
--------------------------
Choose Help > Save Diagnostic Report… (called Report a Problem… in tester
copies), describe what happened (what you did, what you expected, what you
saw; page or slate numbers help), and click Create Report. A zip file
appears on your Desktop. Nothing is sent anywhere.

Lined Binder is free and unsupported, so there is no help desk to send it
to. If someone gave you this copy and offered to help, send them the zip;
otherwise keep it for your own records.

By default the report holds your description, the error log, and the
binder's structure (page numbers, slates, days, file names and the
script's title) but no script text. A screenshot of the window, the script
text and the original PDFs are added only if you tick them; the screenshot
shows whatever is on screen, which can include script pages. Only tick
those if your production allows sharing them, and review the zip before
sharing it with anyone.

If the app shows an error message, click "Report This Problem…" there.


7. UPDATING
-----------
Replace the old Lined Binder in Applications with the new one. Your
libraries live in their own folders and are not affected.


8. KNOWN LIMITATIONS
--------------------
- Works with digital lined scripts only. Tested with ScriptE paperwork
  from several shows and layouts. Other script supervisor apps or layouts
  may not file correctly: unrecognized pages go to "Needs Filing"
  (right-click to file them).
- Hand-lined and scanned paperwork isn't read. Every page goes to Needs
  Filing: right-click each one and file it as a facing sheet or lined page
  for its script page, typing the lined setups in. The app can't check
  those pages against each other, so it doesn't warn about them.
- Hand-drawn lines or labels on an otherwise digital page can't be read
  either; set the setups by hand (see Fixing Mistakes).
- Circled takes are drawn graphics and can't be searched.
- Requires a Mac with Apple Silicon and macOS 14.4 (Sonoma) or later.
- Lined Binder is free software (MIT license), provided as is, without
  warranty or support. See LICENSE.txt, Third-Party Notices.txt and the
  Licenses folder (full license texts).
