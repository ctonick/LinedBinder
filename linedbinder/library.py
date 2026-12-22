"""
The binder library: a folder on local disk containing

    library.json        index of every page ever imported (nothing is deleted)
    library.json.bak    previous index, written before each save
    backups/            copies of the index from before each of the last 10 imports
    library.lock        who has the library open (warns before two people share it)
    sources/            byte-for-byte copies of every imported PDF
    pages/              one single-page PDF per imported page

Binding rules (mirroring the physical binder):
  * Lined pages: a script page may have more than one lined sheet (ScriptE adds
    "(cont)" / "(dup)" overflow sheets when the lines don't fit). When a newer
    import contains any lined sheet for a page, it replaces all of that page's
    older lined sheets; the old ones are kept as "superseded" and can be restored.
  * Facing sheets accumulate per script page. A newer facing sheet replaces an
    older one only when every slate on the older sheet appears on the newer
    import's sheets for that page (a re-issue, a revised send, or a wrap set).
    Partial overlaps are kept and flagged. Replaced sheets are kept (superseded).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import shutil
import socket
import getpass
import copy
import glob
import re
import uuid
from typing import Optional

from pypdf import PdfReader, PdfWriter

from .parser import (parse_pdf, page_sort_key, day_sort_key, slate_sort_key, page_range,
                     scene_headings, scene_sort_key, character_cues, split_heading,
                     norm_place, PROFILE)

SCHEMA_VERSION = 1
# Bump when the parser reads line labels differently, so labels stored by an
# older version are re-read from the stored pages (Library.reread_labels).
LABEL_READER = 3   # 2 = v0.9.18: ignore bare numbers drawn at a different size
                   # 3 = v0.9.39: labels drawn smaller to fit (A60A) no longer hide bare ones (59)
REPORT_READER = 4  # 2 = v0.9.25: "Day 15 - All Units" headers
                   # 3 = v0.9.26: script pages never take the "All Units" unit
                   # 4 = v0.9.35: units per section of a multi-unit delivery;
                   #     roll ranges ("B47-B49") count every roll in them


# Script revision colors (US industry order): White (the original draft), then
# Blue, Pink, Yellow, Green, Goldenrod, Buff, Salmon, Cherry, and on longer
# shows Tan, Gray, Ivory. Then the cycle repeats as the second round: Double
# White (some shows skip it), Double Blue / 2nd Blue, ... then a third round.
# Productions that skip colors still sort correctly: only the order matters.
REVISION_CYCLE = ["WHITE", "BLUE", "PINK", "YELLOW", "GREEN", "GOLDENROD", "BUFF",
                  "SALMON", "CHERRY", "TAN", "GRAY", "IVORY"]
_COLOR_ALIASES = {"GREY": "GRAY"}
_ROUND_WORDS = {"DOUBLE": 2, "2ND": 2, "SECOND": 2, "TRIPLE": 3, "3RD": 3, "THIRD": 3,
                "4TH": 4, "FOURTH": 4, "5TH": 5, "FIFTH": 5}


def _parse_revision(text):
    """'GOLDENROD' -> (1, 'GOLDENROD'); 'DOUBLE BLUE' / '2ND BLUE' / 'BLUE 2'
    -> (2, 'BLUE'); 'WHITE' -> (1, 'WHITE'); None if not a revision color."""
    t = " ".join(text.strip().upper().replace("-", " ").split())
    # "SALMON REVISION", "CHERRY SCRIPT", "OFFICIAL WHITE", "FULL BLUE DRAFT"
    for suffix in (" REVISION", " REVISIONS", " REV", " PAGES", " SCRIPT", " DRAFT"):
        if t.endswith(suffix):
            t = t[: -len(suffix)]
    for prefix in ("OFFICIAL ", "FULL ", "PRODUCTION ", "SHOOTING "):
        if t.startswith(prefix):
            t = t[len(prefix):]
    words = t.split()
    rnd = 1
    if words and words[0] in _ROUND_WORDS:
        rnd, words = _ROUND_WORDS[words[0]], words[1:]
    elif len(words) == 2 and words[1].isdigit():
        rnd, words = int(words[1]), words[:1]
    color = " ".join(words)
    color = _COLOR_ALIASES.get(color, color)
    if color not in REVISION_CYCLE:
        return None
    return (rnd, color)


def revision_of(title):
    """'MY FILM - GOLDENROD' -> 'GOLDENROD'; None if no recognized color."""
    if not title:
        return None
    tail = title.rsplit(" - ", 1)[-1].strip().upper()
    return tail if _parse_revision(tail) else None


def show_of(title):
    """'MY FILM - GOLDENROD' -> 'MY FILM' (the title without its revision color)."""
    if not title:
        return None
    if " - " in title and revision_of(title):
        return title.rsplit(" - ", 1)[0].strip()
    return title.strip()


def revision_rank(rev):
    """White < Blue < … < Cherry < Tan < Gray < Ivory < Double White < Double Blue …"""
    parsed = _parse_revision(rev) if rev else None
    if not parsed:
        return -1
    rnd, color = parsed
    return (rnd - 1) * len(REVISION_CYCLE) + REVISION_CYCLE.index(color)


class NewerLibraryError(ValueError):
    """The library was saved by a newer, incompatible version of the app."""


def _script_text_similarity(a: str, b: str) -> float:
    """How alike two lined pages' script text is (0..1), ignoring line labels,
    notes and blank lines: lines of 25+ characters are the script itself."""
    import difflib
    def body(t):
        return [" ".join(l.split()) for l in t.splitlines() if len(l.strip()) >= 25]
    A, B = body(a), body(b)
    if not A or not B:
        return 1.0
    return difflib.SequenceMatcher(None, A, B, autojunk=False).ratio()


def _clean_labels(labels):
    out = []
    for l in labels:
        l = str(l).strip().upper()
        if l and l not in out:
            out.append(l)
    return out


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


class ImportReport:
    def __init__(self, filename: str):
        self.filename = filename
        self.skipped_duplicate = False
        self.added = []        # (kind, script_page, detail)
        self.superseded = []   # (kind, script_page, detail)
        self.warnings = []     # strings
        self.pages = 0

    def summary(self) -> str:
        if self.skipped_duplicate:
            return f"{self.filename}: already imported (identical file), skipped."
        out = [f"{self.filename}: {self.pages} page(s) filed."]
        for kind, p, d in self.added:
            out.append(f"  + {kind:6} p.{p or '-':<5} {d}")
        for kind, p, d in self.superseded:
            out.append(f"  ~ replaced {kind} p.{p}: {d}")
        for w in self.warnings:
            out.append(f"  ! {w}")
        return "\n".join(out)


class Library:
    UNDO_LIMIT = 50
    _UNDO_FIELDS = ("status", "script_page", "kind", "superseded_by",
                    "manually_filed", "filed_from", "conformed", "superseded_reason",
                    "prev_pagination", "labels", "labels_manual", "overflow")

    def __init__(self, root: str, readonly: bool = False):
        self.undo_stack = []        # this session only: [(label, snapshot)]
        self.readonly = readonly
        self.root = os.path.abspath(root)
        self.index_path = os.path.join(self.root, "library.json")
        if readonly:
            # View-only: never create, repair, lock or write anything here.
            self.recovered_from_backup = None
            # mtime first: a save landing during the read then shows up as a
            # change on the next check instead of being missed
            self._loaded_mtime = self.index_mtime()
            self.data = self._load_for_viewing()
            return
        os.makedirs(os.path.join(self.root, "pages"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "sources"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "backups"), exist_ok=True)
        self.recovered_from_backup = None
        if os.path.exists(self.index_path):
            try:
                self.data = self._load(self.index_path)
            except NewerLibraryError:
                raise              # never "repair" a newer library with an older backup
            except (ValueError, OSError):
                self.data = self._recover()
        else:
            self.data = {"schema": SCHEMA_VERSION, "created": _now(),
                         "label_reader": LABEL_READER,
                         "imports": [], "items": []}
            self.save()

    # ------------------------------------------------------------ persistence
    @staticmethod
    def _load(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "items" not in data or "imports" not in data:
            raise ValueError("not a library index")
        if data.get("schema", 1) > SCHEMA_VERSION:
            raise NewerLibraryError(
                f"This library was written by Lined Binder {data.get('app_version', 'a newer version')}, "
                "which is newer than this copy. Update Lined Binder to open it.")
        return data

    def _load_for_viewing(self, attempts=6, delay=0.25):
        """Read the index without writing. On shared storage a read can land
        mid-save; retry briefly, then fall back to the newest backup (in memory)."""
        import time
        if not os.path.exists(self.index_path):
            raise FileNotFoundError("This folder isn't a Lined Binder library (no library.json).")
        last = None
        for _ in range(attempts):
            try:
                return self._load(self.index_path)
            except NewerLibraryError:
                raise
            except (ValueError, OSError) as exc:
                last = exc
                time.sleep(delay)
        candidates = [self.index_path + ".bak"] + sorted(
            glob.glob(os.path.join(self.root, "backups", "library-*.json")), reverse=True)
        for c in candidates:
            try:
                data = self._load(c)
                self.recovered_from_backup = os.path.basename(c)
                return data
            except (ValueError, OSError):
                continue
        raise ValueError(f"Couldn't read the library index: {last}")

    def index_mtime(self):
        try:
            return os.stat(self.index_path).st_mtime_ns
        except OSError:
            return None

    def changed_on_disk(self):
        m = self.index_mtime()
        return m is not None and m != getattr(self, "_loaded_mtime", None)

    def apply_snapshot(self, data, mtime):
        """View-only: adopt an index read in the background. Returns new imports."""
        before = {i["sha256"] for i in self.data["imports"]}
        self.data = data
        self._loaded_mtime = mtime
        return [i for i in data["imports"] if i["sha256"] not in before]

    def reload(self):
        """View-only: pick up changes saved by the person managing the binder.
        Returns the imports that are new since the last load."""
        before = {i["sha256"] for i in self.data["imports"]}
        mtime = self.index_mtime()
        self.data = self._load_for_viewing()
        self._loaded_mtime = mtime
        return [i for i in self.data["imports"] if i["sha256"] not in before]

    def _check_writable(self):
        if self.readonly:
            raise PermissionError("This binder is open in view-only mode.")

    def _recover(self):
        """library.json is unreadable: keep it aside, load the newest good backup."""
        damaged = self.index_path + ".damaged-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(self.index_path, damaged)
        candidates = [self.index_path + ".bak"] + sorted(
            glob.glob(os.path.join(self.root, "backups", "library-*.json")), reverse=True)
        for c in candidates:
            if os.path.exists(c):
                try:
                    data = self._load(c)
                except (ValueError, OSError):
                    continue
                self.recovered_from_backup = os.path.basename(c)
                self.data = data
                self.save()
                return data
        raise ValueError(f"library.json is damaged and no usable backup was found "
                         f"(damaged copy kept as {os.path.basename(damaged)})")

    def _rolling_backup(self, keep=10):
        if not os.path.exists(self.index_path):
            return
        name = "library-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json"
        shutil.copy2(self.index_path, os.path.join(self.root, "backups", name))
        old = sorted(glob.glob(os.path.join(self.root, "backups", "library-*.json")))
        for f in old[:-keep]:
            try:
                os.remove(f)
            except OSError:
                pass

    # ------------------------------------------------------------------ lock
    @property
    def lock_path(self):
        return os.path.join(self.root, "library.lock")

    @staticmethod
    def _me():
        return {"host": socket.gethostname(), "user": getpass.getuser(), "pid": os.getpid()}

    def lock_holder(self):
        """Who else has this library open, or None. A lock left by a crashed
        session on this Mac is ignored."""
        try:
            with open(self.lock_path, "r", encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            return None
        me = self._me()
        if info.get("host") == me["host"]:
            if info.get("pid") == me["pid"]:
                return None
            try:
                os.kill(int(info.get("pid", 0)), 0)      # still running?
            except (OSError, ValueError):
                return None                              # stale lock
        return info

    def take_lock(self):
        if self.readonly:
            return
        info = dict(self._me(), since=_now())
        with open(self.lock_path, "w", encoding="utf-8") as f:
            json.dump(info, f)

    def release_lock(self):
        if self.readonly:
            return
        try:
            with open(self.lock_path, "r", encoding="utf-8") as f:
                info = json.load(f)
            if info.get("host") == self._me()["host"] and info.get("pid") == os.getpid():
                os.remove(self.lock_path)
        except (OSError, ValueError):
            pass

    def save(self):
        if self.readonly:
            return
        self.data["schema"] = SCHEMA_VERSION
        try:
            from . import __version__
            self.data["app_version"] = __version__
        except ImportError:
            pass
        tmp = self.index_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())      # on disk before it replaces the index
        if os.path.exists(self.index_path):
            shutil.copy2(self.index_path, self.index_path + ".bak")
        os.replace(tmp, self.index_path)

    def page_path(self, item) -> str:
        return os.path.join(self.root, item["file"])

    # ---------------------------------------------------------------- queries
    @property
    def items(self):
        return self.data["items"]

    def item(self, item_id: str):
        for it in self.items:
            if it["id"] == item_id:
                return it
        raise KeyError(item_id)

    def active(self, kind: Optional[str] = None):
        return [it for it in self.items
                if it["status"] == "active" and (kind is None or it["kind"] == kind)]

    def script_pages(self) -> list[str]:
        pages = {it["script_page"] for it in self.active()
                 if it["kind"] in ("lined", "facing") and it["script_page"]}
        return sorted(pages, key=page_sort_key)

    def lined_sheets(self, page: str):
        """All active lined sheets for a page: main sheet first, then overflow."""
        f = [it for it in self.active("lined") if it["script_page"] == page]
        return sorted(f, key=lambda it: (bool(it.get("prev_pagination")),
                                         it.get("overflow") is not None,
                                         -it["import_seq"] if it.get("prev_pagination") else it["import_seq"],
                                         it["source_index"]))

    def lined_for(self, page: str):
        sheets = self.lined_sheets(page)
        return sheets[0] if sheets else None

    def scene_index(self):
        """
        [(scene, first_page, heading, omitted)] in scene order, for navigating
        by scene. A scene's page is the first page whose script text has its
        heading. Scenes known only from facing sheets (heading page never
        delivered) fall back to the first page with their coverage, heading "".
        """
        first = {}
        for it in self.active("lined"):
            if it.get("prev_pagination"):
                continue                      # earlier version of a revised page
            for sc, head, omitted in scene_headings(it.get("text", "")):
                cur = first.get(sc)
                if cur is None or page_sort_key(it["script_page"]) < page_sort_key(cur[0]):
                    first[sc] = (it["script_page"], head, omitted)
        for it in self.active("facing"):
            for sc in it.get("scenes", []):
                if sc not in first:
                    first[sc] = (it["script_page"], "", False)
                elif not first[sc][1] and page_sort_key(it["script_page"]) < page_sort_key(first[sc][0]):
                    first[sc] = (it["script_page"], "", False)
        return [(sc, pg, head, om) for sc, (pg, head, om)
                in sorted(first.items(), key=lambda kv: scene_sort_key(kv[0]))]

    # ------------------------------------------------------ script revisions
    def revisions(self):
        """Revision colors present on active lined pages, oldest first."""
        revs = {revision_of(it.get("title")) for it in self.active("lined")}
        return sorted((r for r in revs if r), key=revision_rank)

    def plan_conform(self):
        """
        After a script revision re-paginates the script, the script supervisor
        re-lines shot scenes onto the new-color pages. Plan:
          * retire each older-color lined sheet whose every setup line now
            appears on a newest-color page;
          * move each facing sheet whose setups no longer appear on its page's
            remaining lined sheets to the newest-color page where the first of
            its setups now starts.
        Returns (newest_revision, [retire items], [(facing item, target page)],
        [older pages left as they are, with the setups still missing]).
        """
        revs = self.revisions()
        if len(revs) < 2:
            return (revs[-1] if revs else None), [], [], []
        newest, first, new_scenes = self._newest_coverage()
        retire, kept = [], []
        for it in self.active("lined"):
            rev = revision_of(it.get("title"))
            if rev is None or revision_rank(rev) >= revision_rank(newest):
                continue
            if not it.get("labels"):
                continue
            missing = self._not_yet_covered(it, first, new_scenes)
            if missing:
                kept.append((it, missing))
            else:
                retire.append(it)
        retire_ids = {it["id"] for it in retire}
        moves = []
        for f in self.active("facing"):
            remaining = {lab for it in self.lined_sheets(f["script_page"])
                         if it["id"] not in retire_ids for lab in it.get("labels", [])}
            slates = f.get("slates", [])
            if not slates or set(slates) & remaining:
                continue
            if not all(s_ in first for s_ in slates):
                continue
            target = min((first[s_] for s_ in slates), key=page_sort_key)
            if target != f["script_page"]:
                moves.append((f, target))
        return newest, retire, moves, kept

    def _newest_coverage(self):
        """(newest revision, {setup: first newest-revision page carrying its
        line}, {scenes whose heading is on a delivered newest-revision page})."""
        revs = self.revisions()
        newest = revs[-1] if revs else None
        first, scenes = {}, set()
        for it in self.active("lined"):
            if revision_of(it.get("title")) != newest:
                continue
            p = it["script_page"]
            for lab in it.get("labels", []):
                if lab not in first or page_sort_key(p) < page_sort_key(first[lab]):
                    first[lab] = p
            for sc, _head, _om in scene_headings(it.get("text", "")):
                scenes.add(sc)
        return newest, first, scenes

    @staticmethod
    def _not_yet_covered(sheet, first, new_scenes):
        """What on an older-revision sheet hasn't arrived on newest-revision
        pages yet: setups whose lines aren't on any new page, and scenes whose
        heading isn't on any delivered new page. A setup's line can continue
        onto a new page before the page where its scene now starts has been
        delivered, so lines alone don't prove the old page is fully replaced."""
        missing = sorted(set(sheet.get("labels", [])) - set(first), key=slate_sort_key)
        missing += [f"scene {sc}" for sc, _h, _om in scene_headings(sheet.get("text", ""))
                    if sc not in new_scenes]
        return missing

    def plan_conform_repair(self):
        """
        Pages an earlier version's Conform filed away before the new-revision
        pages carrying all their scenes had arrived (it only checked setup
        lines). Returns ([older lined sheets to put back], [(facing sheet,
        original page) to move back]).
        """
        newest, first, new_scenes = self._newest_coverage()
        if newest is None:
            return [], []
        restore = []
        for it in self.items:
            if it["kind"] != "lined" or it["status"] != "superseded":
                continue
            if not str(it.get("superseded_reason", "")).startswith("revision"):
                continue
            rev = revision_of(it.get("title"))
            if rev is None or revision_rank(rev) >= revision_rank(newest):
                continue
            if self._not_yet_covered(it, first, new_scenes):
                restore.append(it)
        back_pages = {it["script_page"] for it in restore}
        back_labels = {}
        for it in restore:
            back_labels.setdefault(it["script_page"], set()).update(it.get("labels", []))
        moves_back = []
        for f in self.active("facing"):
            orig = (f.get("filed_from") or {}).get("script_page")
            if f.get("conformed") and orig in back_pages and \
                    set(f.get("slates", [])) & back_labels[orig]:
                moves_back.append((f, orig))
        return restore, moves_back

    def repair_conform(self):
        """Apply plan_conform_repair(). Undoable."""
        self._check_writable()
        restore, moves_back = self.plan_conform_repair()
        if not restore and not moves_back:
            return restore, moves_back
        self._push_undo("Put back pages filed away too early")
        for it in restore:
            newer_main = any(
                o for o in self.lined_sheets(it["script_page"])
                if not o.get("overflow") and
                revision_rank(revision_of(o.get("title"))) > revision_rank(revision_of(it.get("title"))))
            it["status"] = "active"
            it["superseded_by"] = None
            it.pop("superseded_reason", None)
            if newer_main:
                it["prev_pagination"] = True     # filed behind the newer page
        for f, orig in moves_back:
            f["script_page"] = orig
            f.pop("filed_from", None)
            f.pop("conformed", None)
            f["manually_filed"] = False
        self.save()
        return restore, moves_back

    def conform(self):
        """Apply plan_conform(). Undoable. Returns the plan that was applied."""
        self._check_writable()
        newest, retire, moves, kept = self.plan_conform()
        if not retire and not moves:
            return newest, retire, moves, kept
        self._push_undo(f"Conform to {newest}")
        for it in retire:
            it["status"] = "superseded"
            it["superseded_reason"] = f"revision {newest}"
        for f, target in moves:
            if not f.get("filed_from"):
                f["filed_from"] = {"script_page": f["script_page"], "kind": f["kind"]}
            f["script_page"] = target
            f["conformed"] = newest
        self.save()
        return newest, retire, moves, kept

    # ----------------------------------------------------- scene search
    def scene_details(self):
        """
        One record per scene, built from the lined pages' script text:
          scene, page (first page), heading, ie (INT/EXT…), location, time,
          omitted, characters (speaking, sorted), text (all its script text),
          shot (True if any facing sheet covers it), slates, days.
        Text between two headings belongs to the earlier scene, across pages.
        """
        pages = {}
        for it in self.active("lined"):
            if it.get("prev_pagination"):
                continue
            pages.setdefault(it["script_page"], []).append(it)
        records, order, current = {}, [], None
        for pg in sorted(pages, key=page_sort_key):
            sheets = pages[pg]
            mains = [x for x in sheets if not x.get("overflow")] or sheets[:1]
            # newest revision of the page wins if several are active
            sheet = max(mains, key=lambda x: x["import_seq"])
            for ln in sheet.get("text", "").splitlines():
                m = PROFILE["scene_heading"].match(ln)
                if m:
                    sc = m.group(1).upper()
                    head = re.sub(r"\s+" + re.escape(m.group(1)) + r"\s*$", "",
                                  m.group(2)).strip()
                    if sc not in records:
                        ie, loc, tod = split_heading(head)
                        records[sc] = {"scene": sc, "page": pg, "heading": head, "ie": ie,
                                       "location": loc, "time": tod,
                                       "omitted": head.upper().startswith("OMITTED"),
                                       "lines": [], "cues": []}
                        order.append(sc)
                    current = sc
                    continue
                if current:
                    records[current]["lines"].append(ln)
        # coverage from facing sheets
        cover = {}
        for f in self.active("facing"):
            for sc in f.get("scenes", []):
                c = cover.setdefault(sc, {"slates": set(), "days": set()})
                c["slates"].update(f.get("slates", []))
                c["days"].update(f.get("shoot_days") or [])
        out = []
        for sc in sorted(records, key=scene_sort_key):
            r = records.pop(sc)
            text = "\n".join(r.pop("lines"))
            r.pop("cues")
            r["text"] = text
            r["characters"] = sorted(set(character_cues(text)))
            c = cover.get(sc)
            r["shot"] = bool(c)
            r["slates"] = sorted(c["slates"], key=slate_sort_key) if c else []
            r["days"] = sorted(c["days"], key=day_sort_key) if c else []
            out.append(r)
        # scenes known only from facing sheets (heading page not delivered)
        known = {r["scene"] for r in out}
        for sc, c in cover.items():
            if sc not in known:
                pg = next((p for s_, p, *_ in self.scene_index() if s_ == sc), None)
                out.append({"scene": sc, "page": pg, "heading": "", "ie": "", "location": "",
                            "time": "", "omitted": False, "text": "", "characters": [],
                            "shot": True, "slates": sorted(c["slates"], key=slate_sort_key),
                            "days": sorted(c["days"], key=day_sort_key)})
        return sorted(out, key=lambda r: scene_sort_key(r["scene"]))

    def locations(self):
        """{location: number of scenes}, for the advanced search list."""
        out = {}
        for r in self.scene_details():
            if r["location"] and not r["omitted"]:
                out[r["location"]] = out.get(r["location"], 0) + 1
        return dict(sorted(out.items()))

    def search_scenes(self, locations=None, location_text="", character="", ie="",
                      time="", keyword="", shot_only=False, details=None):
        """Scenes matching every field given. locations: exact location names
        (any of); location_text: words that must all appear in the location
        (apostrophes/punctuation ignored); character: speaking character
        (substring); keyword: words that must all appear in the scene text or
        heading."""
        details = details if details is not None else self.scene_details()
        locs = set(locations or [])
        # commas separate alternatives: "ray's house, ray's home"
        alts = [norm_place(a).split() for a in location_text.split(",") if norm_place(a)]
        ch = character.strip().upper()
        kw = [w for w in keyword.lower().split() if w]
        out = []
        for r in details:
            if locs or alts:
                place = norm_place(r["location"])
                hit = r["location"] in locs or any(all(w in place for w in a) for a in alts)
                if not hit:
                    continue
            if ch and not any(ch in c for c in r["characters"]):
                continue
            if ie and r["ie"] != ie:
                continue
            if time and time.upper() not in r["time"].upper():
                continue
            if kw:
                hay = (r["heading"] + "\n" + r["text"]).lower()
                if not all(w in hay for w in kw):
                    continue
            if shot_only and not r["shot"]:
                continue
            out.append(r)
        return out

    def carried_facing(self, page: str, order: str = "slate"):
        """
        For a continuation page (lines but no facing sheet of its own): the
        facing sheets from earlier pages whose setups have lines on this page.
        Matched by the setup labels read from this lined page. A page with no
        labels (unlined) carries nothing.
        Display only -- nothing is re-filed.
        """
        if self.facing_for(page) or not self.lined_sheets(page):
            return []
        here = page_sort_key(page)
        labels = set(self.lined_labels(page))
        earlier = [p for p in self.script_pages() if page_sort_key(p) < here]
        out = []
        if labels:
            for p in earlier:
                for f in self.facing_for(p, order):
                    if labels & set(f.get("slates", [])):
                        out.append(f)
        # No setup labels at all: an unlined script page (ScriptE includes the
        # pages of scenes it touches). Showing an earlier page's sheets there
        # would be misleading, so nothing is carried.
        return out

    def lined_labels(self, page: str):
        out = []
        for it in self.lined_sheets(page):
            for s_ in it.get("labels", []):
                if s_ not in out:
                    out.append(s_)
        return out

    def facing_for(self, page: str, order: str = "slate"):
        """
        order="slate": script/slate order (how a wrap set is collated).
        order="day":   shoot-day order (how a binder fills up during production).
        """
        f = [it for it in self.active("facing") if it["script_page"] == page]
        if order == "day":
            own = lambda it: day_sort_key(it.get("shoot_day"))
        else:
            own = lambda it: slate_sort_key(min(it.get("slates") or [None], key=slate_sort_key))
        # The sheets of one delivery stay in the supervisor's order ("Page 1 of
        # 5" before "2 of 5"), even where a later sheet starts with an earlier
        # slate (99 after C97): each sheet sorts no earlier than the one before
        # it in its set. Sheets from other deliveries still interleave by key.
        key, last = {}, {}
        for it in sorted(f, key=lambda it: (it["import_seq"], it.get("sheet_index") or 0,
                                            it.get("source_index") or 0)):
            k = own(it)
            prev = last.get(it["import_seq"]) if (it.get("sheet_index") or 1) > 1 else None
            if prev is not None and k < prev:   # ("1 of n" starts a new set)
                k = prev
            key[it["id"]] = last[it["import_seq"]] = k
        return sorted(f, key=lambda it: (key[it["id"]], it["import_seq"],
                                         it.get("sheet_index") or 0))

    def unfiled(self):
        return self.active("unknown")

    @staticmethod
    def report_group(report_type: Optional[str]) -> str:
        """Which report binder a page belongs in."""
        t = (report_type or "").upper()
        if "PROGRESS" in t:
            return "Progress Reports"
        if "LOG" in t:
            return "Editor Logs"
        return (report_type or "Other Reports").title()

    def report_groups(self) -> list[str]:
        order = {"Progress Reports": 0, "Editor Logs": 1}
        groups = {self.report_group(it.get("report_type")) for it in self.active("report")}
        return sorted(groups, key=lambda g: (order.get(g, 9), g))

    def report_days(self, group: Optional[str] = None):
        """[(day, unit)] that have report pages (of one group), in shoot-day order."""
        keys = {(it.get("shoot_day"), it.get("unit")) for it in self.active("report")
                if group is None or self.report_group(it.get("report_type")) == group}
        return sorted(keys, key=lambda k: (day_sort_key(k[0]), k[1] or ""))

    def import_is_complete(self, seq) -> bool:
        """Was import #seq a complete (collated) lined script?"""
        rec = next((i for i in self.data["imports"] if i["seq"] == seq), {})
        if "complete" in rec:
            return bool(rec["complete"])
        # imported before v0.9.42 recorded it: no dated facing sheets, many lined pages
        items = [it for it in self.items if it["import_seq"] == seq]
        return (sum(1 for it in items if it["kind"] == "lined") >= 20
                and not any(it.get("day_source") in ("sheet", "file")
                            for it in items if it["kind"] == "facing"))

    def report_label(self, day, unit, group: Optional[str] = None):
        """(name, detail) for a report entry in the page list. Undated reports
        (e.g. the editor report at the end of a complete lined script) are
        named by the delivery and dated from the page."""
        if day:
            return day, unit or ""
        pages = self.reports_for(day, unit, group)
        name = ("Complete Script" if pages and all(self.import_is_complete(it["import_seq"])
                                                   for it in pages) else "Undated")
        date = next((m.group(0) for it in pages
                     if (m := re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
                                        "\n".join((it.get("text") or "").splitlines()[:6])))),
                    "")
        return name, unit or date

    def reports_for(self, day, unit, group: Optional[str] = None):
        f = [it for it in self.active("report")
             if it.get("shoot_day") == day and it.get("unit") == unit
             and (group is None or self.report_group(it.get("report_type")) == group)]
        return sorted(f, key=lambda it: (it["import_seq"], it["source_index"]))

    @staticmethod
    def _slate_tokens(text):
        """Slate-like tokens in a report (letters and digits: 24A, Z35, A42),
        used to check one report contains another's setups."""
        text = text or ""
        out = set()
        # ranges ("A51-A53", camera and sound rolls) stand for every number in them
        for m in re.finditer(r"\b([A-Z]{1,3})(\d+)-\1?(\d+)\b", text):
            a, b = int(m.group(2)), int(m.group(3))
            if 0 <= b - a <= 50:
                out |= {f"{m.group(1)}{n}" for n in range(a, b + 1)}
        out |= {t for t in re.split(r"[\s,\-]+", text)
                if re.fullmatch(r"[A-Z]{0,3}\d+[A-Z]{1,4}|[A-Z]{1,3}\d+", t)}
        return out

    def _apply_all_units(self, day, rtype, report=None, new_items=()):
        """
        When a day has an "All Units" report and per-unit reports of the same
        type (Main Unit, Splinter Unit…), show only the All Units one, provided
        it contains every setup the unit reports list. Unit reports it covers
        are retired (kept in History); any it doesn't cover stay, with a note.
        """
        if not day:
            return
        pending = [it for it in new_items
                   if it["kind"] == "report" and it.get("status") == "active"]
        same = [it for it in self.active("report") + pending
                if it.get("shoot_day") == day and it.get("report_type") == rtype]
        combined = [it for it in same if (it.get("unit") or "").lower().startswith("all")]
        if not combined:
            return
        have = set().union(*(self._slate_tokens(it.get("text")) for it in combined))
        units = {}
        for it in same:
            if it not in combined:
                units.setdefault(it.get("unit"), []).append(it)
        for unit, pages in units.items():
            missing = set().union(*(self._slate_tokens(p.get("text")) for p in pages)) - have
            if missing:
                if report is not None:
                    report.warnings.append(
                        f"{rtype}, {day}: the All Units report doesn't list "
                        f"{', '.join(sorted(missing)[:6])} from the {unit} report, so "
                        f"both are kept")
                continue
            for p in pages:
                p["status"] = "superseded"
                p["superseded_by"] = combined[0]["id"]
                p["superseded_reason"] = "covered by All Units report"
            if report is not None:
                report.superseded.append(("report", None, f"{rtype}, {day} {unit or ''} "
                                                          f"(included in All Units)"))

    def known_slate_day(self, slate):
        for it in self.active("facing"):
            d = (it.get("slate_days") or {}).get(slate)
            if d and it.get("day_source") != "file":
                return d
        for it in self.active("facing"):
            d = (it.get("slate_days") or {}).get(slate)
            if d:
                return d
        return None

    def history_for(self, page: str):
        return sorted([it for it in self.items if it["script_page"] == page],
                      key=lambda it: it["import_seq"])

    def page_warnings(self, page: str) -> list[str]:
        """Cross-checks between a lined page and its facing stack."""
        out = []
        lined = self.lined_for(page)
        facing = self.facing_for(page)
        line_labels = self.lined_labels(page)
        if lined is None and facing:
            out.append("Facing sheets present but no lined page yet.")
        current_labels = {l for it in self.lined_sheets(page) if not it.get("prev_pagination")
                          for l in it.get("labels", [])}
        if (lined is not None and facing and not current_labels
                and not page.startswith("SC ") and not lined.get("extra")):
            # Named wild tracks and VO (no number: "WT-ROOM") aren't lined
            slates = sorted({s_ for f in facing for s_ in f.get("slates", [])
                             if any(c.isdigit() for c in s_)}, key=slate_sort_key)
            if slates:
                out.append("Facing sheet(s) for " + ", ".join(slates) + " are filed here, but "
                           "no setup lines are drawn on this lined page. The script "
                           "supervisor may not have lined it yet; worth asking for a "
                           "re-lined page.")
        if lined is not None:
            facing_slates = {s for f in facing for s in f.get("slates", [])}
            # Slates with lines on this page but no facing sheet filed here.
            # Expected when a setup started on an earlier page, so this is
            # informational, not an error.
            started_elsewhere = []
            for s in line_labels:
                if s not in facing_slates:
                    started_elsewhere.append(s)
            if started_elsewhere:
                filed = {s for f in self.active("facing") for s in f.get("slates", [])}
                missing = [s for s in started_elsewhere if s not in filed]
                # Setups typed in by hand can't be checked against facing
                # sheets whose slates can't be read (scanned paperwork).
                if missing and any(not f.get("slates") for f in self.active("facing")):
                    read = {l for it in self.lined_sheets(page)
                            if not it.get("labels_manual") for l in it.get("labels", [])}
                    missing = [s for s in missing if s in read]
                if missing:
                    out.append("Lines on this page with no facing sheet anywhere "
                               "in the library: " + ", ".join(missing))

        # (previous drafts filed behind a newer page are reported as a note:
        # that's the normal state while a script revision is being re-lined)
        # Only numbered pages and ranges can overlap: an inserted A-page
        # ("10A") follows its page and is never part of a merged "9-10".
        plain = lambda p: "-" in p or p.isdigit()
        rng = page_range(page) if plain(page) else None
        if rng:
            overlap = [p for p in self.script_pages() if p != page and plain(p)
                       and page_range(p)
                       and page_range(p)[0] <= rng[1] and rng[0] <= page_range(p)[1]
                       and ("-" in p or "-" in page)]
            if overlap:
                out.append(f"Page {page} overlaps page(s) {', '.join(overlap)} — a script "
                           "revision may have merged or split pages; check whether one "
                           "replaces the other (right-click ▸ Remove from binder).")
        # Different show names on one page is a real problem (wrong show's
        # pages). Different revision colors is normal during a revision and
        # is reported as a note instead (page_notes).
        titles = {it.get("title") for it in self.lined_sheets(page) + facing if it}
        shows = {show_of(t) for t in titles if t}
        if len(shows) > 1:
            out.append("Pages from different scripts on this page: "
                       + " | ".join(sorted(shows)) + " — check the right show was imported.")
        return out

    def previous_drafts(self, page: str):
        """[(sheet, setups still waiting to be re-lined)] filed behind this page."""
        current = [it for it in self.lined_sheets(page) if not it.get("prev_pagination")]
        here = {l for it in current for l in it.get("labels", [])}
        out = []
        for it in self.lined_sheets(page):
            if it.get("prev_pagination"):
                waiting = sorted(set(it.get("labels", [])) - here, key=slate_sort_key)
                out.append((it, waiting))
        return out

    def page_notes(self, page: str) -> list[str]:
        """Low-confidence observations, shown but not flagged with a warning."""
        out = []
        for it, waiting in self.previous_drafts(page):
            rev = revision_of(it.get("title")) or "earlier"
            out.append(f"Previous draft ({rev}) of this page is filed behind it, scroll down "
                       f"in the lined pane, until its lines for {', '.join(waiting) or '—'} "
                       "are re-lined on new pages.")
        sheets = self.lined_sheets(page) + self.facing_for(page)
        revs = sorted({revision_of(it.get("title")) for it in sheets} - {None},
                      key=revision_rank)
        if len(revs) > 1:
            out.append(f"This page has sheets from more than one script revision "
                       f"({', '.join(revs)}). Normal while a revision is coming in; "
                       f"Binder ▸ Conform to Script Revision… tidies it up once the page "
                       f"is fully re-lined.")
        hand = [it for it in self.lined_sheets(page) if it.get("labels_manual")]
        if hand:
            out.append("Lined setups on this page were set by hand (right-click the "
                       "lined page ▸ Set Lined Setups… to change them): "
                       + ", ".join(sorted({l for it in hand for l in it.get("labels", [])},
                                          key=slate_sort_key)))
        labels = set(self.lined_labels(page))
        if labels:
            facing_slates = [s for f in self.facing_for(page) for s in f.get("slates", [])]
            # a slate continued onto a second facing sheet is listed once
            # (named wild tracks and VO with no number, "VONARR", aren't lined)
            absent = list(dict.fromkeys(s for s in facing_slates if s not in labels
                                        and any(c.isdigit() for c in s)))
            if absent:
                out.append("Slates on the facing sheets whose line label wasn't read from "
                           "the lined page (usually a label-reading miss): " + ", ".join(absent))
        return out

    def find(self, query: str):
        """Return list of (script_page, description) matches."""
        q = query.strip().upper()
        if not q:
            return []
        q_page = q[1:].strip() if q.startswith("P") and q[1:2].strip().isdigit() else None
        q_scene = None
        for pre in ("SC ", "SC", "SCENE "):
            if q.startswith(pre) and q[len(pre):].strip()[:1].isdigit():
                q_scene = q[len(pre):].strip()
        results, seen = [], set()

        def add(p, d):
            if p and (p, d) not in seen:
                seen.add((p, d))
                results.append((p, d))

        if q_page:
            if q_page in self.script_pages():
                add(q_page, f"Script page {q_page}")
            qr = page_range(q_page)
            for p in self.script_pages():
                pr = page_range(p)
                if "-" in p and p != q_page and qr and pr and pr[0] <= qr[0] <= pr[1]:
                    add(p, f"Script page {p} (merged pages)")
            return results
        for it in self.active("facing"):
            if q_scene and q_scene in it.get("scenes", []):
                add(it["script_page"], f"Scene {q_scene} (facing, {it.get('shoot_day')})")
            if not q_scene and q in it.get("slates", []):
                add(it["script_page"], f"Slate {q} (facing, "
                                       f"{it.get('slate_days', {}).get(q) or it.get('shoot_day')})")
        if q_scene:
            return results
        if q in self.script_pages():
            add(q, f"Script page {q}")
        for it in self.active("lined"):
            if q in it.get("labels", []):
                add(it["script_page"], f"Slate {q} has lines on this page")
        # Free-text search of facing sheet content (comments, descriptions).
        ql = query.strip().lower()
        if len(ql) >= 3:
            for it in self.active("facing"):
                if ql in it.get("text", "").lower():
                    add(it["script_page"], f"Text match on facing sheet ({it.get('shoot_day')})")
        return results

    # ----------------------------------------------------------------- import
    def import_pdf(self, path: str) -> ImportReport:
        self._check_writable()
        report = ImportReport(os.path.basename(path))
        digest = _sha256(path)
        if any(imp["sha256"] == digest for imp in self.data["imports"]):
            report.skipped_duplicate = True
            return report

        self._push_undo(f"Import {os.path.basename(path)}")
        self._rolling_backup()
        written = []
        try:
            return self._import_pdf(path, report, digest, written)
        except BaseException:
            # A file that can't be read (damaged, encrypted...) leaves the
            # binder exactly as it was: no half-applied changes, no stray files.
            _label, snap = self.undo_stack.pop()
            del self.items[snap["n_items"]:]
            del self.data["imports"][snap["n_imports"]:]
            self._restore_fields(snap)
            for rel in written:
                try:
                    os.remove(os.path.join(self.root, rel))
                except OSError:
                    pass
            raise

    def _import_pdf(self, path, report, digest, written):
        seq = len(self.data["imports"]) + 1
        src_rel = os.path.join("sources", f"{seq:04d}_{os.path.basename(path)}")
        written.append(src_rel)
        shutil.copy2(path, os.path.join(self.root, src_rel))

        infos = parse_pdf(path)
        reader = PdfReader(path)
        new_items, per_page = [], {}
        for info in infos:
            item_id = uuid.uuid4().hex[:12]
            rel = os.path.join("pages", f"{seq:04d}_{info.source_index + 1:04d}_{item_id}.pdf")
            w = PdfWriter()
            w.add_page(reader.pages[info.source_index])
            written.append(rel)
            with open(os.path.join(self.root, rel), "wb") as f:
                w.write(f)
            d = info.to_dict()
            d.update({"id": item_id, "file": rel, "status": "active",
                      "import_seq": seq, "source_file": src_rel,
                      "superseded_by": None, "manually_filed": False})
            new_items.append(d)
            for w_ in info.warnings:
                per_page.setdefault(w_, []).append(info.source_index + 1)
        # One line per kind of page warning, not one per page (a scanned or
        # full-script export would otherwise list every page).
        for w_, pages_ in per_page.items():
            if len(pages_) <= 3:
                report.warnings.extend(f"source p.{n}: {w_}" for n in pages_)
            else:
                report.warnings.append(f"{w_}: {len(pages_)} pages "
                                       f"(source p.{pages_[0]}–{pages_[-1]})")

        # Sheets with no "Shot on Day" took the delivery's day; a slate the
        # binder already knows keeps its earlier day (e.g. a page re-sent on a
        # later day with the earlier slates still on it).
        for it in new_items:
            if it["kind"] == "facing" and it.get("day_source") == "file":
                for sl in it.get("slates", []):
                    known = self.known_slate_day(sl)
                    if known and day_sort_key(known) < day_sort_key(it["slate_days"].get(sl)):
                        it["slate_days"][sl] = known
                days = sorted(set(it["slate_days"].values()), key=day_sort_key)
                if days:
                    it["shoot_days"], it["shoot_day"] = days, days[0]

        # Sheets with no day at all (e.g. a collated complete script) take the
        # day and unit the binder already has for their slates.
        carried = 0
        for it in new_items:
            if it["kind"] != "facing" or it.get("shoot_days"):
                continue
            known = {sl: d for sl in it.get("slates", []) if (d := self.known_slate_day(sl))}
            if known:
                it["slate_days"] = known
                it["shoot_days"] = sorted(set(known.values()), key=day_sort_key)
                it["shoot_day"] = it["shoot_days"][0]
                it["day_source"] = "binder"
                carried += 1
            if not it.get("unit"):
                units = {o.get("unit") for o in self.active("facing")
                         if set(o.get("slates", [])) & set(it.get("slates", []))} - {None}
                if len(units) == 1:
                    it["unit"] = units.pop()

        # A complete lined script (a collated end-of-shoot delivery: no shoot
        # days, and lined pages for most of the binder) is the whole binder at
        # its final revision: it replaces earlier sheets wherever they are filed.
        new_lined_pages = {it["script_page"] for it in new_items
                           if it["kind"] == "lined" and it["script_page"]
                           and not it["script_page"].startswith("SC ")}
        binder_pages = {p for p in self.script_pages() if not p.startswith("SC ")}
        undated = not any(it.get("day_source") in ("sheet", "file") for it in new_items
                          if it["kind"] == "facing")
        complete = bool(undated and binder_pages and len(new_lined_pages) >= 20
                        and len(new_lined_pages & binder_pages) >= 0.75 * len(binder_pages))
        complete_labels = {l for it in new_items if it["kind"] == "lined"
                           for l in it.get("labels", [])} if complete else set()
        if complete:
            # its sheets carry no day by design: say what was carried instead
            report.warnings = [w_ for w_ in report.warnings
                               if not w_.startswith("No shoot day on the sheet")]
            undated_left = sum(1 for it in new_items
                               if it["kind"] == "facing" and not it.get("shoot_days"))
            if undated_left:
                report.warnings.append(f"Complete lined script: {undated_left} facing sheet(s) "
                                       f"have only slates the binder had no shoot day for.")
            report.added.append(("note", None, "Complete lined script: it replaces earlier "
                                               "deliveries' sheets wherever they are filed"
                                 + (f"; shoot days carried over to {carried} facing "
                                    f"sheet(s) from earlier deliveries" if carried else "")))

        # Report pages (progress report, editor log): a newer delivery for the
        # same day, unit and report type replaces the older pages.
        rep_keys = {}
        for it in new_items:
            if it["kind"] == "report":
                rep_keys.setdefault((it.get("shoot_day"), it.get("unit"),
                                     it.get("report_type")), []).append(it)
        # A "(REVISED)" report always wins over an unrevised one, whichever
        # order they're imported in.
        for (day, unit, rtype), group in rep_keys.items():
            olds = [o for o in self.active("report")
                    if (o.get("shoot_day"), o.get("unit"), o.get("report_type")) == (day, unit, rtype)]
            new_rev = any(g.get("revised") for g in group)
            if any(o.get("revised") for o in olds) and not new_rev:
                for g in group:
                    g["status"] = "superseded"
                    g["superseded_by"] = olds[0]["id"]
                report.added.append(("report", None, f"{rtype}, {day} {unit or ''}: kept the "
                                                     f"already-imported REVISED version"))
                continue
            for o in olds:
                o["status"] = "superseded"
                o["superseded_by"] = group[0]["id"]
                report.superseded.append(("report", None, f"{rtype}, {day} {unit or ''}"))
            report.added.append(("report", None, f"{rtype}{' (REVISED)' if new_rev else ''} "
                                                 f"({len(group)} p), {day or '?'} "
                                                 f"{unit or ''}".rstrip()))

        for (day, _unit, rtype) in rep_keys:
            self._apply_all_units(day, rtype, report, new_items)

        # Lined pages: any lined sheet for a page in this import replaces all
        # of that page's older lined sheets.
        by_page = {}
        for it in new_items:
            if it["kind"] == "lined":
                by_page.setdefault(it["script_page"], []).append(it)
        for page, group in by_page.items():
            mains = [g for g in group if not g.get("overflow")]
            if len(mains) > 1:
                for g in mains[:-1]:
                    g["status"] = "superseded"
                    g["superseded_by"] = mains[-1]["id"]
                report.warnings.append(f"p.{page}: main lined sheet appears {len(mains)} "
                                       f"times in this file; using the last one.")
            old = self.lined_sheets(page)
            if not mains:
                # Only "(cont)"/"(dup)" overflow sheets were sent: they replace
                # older overflow sheets, never the page's main sheet.
                old = [o for o in old if o.get("overflow") and not o.get("prev_pagination")]
            if old:
                new_active = [g for g in group if g["status"] == "active"]
                new_labels = {l for g in new_active for l in g.get("labels", [])}
                new_text = "\n".join(g.get("text", "") for g in new_active)
                replaced, kept = [], []
                for o in old:
                    o_labels = set(o.get("labels", []))
                    lost_here = o_labels - new_labels
                    # The new page lacks lines this sheet has, and it's a newer
                    # script draft (new revision color) or different script
                    # text: keep the old sheet filed BEHIND the new one -- as in
                    # a physical binder -- until every one of its lined takes
                    # has been re-lined on new-draft pages; Conform then files
                    # it away.
                    newer_draft = (revision_rank(revision_of(new_active[0].get("title")))
                                   > revision_rank(revision_of(o.get("title"))) >= 0)
                    if lost_here and (o.get("prev_pagination") or newer_draft or
                                      _script_text_similarity(o.get("text", ""), new_text) < 0.6):
                        o["prev_pagination"] = True
                        kept.append(o)
                    else:
                        o["status"] = "superseded"
                        o["superseded_by"] = group[0]["id"]
                        replaced.append(o)
                if replaced:
                    report.superseded.append(
                        ("lined", page, f"{len(replaced)} older sheet(s) "
                                        f"(import #{', #'.join(str(o['import_seq']) for o in replaced)})"))
                for o in kept:
                    lost = sorted(set(o.get("labels", [])) - new_labels, key=slate_sort_key)
                    old_rev = revision_of(o.get("title")) or "earlier"
                    report.added.append(
                        ("lined", page, f"previous draft ({old_rev}) kept behind the new page "
                                        f"until its lines for {', '.join(lost)} are re-lined"))
                # (in a complete script, only lines it shows on no page at all)
                lost_replaced = sorted({l for o in replaced for l in o.get("labels", [])}
                                       - new_labels - complete_labels, key=slate_sort_key)
                if lost_replaced and new_labels:
                    report.warnings.append(
                        f"p.{page}: new lined page no longer shows lines for "
                        f"{', '.join(lost_replaced)} -- check this is not a different unit's "
                        f"page replacing main unit (old version kept in history).")
            for g in group:
                if g["status"] != "active":
                    continue
                tag = f" ({g['overflow']})" if g.get("overflow") else ""
                report.added.append(("lined", page,
                                     f"{len(g['labels'])} setup label(s){tag}"))

        if complete:
            # Older sheets left on pages the final script no longer has, or
            # kept behind a re-lined page: retired once every one of their
            # lines is on the complete script's pages.
            new_lined = [g for g in new_items if g["kind"] == "lined" and g["status"] == "active"]
            all_labels = {l for g in new_lined for l in g.get("labels", [])}
            retired, short = 0, {}
            for o in self.active("lined"):
                if o["script_page"] in new_lined_pages and not o.get("prev_pagination"):
                    continue
                if o.get("manually_filed"):        # filed by hand: the user's call
                    continue
                labels = set(o.get("labels", []))
                lost = labels - all_labels
                if lost:
                    short.setdefault(o["script_page"], set()).update(lost)
                    continue
                best = max(new_lined, key=lambda g: (g["script_page"] == o["script_page"],
                                                     len(labels & set(g.get("labels", [])))))
                o["status"] = "superseded"
                o["superseded_by"] = best["id"]
                o["superseded_reason"] = "complete lined script"
                o.pop("prev_pagination", None)
                retired += 1
            if retired:
                report.superseded.append(("lined", None, f"{retired} older sheet(s) on earlier "
                                                         f"pagination, all lines now in the "
                                                         f"complete script"))
            if short:
                report.warnings.append(
                    "Complete lined script: kept older lined sheets with lines it doesn't "
                    "show -- " + "; ".join(
                        f"p.{p}: {', '.join(sorted(v, key=slate_sort_key))}"
                        for p, v in sorted(short.items(), key=lambda kv: page_sort_key(kv[0]))))

        # Facing sheets: an older sheet is replaced when all of its slates are
        # covered by this import's sheets for the same page (in a complete
        # script, by its sheets on any page).
        if complete:
            cover = {}
            for g in new_items:
                if g["kind"] == "facing":
                    for sl in g.get("slates", []):
                        cover.setdefault(sl, []).append(g)
            replaced, short = 0, {}
            for o in self.active("facing"):
                slates = o.get("slates", [])
                if not slates or o.get("manually_filed"):
                    continue
                missing = [sl for sl in slates if sl not in cover]
                if missing:
                    short.setdefault(o["script_page"], []).extend(missing)
                    continue
                cands = {g["id"]: g for sl in slates for g in cover[sl]}.values()
                best = max(cands, key=lambda g: (g["script_page"] == o["script_page"],
                                                 len(set(slates) & set(g.get("slates", [])))))
                o["status"] = "superseded"
                o["superseded_by"] = best["id"]
                o["superseded_reason"] = "complete lined script"
                replaced += 1
            if replaced:
                report.superseded.append(("facing", None, f"{replaced} sheet(s) from earlier "
                                                          f"deliveries, all their slates are in "
                                                          f"the complete script"))
            if short:
                report.warnings.append(
                    "Complete lined script: kept earlier facing sheets with slates it doesn't "
                    "include -- " + "; ".join(
                        f"p.{p}: {', '.join(dict.fromkeys(v))}"
                        for p, v in sorted(short.items(), key=lambda kv: page_sort_key(kv[0]))))
            report.added.append(("facing", None, f"{sum(1 for g in new_items if g['kind'] == 'facing')} "
                                                 f"sheet(s) from the complete script"))
        fac_by_page = {}
        for it in new_items:
            if it["kind"] == "facing" and it["script_page"] and not complete:
                fac_by_page.setdefault(it["script_page"], []).append(it)
        for page, group in fac_by_page.items():
            new_slates = {s_ for g in group for s_ in g.get("slates", [])}
            new_keys = {(g.get("shoot_day"), g.get("supervisor")) for g in group}
            for o in self.facing_for(page):
                old_slates = set(o.get("slates", []))
                if old_slates and old_slates <= new_slates:
                    replace = True
                elif not old_slates and (o.get("shoot_day"), o.get("supervisor")) in new_keys:
                    replace = True
                else:
                    replace = False
                    overlap = old_slates & new_slates
                    if overlap:
                        report.warnings.append(
                            f"p.{page}: slates {', '.join(sorted(overlap, key=slate_sort_key))} "
                            f"appear on an older facing sheet (import #{o['import_seq']}) that "
                            f"also has other slates; both kept -- check for duplicates.")
                if replace:
                    o["status"] = "superseded"
                    o["superseded_by"] = group[0]["id"]
                    report.superseded.append(
                        ("facing", page, f"sheet with slates {', '.join(o.get('slates', [])) or '?'} "
                                         f"(import #{o['import_seq']})"))
            for it in group:
                days = ", ".join(it.get("shoot_days") or []) or "?"
                report.added.append(("facing", page,
                                     f"{days}, sheet {it.get('sheet_index')} of {it.get('sheet_count')}, "
                                     f"slates {', '.join(it.get('slates', []))}"))
        for it in new_items:
            if it["kind"] == "unknown":
                report.added.append(("UNFILED", None, f"source page {it['source_index'] + 1}"))

        # Title consistency against what's already in the binder.
        existing_titles = {it.get("title") for it in self.active() if it.get("title")}
        new_titles = {it.get("title") for it in new_items if it.get("title")}
        if existing_titles and not new_titles & existing_titles:
            report.warnings.append(
                "Script title/revision on these pages differs from the binder: "
                f"{', '.join(sorted(new_titles))}. Normal after a new color revision; "
                "otherwise check this is the right show.")

        report.pages = len(new_items)
        self.items.extend(new_items)
        try:
            newest, retire, moves, _ = self.plan_conform()
            if retire or moves:
                report.warnings.append(
                    f"Script revision {newest}: {len(retire)} older-color lined sheet(s) are "
                    f"now fully re-lined on {newest} pages and {len(moves)} facing sheet(s) "
                    f"belong on new pages. Binder ▸ Conform to Script Revision… to update "
                    f"(undoable).")
        except Exception:
            pass
        self.data["imports"].append({"seq": seq, "file": os.path.basename(path),
                                     "complete": complete,
                                     "source": src_rel, "sha256": digest,
                                     "imported_at": _now(),
                                     "pages": len(new_items)})
        self.save()
        return report

    # ------------------------------------------------------- manual overrides
    # ------------------------------------------------------------------ undo
    def _push_undo(self, label: str):
        snap = {
            "n_items": len(self.items),
            "n_imports": len(self.data["imports"]),
            # deep copies: a later in-place change must never alter the snapshot
            "fields": [{f: copy.deepcopy(it.get(f)) for f in self._UNDO_FIELDS}
                       for it in self.items],
        }
        self.undo_stack.append((label, snap))
        del self.undo_stack[:-self.UNDO_LIMIT]

    def undo_label(self) -> Optional[str]:
        return self.undo_stack[-1][0] if self.undo_stack else None

    def undo(self) -> Optional[str]:
        """Revert the most recent change made this session. An undone import is
        removed completely, so the same file can be imported again."""
        self._check_writable()
        if not self.undo_stack:
            return None
        label, snap = self.undo_stack.pop()
        for it in self.items[snap["n_items"]:]:          # pages added since
            try:
                os.remove(self.page_path(it))
            except OSError:
                pass
        for imp in self.data["imports"][snap["n_imports"]:]:
            try:
                os.remove(os.path.join(self.root, imp["source"]))
            except OSError:
                pass
        del self.items[snap["n_items"]:]
        del self.data["imports"][snap["n_imports"]:]
        self._restore_fields(snap)
        self.save()
        return label

    def _restore_fields(self, snap):
        for it, fields in zip(self.items, snap["fields"]):
            for f, v in fields.items():
                if v is None and f in ("filed_from", "conformed", "superseded_reason",
                                       "prev_pagination", "labels_manual", "overflow"):
                    it.pop(f, None)
                else:
                    it[f] = copy.deepcopy(v)

    def return_to_original(self, item_id: str):
        """Undo a manual filing at any time, even in a later session."""
        self._check_writable()
        it = self.item(item_id)
        if not it.get("filed_from"):
            return False
        self._push_undo(f"Return to p.{it['filed_from']['script_page']}")
        orig = it.pop("filed_from")
        it.pop("conformed", None)
        it["script_page"], it["kind"] = orig["script_page"], orig["kind"]
        if "labels" in orig:      # filings made by 0.9.18 and later
            it["labels"] = orig["labels"]
            for f in ("overflow", "labels_manual"):
                if orig.get(f):
                    it[f] = orig[f]
                else:
                    it.pop(f, None)
        it["manually_filed"] = False
        it["status"] = "active"
        self.save()
        return True

    def reread_labels(self) -> list:
        """Re-read line labels on lined pages stored by an older label reader.
        Pages whose setups were set by hand are left alone. Returns
        [(script_page, removed, added)] for pages whose labels changed."""
        if self.readonly or self.data.get("label_reader", 1) >= LABEL_READER:
            return []
        changed = []
        for it in self.items:
            if it.get("kind") != "lined" or it.get("labels_manual"):
                continue
            path = self.page_path(it)
            if not os.path.exists(path):
                continue
            try:
                pages = parse_pdf(path)
            except Exception:
                logging.getLogger("linedbinder").exception(
                    "Re-reading labels failed for %s", path)
                continue
            if not pages or not pages[0].labels and it.get("labels"):
                continue          # nothing read: keep what we had
            new = list(pages[0].labels)
            old = list(it.get("labels") or [])
            if new != old:
                it["labels"] = new
                changed.append((it.get("script_page"),
                                sorted(set(old) - set(new), key=slate_sort_key),
                                sorted(set(new) - set(old), key=slate_sort_key)))
        self.data["label_reader"] = LABEL_READER
        self.save()
        return changed

    def reread_reports(self) -> list:
        """Once per binder: re-read the day and unit on report pages stored by an
        older reader (an "All Units" report used to land under no day), then
        apply the All Units rule. Returns [description] of what changed."""
        if self.readonly or self.data.get("report_reader", 1) >= REPORT_READER:
            return []
        changed, touched = [], set()
        for it in self.items:
            if it.get("kind") != "report" or it.get("status") != "active":
                continue
            path = self.page_path(it)
            if not os.path.exists(path):
                continue
            try:
                pages = parse_pdf(path)
            except Exception:
                logging.getLogger("linedbinder").exception("Re-reading report %s failed", path)
                continue
            if not pages or not pages[0].shoot_day:
                continue
            day, unit = pages[0].shoot_day, pages[0].unit
            if (day, unit) != (it.get("shoot_day"), it.get("unit")):
                changed.append(f"{it.get('report_type')}: {it.get('shoot_day') or '?'} "
                               f"{it.get('unit') or ''} → {day} {unit or ''}")
                it["shoot_day"], it["unit"] = day, unit
                touched.add((day, it.get("report_type")))
        # Script pages that were given the "All Units" unit: re-read their
        # delivery (the stored copy) and take each page's section unit.
        bad = {}
        for it in self.items:
            if it.get("kind") in ("facing", "lined", "unknown") and \
                    (it.get("unit") or "").lower().startswith("all"):
                bad.setdefault(it.get("source_file"), []).append(it)
        for src, items in bad.items():
            path = os.path.join(self.root, src or "")
            if not src or not os.path.exists(path):
                continue
            try:
                units = {p.source_index: p.unit for p in parse_pdf(path)}
            except Exception:
                logging.getLogger("linedbinder").exception("Re-reading %s failed", path)
                continue
            for it in items:
                unit = units.get(it.get("source_index"))
                if unit and not unit.lower().startswith("all"):
                    changed.append(f"{it['kind']} p.{it.get('script_page')}: unit "
                                   f"{it.get('unit')} → {unit}")
                    it["unit"] = unit
        # Re-apply the All Units rule everywhere (roll ranges now count).
        touched |= {(it.get("shoot_day"), it.get("report_type")) for it in self.items
                    if it.get("kind") == "report" and it.get("status") == "active"
                    and (it.get("unit") or "").lower().startswith("all")}
        for day, rtype in touched:
            before = len([i for i in self.items if i.get("status") == "superseded"])
            self._apply_all_units(day, rtype)
            after = len([i for i in self.items if i.get("status") == "superseded"])
            if after > before:
                changed.append(f"{rtype}, {day}: {after - before} unit page(s) "
                               f"included in the All Units report")
        self.data["report_reader"] = REPORT_READER
        self.save()
        return changed

    # ------------------------------------------------- setups set by hand
    def setup_candidates(self, item_id: str):
        """Slates someone might mark as lined on this page: first those on the
        facing sheets of the same delivery, then every other slate in the
        binder (both in slate order)."""
        it = self.item(item_id)
        same, other = [], []
        for f in self.active("facing"):
            target = same if f["import_seq"] == it["import_seq"] else other
            for sl in f.get("slates", []):
                if sl not in target:
                    target.append(sl)
        same = sorted(same, key=slate_sort_key)
        other = sorted((x for x in other if x not in same), key=slate_sort_key)
        return same, other

    # handwriting recognition confuses these: "IOA" is usually "10A"
    _HANDWRITING = str.maketrans({"I": "1", "L": "1", "|": "1", "O": "0"})

    def suggest_setups(self, item_id: str, candidates):
        """Candidates whose label appears in the page's text, allowing for
        handwriting-recognition mix-ups (I/l for 1, O for 0)."""
        it = self.item(item_id)
        cands = {c.upper(): c for c in candidates
                 if any(ch.isdigit() for ch in c) and len(c) >= 2}
        found = []
        # Short all-caps tokens only (labels), never ordinary script words.
        for tok in re.findall(r"[A-Za-z0-9|]+", it.get("text", "")):
            t = tok.upper()
            if len(t) > 12 or tok != tok.upper():
                continue
            # as written; mix-ups fixed; or first letter kept ("AIOB" -> "A10B")
            variants = {t, t.translate(self._HANDWRITING),
                        t[:1] + t[1:].translate(self._HANDWRITING)}
            for v in variants:
                for c_up, c in cands.items():
                    # a label may repeat, run together: "D1AD1A"
                    if c not in found and re.fullmatch(f"(?:{re.escape(c_up)})+", v):
                        found.append(c)
        # Typed text can name other slates too ("FOLLOWS SCENE 10"): when some
        # matches come from this delivery's facing sheets, keep only those.
        same, _other = self.setup_candidates(item_id)
        if any(f in same for f in found):
            found = [f for f in found if f in same]
        return sorted(found, key=slate_sort_key)

    def set_setups(self, item_id: str, labels):
        """Say by hand which setups are lined on a page (for hand-drawn lines
        the app can't read)."""
        self._check_writable()
        self._push_undo("Set lined setups")
        it = self.item(item_id)
        it["labels"] = _clean_labels(labels)
        it["labels_manual"] = True
        self.save()

    # ------------------------------------------ re-delivered hand-filed pages
    @staticmethod
    def _typed_lines(text: str) -> list:
        """The typed text of a page, without the short fragments that
        handwriting recognition adds (they change from copy to copy)."""
        return [ln.strip() for ln in (text or "").splitlines() if len(ln.strip()) > 12]

    def plan_redelivered(self) -> list:
        """
        Pages waiting in Needs Filing that are new copies of a page already
        filed by hand (same typed text, e.g. a typed insert re-lined on a later
        day). For each: where the earlier copy is filed, the setups to carry
        over (the earlier copy's, plus this delivery's slates of the same
        scenes), and facing sheets of this delivery to move alongside.
        Returns [{"new", "old", "page", "setups", "facing"}], nothing applied.
        """
        import difflib
        filed = [it for it in self.active("lined")
                 if it.get("manually_filed")
                 and (it.get("filed_from") or {}).get("kind") == "unknown"]
        plans, taken = [], set()
        for new in self.unfiled():
            mine = self._typed_lines(new.get("text"))
            if len(mine) < 3:
                continue
            best, best_ratio = None, 0.0
            for old in filed:
                if old["id"] in taken or old["import_seq"] >= new["import_seq"]:
                    continue
                r = difflib.SequenceMatcher(None, mine,
                                            self._typed_lines(old.get("text"))).ratio()
                if r > best_ratio:
                    best, best_ratio = old, r
            if not best or best_ratio < 0.9:
                continue
            taken.add(best["id"])
            setups = list(best.get("labels") or [])
            old_scenes = {sc for f in self.active("facing")
                          if set(f.get("slates", [])) & set(setups)
                          for sc in f.get("scenes", [])}
            facing = []
            for f in self.active("facing"):
                if f["import_seq"] != new["import_seq"]:
                    continue
                if old_scenes & set(f.get("scenes", [])):
                    for sl in f.get("slates", []):
                        if sl not in setups:
                            setups.append(sl)
                    if f["script_page"] != best["script_page"]:
                        facing.append(f)
            page = best["script_page"] + (f" {best['overflow']}" if best.get("overflow") else "")
            plans.append({"new": new, "old": best, "page": page,
                          "setups": sorted(setups, key=slate_sort_key), "facing": facing})
        return plans

    def apply_redelivered(self, plans) -> None:
        """File each new copy where the earlier one is, with the given setups,
        retire the earlier copy (kept in History) and move the listed facing
        sheets. One undo step."""
        self._check_writable()
        if not plans:
            return
        self._push_undo("File re-delivered pages")
        moved = set()
        for p in plans:
            self.refile(p["new"]["id"], p["page"], "lined", setups=p["setups"], _record=False)
            old = self.item(p["old"]["id"])
            old["status"] = "superseded"
            old["superseded_by"] = p["new"]["id"]
            old["superseded_reason"] = "re-delivered"
            target = old["script_page"]
            for f in p["facing"]:
                if f["id"] not in moved:
                    moved.add(f["id"])
                    self.refile(f["id"], target, "facing", _record=False)
        self.save()

    def refile(self, item_id: str, new_page: str, new_kind: Optional[str] = None,
               setups=None, _record=True):
        self._check_writable()
        it = self.item(item_id)
        new_page = new_page.strip().upper()
        if _record:
            self._push_undo(f"File as p.{new_page}")
        if not it.get("filed_from"):
            # Remember where the parser put it, so the filing can be reverted.
            it["filed_from"] = {"script_page": it.get("script_page"), "kind": it["kind"],
                                "labels": list(it.get("labels") or []),
                                "overflow": it.get("overflow"),
                                "labels_manual": bool(it.get("labels_manual"))}
        if setups is not None:
            it["labels"] = _clean_labels(setups)
            it["labels_manual"] = True
        # "5A cont" / "5A (cont)" / "5A dup": an overflow sheet of page 5A
        m = re.match(r"^(.*?)\s*\(?\s*(CONT|DUP)\w*\s*\)?$", new_page)
        if m and m.group(1):
            new_page = m.group(1).strip()
            it["overflow"] = m.group(2).lower()
        if new_kind:
            it["kind"] = new_kind
        # Manual filing adds the page; it doesn't replace anything. Remove an
        # unwanted sheet separately (Remove from binder).
        it["script_page"] = new_page
        it["manually_filed"] = True
        it["status"] = "active"
        if _record:
            self.save()

    def restore(self, item_id: str):
        """Make a superseded version active again."""
        self._check_writable()
        self._push_undo("Restore")
        it = self.item(item_id)
        if it["kind"] == "lined":
            # Restore that delivery's full set of sheets for the page, and
            # retire whatever lined sheets are currently showing.
            page, seq = it["script_page"], it["import_seq"]
            for cur in self.lined_sheets(page):
                if cur["import_seq"] != seq:
                    cur["status"] = "superseded"
                    cur["superseded_by"] = item_id
            for o in self.items:
                if (o["kind"] == "lined" and o["script_page"] == page
                        and o["import_seq"] == seq and o["status"] == "superseded"):
                    o["status"] = "active"
                    o["superseded_by"] = None
        it["status"] = "active"
        it["superseded_by"] = None
        self.save()

    def hide(self, item_id: str):
        """Take a page out of the binder without deleting it."""
        self._check_writable()
        self._push_undo("Remove from binder")
        it = self.item(item_id)
        it["status"] = "hidden"
        self.save()

    # ----------------------------------------------------------------- export
    def export_collated(self, out_path: str, repeat_lined: bool = False,
                        order: str = "slate", cover_pdf: Optional[str] = None):
        """
        cover_pdf: a one-page PDF placed first. Viewers that show page 1 on its
        own (macOS Preview's Two Pages view) then pair every later page
        correctly; without it, use a viewer set to two-page view with no cover.
        Write a PDF that lines up as spreads in two-page view (no cover page):
        every left page is a facing sheet (or blank), every right page is the
        lined page (or blank when a page has extra facing sheets, unless
        repeat_lined is set, which repeats the lined page beside each sheet).
        """
        w = PdfWriter()
        W, H = 612, 792

        def add_file(path):
            r = PdfReader(path)
            w.add_page(r.pages[0])

        if cover_pdf:
            add_file(cover_pdf)

        for page in self.script_pages():
            lefts = self.facing_for(page, order) or [None]
            rights = self.lined_sheets(page)
            for i in range(max(len(lefts), len(rights) or 1)):
                f = lefts[i] if i < len(lefts) else None
                if f is None:
                    w.add_blank_page(W, H)
                else:
                    add_file(self.page_path(f))
                if i < len(rights):
                    add_file(self.page_path(rights[i]))
                elif rights and repeat_lined:
                    add_file(self.page_path(rights[0]))
                else:
                    w.add_blank_page(W, H)
        with open(out_path, "wb") as f:
            w.write(f)
