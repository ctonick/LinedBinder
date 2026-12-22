"""
Page classification and metadata extraction for script supervisor PDFs.

Everything format-specific lives in PROFILE below. The current patterns were
written against ScriptE output ("Script Facing Page" sheets plus lined pages).
When a new production's output arrives, run inspect_pdf.py on it first and
adjust PROFILE if pages are misclassified -- nothing else should need to change.

Text extraction uses pypdf, which runs entirely locally.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field, asdict
from typing import Optional

from pypdf import PdfReader

# iOS-generated PDFs trigger harmless xref warnings in pypdf; keep output clean.
logging.getLogger("pypdf").setLevel(logging.ERROR)

PROFILE = {
    # A page is a facing page if any of its first few lines match this.
    "facing_marker": re.compile(r"Script Facing Page", re.I),
    # "Page:  16 (1 of 2)"  -> script page 16, sheet 1 of 2
    "facing_page": re.compile(
        r"Page:\s*([0-9]+[A-Z]{0,3}(?:\s*-\s*[0-9]+[A-Z]{0,3})?)\s*\((\d+)\s*of\s*(\d+)\)",
        re.I),
    # (also accepts merged pages after a script revision: "Page: 38-39 (1 of 2)")
    "facing_date": re.compile(r"Date:\s*([0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4})"),
    "facing_day": re.compile(r"Shot on Day:\s*(.+)", re.I),
    "facing_supervisor": re.compile(r"Script Supervisor\s*\*\s*([^*]+?)\s*\*", re.I),
    # Facing sheet header "Scene: 28" (used when rows don't list scenes).
    "facing_scene_header": re.compile(r"^\s*Scene:\s*(\S+)", re.M),
    # A slate row: "17A 1 Scene(s): 17" -> slate 17A, scenes 17.
    # Takes may carry suffixes: 1c (complete), 1* , 1.1c (sub-take).
    "facing_slate_row": re.compile(
        r"^\s*(\S+)\s+\d+(?:\.\d+)?[a-z*]*\s*Scene\(s\):\s*([0-9A-Za-z ,]+)", re.M),
    # Simpler facing template (no "Scene(s):" or "Shot on Day" per row):
    # "28D 3 PU Sticks - mcu..." -> slate 28D. A take-only row ("2 A1 1:11",
    # "5.1 0:34") doesn't match: the slate needs a following take number
    # that isn't a timecode.
    "facing_slate_row_plain": re.compile(
        r"^\s*([A-Z]?\d+[A-Z]{0,5})\s+\d+(?:\.\d+)?[a-z*]*(?:\s*PU)?"
        r"(?:\s+(?!\d+:\d)|(?=[A-Z][a-z]|[A-Z]/[A-Z]|[A-Z]{3}))", re.M),
    # (descriptions may start with an abbreviation: "5 1S/C - med", "35 1H/H - full")
    # (newer pypdf drops the space before the description: "28 1Dolly - mcu.")
    # Day / unit, from report pages in the same file ("Day 1 - Main Unit")
    # or from the file name ("..._Day_1_Main_Unit.pdf").
    "file_day_unit": re.compile(r"\bDay\s+(\d+[A-Z]?)\s*-\s*([A-Za-z0-9 ]*?Units?)\b"),   # also "All Units"
    "filename_day_unit": re.compile(r"Day[ _-]?(\d+[A-Z]?)(?:[ _-]+([A-Za-z0-9]+(?:[ _-][A-Za-z0-9]+)*?[ _-]?Units?))?", re.I),
    # Non-binder pages (progress reports, editor logs): filed as reports.
    "report_titles": re.compile(
        r"^(DAILY PROGRESS REPORT|EDITOR LOG.*|.*REPORT|.*LOG)\s*(\((?:REVISED|REV[^)]*)\))?\s*$",
        re.I),
    # Facing sheet with no page number ("Page: (1 of 1)"): an extra scene that
    # isn't on a script page, e.g. "Scene: 200" establishing shots.
    "facing_unpaged": re.compile(r"Page:\s*\((\d+)\s*of\s*(\d+)\)", re.I),
    # Its lined page is just a heading: "200   ESTABLISHING SHOTS   200".
    # (text order varies: "200 ESTABLISHING SHOTS 200" or "200 200ESTABLISHING SHOTS")
    "extra_scene_page": re.compile(
        r"^\s*([A-Za-z]?\d+[A-Za-z]{0,3})\s+(?:(\S.*?)\s+\1|\1\s*(\S.*))\s*$"),
    # Lined pages in some templates end the label block with this line.
    "label_block_end": re.compile(r"^\s*Camera Color Key", re.I),
    "label_bare": re.compile(r"^[A-Z]?\d+[A-Z]{0,5}$"),   # 17A, A89, V12PLATE
    # Scene headings on lined pages. Handles "12 12INT. RAY'S HOUSE - DAY",
    # "17 EXT. GENE'S GARAGE - EVENING 17", "54 54OMITTED", "51 OMITTED 51".
    "scene_heading": re.compile(
        r"^\s*([A-Za-z]?\d+[A-Za-z]{0,3})\s*(?:\1)?\s*"
        r"((?:INT\.?/EXT|EXT\.?/INT|INT|EXT|I/E|E/I)\b.*|OMITTED\b.*)$"),
    # Lined page: the first non-empty line is the page number, optionally
    # followed by "(cont)" or "(dup)" for overflow sheets of the same page.
    "lined_page_number": re.compile(
        r"^\s*([0-9]+[A-Z]{0,3}(?:\s*-\s*[0-9]+[A-Z]{0,3})?)\.?\s*"
        r"(?:\(\s*(con|dup)[^)]*\)?)?\s*(?:…|\.\.\.)?\s*$",   # also "72 (cont)…"
        re.I),
    # How many leading lines to search for the identifying header.
    "header_lines": 4,
    # Lined-page setup labels as pypdf reads them: "17AA-" = slate 17A, camera A.
    # Only lines made up entirely of such tokens are used.
    # Slates may have a letter prefix (A70, R137 for retakes).
    "label_line": re.compile(r"(?:\s*[A-Z]?\d+[A-Z]+-[a-z]*)+\s*"),
    "label_token": re.compile(r"([A-Z]?\d+[A-Z]*?)([A-Z])-"),
    # Some exports split a label across two lines: "220A" then "A-".
    "label_slate_only": re.compile(r"^\s*([A-Z]?\d+[A-Z]{0,3})\s*$"),
    "label_cam_only": re.compile(r"^\s*([A-Z])-(.*)$"),
}

DAY_NUM = re.compile(r"(\d+)")
# A script title line naming a revision color: "MY FILM - GOLDENROD", "... - SALMON REVISION"
_REV_TITLE = re.compile(r"\s-\s.*\b(WHITE|BLUE|PINK|YELLOW|GREEN|GOLDENROD|BUFF|SALMON|"
                        r"CHERRY|TAN|GRAY|GREY|IVORY)\b", re.I)
# Shot-size notes some templates print under a label: 2S, T2S, M2S, MF2S, W3S.
# Only ignored when drawn at a different size from the labels (2S can be a slate).
_SHOT_NOTE = re.compile(r"^[A-Z]{0,3}[2-9]S$")
# A slate wrapped onto two lines in a narrow Slate column: "V12PLAT" / "E" / "1Sticks..."
# (second form: a name-only slate such as "VONARR" / "A" for a VO placeholder;
# third: a hyphenated name, "WT-ROO" / "M" / "1Scene(s): 12")
_WRAPPED_SLATE = re.compile(
    r"^(\s*[A-Z]?\d+[A-Z]{2,}|\s*[A-Z]{5,}|\s*[A-Z]{1,4}-[A-Z0-9]{2,})\n([A-Z]{1,3})\n(?=\d)", re.M)


@dataclass
class PageInfo:
    source_index: int                 # 0-based page index in the source PDF
    kind: str                         # "facing" | "lined" | "unknown"
    script_page: Optional[str] = None
    sheet_index: Optional[int] = None
    sheet_count: Optional[int] = None
    title: Optional[str] = None       # e.g. "MY FILM - BUFF REVISION"
    date: Optional[str] = None
    shoot_day: Optional[str] = None   # earliest day on the sheet
    shoot_days: list = field(default_factory=list)  # all days on the sheet
    slate_days: dict = field(default_factory=dict)  # slate -> shoot day
    overflow: Optional[str] = None    # lined: "cont" / "dup" overflow sheet
    unit: Optional[str] = None        # e.g. "Main Unit" (from file context)
    day_source: Optional[str] = None  # "sheet" | "file" | None
    report_type: Optional[str] = None # report pages: e.g. "DAILY PROGRESS REPORT"
    revised: bool = False             # report marked "(REVISED)"
    extra: bool = False               # extra scene with no script page (filed as "SC n")
    supervisor: Optional[str] = None
    slates: list = field(default_factory=list)   # facing: slates listed on the sheet
    scenes: list = field(default_factory=list)   # facing: scenes listed on the sheet
    labels: list = field(default_factory=list)   # lined: slates whose lines appear
    text: str = ""
    warnings: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _lines(text: str):
    return [ln for ln in text.splitlines() if ln.strip()]


def page_sort_key(p: Optional[str]):
    """Natural order for script page numbers: 16 < 16A < 16B < 17."""
    if not p:
        return (10**9, "")
    m = re.match(r"(\d+)(.*)", p)
    if not m:
        return (10**9, p)
    return (int(m.group(1)), m.group(2).upper())


def slate_sort_key(slate: Optional[str]):
    """16 < 16A < 16Z < 16AA < A16 < A16A < B16 < 17 (script order: a scene
    lettered in front, A16, follows scene 16 and its setups, as the script
    supervisor's sheets order them)."""
    if not slate:
        return (10**9, 0, 0, "")
    u = slate.upper()
    m = re.match(r"(\d+)([A-Z]*)(.*)", u)
    if m:
        return (int(m.group(1)), 0, len(m.group(2)), m.group(2) + m.group(3))
    m = re.match(r"([A-Z]{1,2})(\d+)([A-Z]*)$", u)
    if m:
        return (int(m.group(2)), 1, len(m.group(1)), m.group(1) + m.group(3))
    return (10**9, 0, 0, slate)


def page_range(p: Optional[str]):
    """'38-39' -> (38, 39); '38A' -> (38, 38); None if not a page number."""
    if not p:
        return None
    nums = [int(x) for x in re.findall(r"\d+", p)]
    if not nums:
        return None
    return (nums[0], nums[-1]) if "-" in p else (nums[0], nums[0])


def day_sort_key(day: Optional[str]):
    if not day:
        return (10**9, "")
    m = DAY_NUM.search(day)
    return (int(m.group(1)) if m else 10**9, day)


def parse_page(text: str, index: int, fragments=None) -> PageInfo:
    info = _parse_page(text, index, fragments)
    if info.kind == "lined" and not info.extra and not info.labels:
        # A numbered page that is only an extra scene's heading
        # ("127" / title / "200 ESTABLISHING SHOTS"): nothing on it gets lined.
        body = [l for l in text.splitlines()[2:] if l.strip()]
        if (len(body) == 1 and PROFILE["extra_scene_page"].match(body[0])
                and not PROFILE["scene_heading"].match(body[0])):
            info.extra = True
    return info


def _parse_page(text: str, index: int, fragments=None) -> PageInfo:
    lines = _lines(text)
    head = lines[: PROFILE["header_lines"]]
    info = PageInfo(source_index=index, kind="unknown", text=text)

    if any(PROFILE["facing_marker"].search(ln) for ln in head):
        info.kind = "facing"
        if len(lines) > 1:
            info.title = lines[1].strip()
        m = PROFILE["facing_page"].search(text)
        if m:
            info.script_page = re.sub(r"\s+", "", m.group(1)).upper()
            info.sheet_index, info.sheet_count = int(m.group(2)), int(m.group(3))
        elif (mu := PROFILE["facing_unpaged"].search(text)) and \
                (ms := PROFILE["facing_scene_header"].search(text)):
            info.script_page = f"SC {ms.group(1).upper()}"
            info.sheet_index, info.sheet_count = int(mu.group(1)), int(mu.group(2))
            info.extra = True
        else:
            info.warnings.append("No 'Page: N (x of y)' header found")
        if (m := PROFILE["facing_date"].search(text)):
            info.date = m.group(1)
        days = []
        for m in PROFILE["facing_day"].finditer(text):
            d = m.group(1).strip()
            if d not in days:
                days.append(d)
        info.shoot_days = sorted(days, key=day_sort_key)
        info.shoot_day = info.shoot_days[0] if days else None

        if (m := PROFILE["facing_supervisor"].search(text)):
            info.supervisor = m.group(1).strip()
        seen = set()
        text = _WRAPPED_SLATE.sub(r"\1\2\n", text)
        rows = list(PROFILE["facing_slate_row"].finditer(text))
        for n, m in enumerate(rows):
            slate = m.group(1).upper()
            if slate not in seen:
                seen.add(slate)
                info.slates.append(slate)
            # The "Shot on Day" line belonging to this slate row sits between
            # this row and the next one.
            end = rows[n + 1].start() if n + 1 < len(rows) else len(text)
            dm = PROFILE["facing_day"].search(text, m.end(), end)
            if dm:
                info.slate_days[slate] = dm.group(1).strip()
            for sc in re.split(r"[,\s]+", m.group(2).strip()):
                if sc and sc.upper() not in info.scenes:
                    info.scenes.append(sc.upper())
        if not info.slates:
            for m in PROFILE["facing_slate_row_plain"].finditer(text):
                slate = m.group(1).upper()
                if slate not in seen:
                    seen.add(slate)
                    info.slates.append(slate)
        if not info.scenes:
            m = PROFILE["facing_scene_header"].search(text)
            if m:
                info.scenes.append(m.group(1).upper())
            # The header names one scene, but a sheet can hold slates from
            # several. Add the scene implied by each slate's name (36A -> 36,
            # A89 -> 89A, B1A -> 1B), for scene search only.
            for sl in info.slates:
                sc = scene_from_slate(sl)
                if sc and sc not in info.scenes:
                    info.scenes.append(sc)
        if days:
            info.day_source = "sheet"
        if not info.slates:
            info.warnings.append("No slate rows found")
        return info

    head4 = lines[:4]
    # (a report's "1 of 1" page count isn't an extra scene's number: "EDITOR REPORT")
    if (head4 and not any(PROFILE["lined_page_number"].match(l) for l in head4)
            and not PROFILE["report_titles"].match(head4[0].strip())):
        for ln in head4:
            m = PROFILE["extra_scene_page"].match(ln)
            if m and not PROFILE["scene_heading"].match(ln):
                # Extra scene page with no page number ("200 ESTABLISHING SHOTS").
                info.kind = "lined"
                info.script_page = f"SC {m.group(1).upper()}"
                info.extra = True
                info.title = next((l.strip() for l in lines if l is not ln), None)
                return info

    if lines and (m := PROFILE["lined_page_number"].match(lines[0])):
        info.kind = "lined"
        info.script_page = re.sub(r"\s+", "", m.group(1)).upper()
        # "(cont)", or "(con…" when the template truncates it
        info.overflow = ({"con": "cont"}.get(m.group(2).lower(), m.group(2).lower())
                         if m.group(2) else None)
        if len(lines) > 1:
            info.title = lines[1].strip()
            # Some templates print the title at the foot of the page instead
            # ("MY FILM - GREEN" as the last line).
            if not _REV_TITLE.search(info.title):
                info.title = next((ln.strip() for ln in reversed(lines[-3:])
                                   if _REV_TITLE.search(ln)), info.title)
        labels = []

        def add(sl):
            if sl not in labels:
                labels.append(sl)

        # Template with a "Camera Color Key" line: labels are the bare tokens
        # before it, sometimes repeated without spaces ("28C28C28C").
        block_end = next((k for k, ln in enumerate(lines)
                          if PROFILE["label_block_end"].match(ln)), None)
        if block_end is not None and fragments:
            # Read labels as the separate text pieces the PDF stores. Text
            # extraction can run neighboring labels together ("79B79C79C"),
            # depending on the pypdf version; the pieces are always separate.
            # fragments: (text, drawn size) pairs (plain strings also accepted)
            frs = [(f, 0.0) if isinstance(f, str) else f for f in fragments]
            frs = [(t.strip(), sz) for t, sz in frs if t.strip()]
            pieces = [t for t, _sz in frs]
            sizes = [sz for _t, sz in frs]
            end = next((k for k, f in enumerate(pieces) if PROFILE["label_block_end"].match(f)),
                       None)
            if end is not None:
                title = lines[1].strip() if len(lines) > 1 else None
                start = pieces.index(title) + 1 if title in pieces[:end] else min(2, end)
                # A take-specific label ("47C:2" = only take 2 continues here)
                # arrives as "47C", ":", "2": rejoin it and count it as 47C.
                block = pieces[start:end]
                bsizes = sizes[start:end]
                # The page's label sizes: those of label-like pieces with a
                # letter in them. Longer labels can be drawn smaller to fit
                # ("60A" at 9 pt, "A60A" at 8 pt on one page), so every such
                # size counts. A bare number drawn at none of them (e.g. a
                # larger take mark next to a label) isn't a setup label.
                label_sizes = {z for t, z in zip(block, bsizes)
                               if z and PROFILE["label_bare"].match(t.upper())
                               and not t.isdigit() and not _SHOT_NOTE.match(t.upper())}
                k = 0
                while k < len(block):
                    f = block[k]
                    # Anything drawn at another size isn't a setup label: a
                    # larger take mark ("5"), or a smaller shot note under the
                    # label ("T2S", "M2S" = two-shots).
                    if (label_sizes and bsizes[k]
                            and all(abs(bsizes[k] - z) > 0.5 for z in label_sizes)
                            and (f.isdigit() or _SHOT_NOTE.match(f))):
                        k += 1
                        continue
                    if (k + 2 < len(block) and block[k + 1] == ":"
                            and block[k + 2].isdigit()):
                        f, k = f + ":" + block[k + 2], k + 3
                    else:
                        k += 1
                    for tok in f.split():
                        tok = _unrepeat(tok.upper().split(":")[0])
                        if PROFILE["label_bare"].match(tok):
                            add(tok)
                info.labels = labels
                return info
        if block_end is not None:
            for ln in lines[2:block_end]:
                for tok in ln.split():
                    tok = _unrepeat(tok.upper())
                    if PROFILE["label_bare"].match(tok):
                        add(tok)
            info.labels = labels
            return info

        pending = None  # a bare slate waiting for its "A-" line
        for ln in lines[2:]:
            cam = PROFILE["label_cam_only"].match(ln)
            if pending and cam:
                add(pending)
                pending = None
                rest = cam.group(2)
                if rest and PROFILE["label_line"].fullmatch(rest):
                    for slate, _c in PROFILE["label_token"].findall(rest):
                        add(slate)
                continue
            bare = PROFILE["label_slate_only"].match(ln)
            if bare:
                pending = bare.group(1)
                continue
            pending = None
            if PROFILE["label_line"].fullmatch(ln):
                for slate, _cam in PROFILE["label_token"].findall(ln):
                    add(slate)
        info.labels = labels
        return info

    if lines and (mr := PROFILE["report_titles"].match(lines[0].strip())):
        info.kind = "report"
        info.report_type = mr.group(1).strip().upper()
        info.revised = bool(mr.group(2))
        if len(lines) > 1:
            info.title = lines[1].strip()
        if (m := PROFILE["file_day_unit"].search(text)):
            info.shoot_day, info.unit = f"Day {m.group(1)}", m.group(2).strip()
            info.shoot_days = [info.shoot_day]
        return info

    info.warnings.append("Could not classify page; needs manual filing")
    return info


def scene_headings(text: str):
    """[(scene, heading, omitted)] in page order, from a lined page's text."""
    out = []
    for ln in text.splitlines():
        m = PROFILE["scene_heading"].match(ln)
        if not m:
            continue
        sc = m.group(1).upper()
        head = re.sub(r"\s+" + re.escape(m.group(1)) + r"\s*$", "", m.group(2)).strip()
        out.append((sc, head, head.upper().startswith("OMITTED")))
    return out


_CUE = re.compile(r"^(\s+)([A-Z][A-Z0-9 .'\-&]{1,34}?)\s*((?:\([^)]*\)\s*)*)$")
_NOT_CHARACTERS = {"CUT TO", "FADE IN", "FADE OUT", "FADE TO BLACK", "CONTINUED", "THE END",
                   "MORE", "BACK TO SCENE", "SMASH CUT", "MATCH CUT", "DISSOLVE TO",
                   "INTERCUT", "LATER", "CONTINUOUS", "SUPER", "TITLE", "OMITTED"}


def character_cues(text: str):
    """Speaking characters on a lined page: indented ALL-CAPS cue lines like
    '           RAY (V.O.)' or ' GENE (1)'. Returns names without
    extensions ('RAY')."""
    out = []
    for ln in text.splitlines():
        m = _CUE.match(ln)
        if not m or len(m.group(1)) < 1:
            continue
        name = " ".join(m.group(2).replace("’", "'").split()).strip(" .-")
        if (not name or name in _NOT_CHARACTERS or name.endswith(":")
                or PROFILE["scene_heading"].match(ln) or any(c.isdigit() for c in name)
                or len(name) < 2):
            continue
        out.append(name)
    return out


def split_heading(heading: str):
    """'INT. ROD'S HOUSE / BATHROOM - EVENING' -> ('INT', "ROD'S HOUSE / BATHROOM", 'EVENING')."""
    h = " ".join(heading.replace("—", " - ").replace("–", " - ").split())
    m = re.match(r"^(INT\.?/EXT|EXT\.?/INT|I/E|E/I|INT|EXT)\.?\s*(.*)$", h, re.I)
    if not m:
        return "", h, ""
    ie = m.group(1).upper().replace(".", "")
    rest = m.group(2)
    loc, _, tod = rest.rpartition(" - ")
    if not loc:
        # tolerate missing spaces around the dash: "KITCHEN- DUSK", "KITCHEN -DUSK"
        m2 = re.match(r"^(.*?)\s*-\s*(DAY|NIGHT|DUSK|DAWN|MORNING|EVENING|AFTERNOON|"
                      r"SUNSET|SUNRISE|LATER|CONTINUOUS|SAME|MOMENTS LATER|MAGIC HOUR)"
                      r"(\b.*)?$", rest, re.I)
        if m2:
            loc, tod = m2.group(1), (m2.group(2) + (m2.group(3) or "")).strip()
        else:
            loc, tod = rest, ""
    return ie, loc.strip(" -"), tod.strip()


def norm_place(s: str):
    """For matching locations: case, apostrophes and punctuation ignored."""
    s = s.upper().replace("’", "'").replace("'", "")
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", s).split())


def scene_sort_key(scene: Optional[str]):
    """1 < 1A < 1B < 2 ... and 'A89'-style prefixes sort with 89."""
    if not scene:
        return (10**9, 0, "")
    m = re.match(r"^([A-Z]?)(\d+)([A-Z]*)$", scene.upper())
    if not m:
        return (10**9, 0, scene)
    return (int(m.group(2)), len(m.group(3)) + len(m.group(1)), m.group(3) + m.group(1))


def scene_from_slate(slate: str) -> Optional[str]:
    """Common slating convention: optional letter prefix is the scene's letter
    suffix, trailing letters are setups. 36A -> 36, A89A -> 89A, B1 -> 1B."""
    m = re.match(r"^([A-Z]?)(\d+)[A-Z]*$", slate.upper())
    if not m:
        return None
    return m.group(2) + m.group(1)


def _unrepeat(tok: str) -> str:
    """'C56C56C56' -> 'C56'; returns tok unchanged if it isn't a repetition.
    Units shorter than 2 characters are not considered, so slate 66 stays 66."""
    n = len(tok)
    for size in range(2, n // 2 + 1):
        if n % size == 0 and tok[:size] * (n // size) == tok:
            return tok[:size]
    return tok


def file_context(path: str, infos) -> tuple[Optional[str], Optional[str], str]:
    """Shoot day and unit for a delivery: from report pages, else the file name."""
    m = PROFILE["filename_day_unit"].search(os.path.basename(path))
    f_unit = (m.group(2).replace("_", " ").strip(" -") if m and m.group(2) else None)
    reps = [i for i in infos if i.kind == "report" and i.shoot_day]
    # A delivery can open with an "All Units" report; the script pages belong
    # to one unit, so prefer the report matching the file name's unit, then
    # any single-unit report.
    single = lambda u: bool(u) and not u.lower().startswith("all")
    for pick in ([i for i in reps if single(f_unit) and (i.unit or "").lower() == f_unit.lower()],
                 [i for i in reps if not (i.unit or "").lower().startswith("all")],
                 reps):
        if pick:
            return pick[0].shoot_day, pick[0].unit, "report page"
    if m:
        return f"Day {m.group(1)}", f_unit, "file name"
    return None, None, "not found"


def parse_pdf(path: str) -> list[PageInfo]:
    reader = PdfReader(path)
    out = []
    for i, page in enumerate(reader.pages):
        pieces = []

        def _piece(t, cm, tm, fd, fs):
            try:
                size = round(abs(float(tm[0])) * float(fs or 1), 1)
            except (TypeError, ValueError, IndexError):
                size = 0.0
            pieces.append((t, size))
        try:
            text = page.extract_text(visitor_text=_piece) or ""
        except Exception as exc:  # damaged page; keep it, flag it
            text = ""
            pi = PageInfo(source_index=i, kind="unknown")
            pi.warnings.append(f"Text extraction failed: {exc}")
            out.append(pi)
            continue
        if not text.strip():
            pi = PageInfo(source_index=i, kind="unknown")
            pi.warnings.append("No text layer (scanned/flattened?)")
            out.append(pi)
            continue
        out.append(parse_page(text, i, pieces))
    day, unit, _src = file_context(path, out)
    # One delivery can hold several units, each section opening with its own
    # reports (Main Unit's reports and pages, then Splinter Unit's...): script
    # pages take the unit of the last single-unit report before them.
    section = None
    for info in out:
        if info.kind == "report" and info.unit and not info.unit.lower().startswith("all"):
            section = info.unit
        elif info.kind in ("facing", "lined") and section and not info.unit:
            info.unit = section
    for info in out:
        if info.kind == "facing" and not info.shoot_days and day:
            # Sheet carries no "Shot on Day": take the delivery's day. The
            # library keeps an earlier known day for slates it already has.
            info.shoot_day, info.shoot_days = day, [day]
            info.slate_days = {s: day for s in info.slates}
            info.day_source = "file"
        if info.kind in ("facing", "lined", "report") and not info.unit:
            info.unit = unit
        if info.kind == "facing" and not info.shoot_days:
            info.warnings.append("No shoot day on the sheet or in the file")
    return out
