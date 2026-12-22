#!/usr/bin/env python3
"""
Builds the public test paperwork: invented script supervisor PDFs for an
invented film, "MY FILM" (characters Ray, Gene and Rod). Everything here --
script text, scenes, slates, dates and layout details -- was written for these
tests and imitates the *structure* of ScriptE-style exports, not any real
production.

    python tests/fixtures/make_fixtures.py        # writes tests/fixtures/pdf/
Needs reportlab and Pillow (development only; not used by the app).
The generated PDFs are committed, so the tests run without these.
"""
import io
import os
import random

from PIL import Image, ImageDraw
from reportlab.lib.colors import Color, black, red, blue
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf")
W, H = letter
TITLE = "MY FILM"
GRAY = Color(0.45, 0.45, 0.45)
CAM = {"A": red, "B": blue}

# ------------------------------------------------------------------ the script
# page -> list of (kind, text). kinds: heading (scene, text), action, cue,
# line (dialogue). Written for these tests.
SCRIPT = {
    "1": [("heading", ("1", "EXT. RAY'S FRONT PORCH - DAWN")),
          ("action", "Mist over a gravel drive. RAY (60s) sits on the top step"),
          ("action", "with a mug of coffee and a transistor radio."),
          ("cue", "RAY"), ("line", "Every morning the same weather report."),
          ("line", "Every morning it's wrong."),
          ("heading", ("2", "INT. RAY'S KITCHEN - MORNING")),
          ("action", "Ray rinses the mug. A calendar on the wall: every day"),
          ("action", "crossed off in red, up to today."),
          ("cue", "GENE (O.S.)"), ("line", "You in there?")],
    "2": [("action", "GENE (50s), Ray's brother, lets himself in with a spare key."),
          ("cue", "GENE"), ("line", "Truck's making the noise again."),
          ("cue", "RAY"), ("line", "Which noise."), ("cue", "GENE"),
          ("line", "The expensive one."),
          ("heading", ("3", "EXT. COUNTY ROAD - DAY")),
          ("action", "The pickup crawls along the shoulder, hazards blinking."),
          ("action", "Something under the hood goes CLUNK.")],
    "3": [("heading", ("4", "INT. GENE'S GARAGE - DAY")),
          ("action", "Tools hang in outlined shapes on pegboard. One outline is"),
          ("action", "empty. Gene stares at it."),
          ("cue", "GENE"), ("line", "Somebody borrowed my good wrench."),
          ("cue", "RAY"), ("line", "Somebody always borrows your good wrench."),
          ("action", "ROD (30s), Gene's son, rolls out from under a car,"),
          ("action", "holding the wrench.")],
    "4": [("heading", ("5", "INT. GENE'S GARAGE - LATER")),
          ("action", "The hood is up. Three heads lean in."),
          ("cue", "ROD"), ("line", "It's the alternator."),
          ("cue", "GENE"), ("line", "It's never the alternator."),
          ("cue", "ROD"), ("line", "Today it's the alternator."),
          ("action", "Ray says nothing. He's looking at the empty outline.")],
    "5": [("heading", ("6", "EXT. ROD'S DINER - NIGHT")),
          ("action", "A neon sign with two letters burned out. The lot is"),
          ("action", "empty except for the pickup, parked crooked."),
          ("cue", "ROD"), ("line", "We close at ten."),
          ("cue", "RAY"), ("line", "It's ten-oh-five."),
          ("cue", "ROD"), ("line", "Then I guess we're closed."),
          ("action", "He unlocks the door anyway.")],
    "6": [("heading", ("7", "INT. ROD'S DINER - NIGHT")),
          ("action", "Chairs upside down on tables. Rod flips two of them."),
          ("cue", "GENE"), ("line", "Pie?"), ("cue", "ROD"),
          ("line", "Yesterday's."), ("cue", "GENE"), ("line", "Pie."),
          ("action", "Ray looks out the window at the road.")],
    "7": [("heading", ("8", "EXT. LAKE ROAD - NIGHT")),
          ("action", "Headlights sweep over cattails. The radio plays the"),
          ("action", "weather report again."),
          ("cue", "RAY (V.O.)"), ("line", "Clear skies, it says."),
          ("line", "Every single night.")],
    "8": [("heading", ("9", "INT. RAY'S TRUCK - NIGHT")),
          ("action", "Ray drives one-handed. The empty passenger seat holds"),
          ("action", "a folded map and Gene's wrench."),
          ("cue", "RAY"), ("line", "Should have given it back."),
          ("action", "He turns onto a dirt track.")],
    "9": [("heading", ("10", "EXT. BOAT RAMP - DAWN")),
          ("action", "Ray backs the truck to the water's edge and gets out."),
          ("cue", "GENE (O.S.)"), ("line", "Ray!")],
    "10": [("action", "Gene and Rod jog down the ramp, out of breath."),
           ("cue", "GENE"), ("line", "You took my wrench."),
           ("cue", "RAY"), ("line", "You took my weather."),
           ("heading", ("11", "EXT. LAKE - CONTINUOUS")),
           ("action", "The three of them watch the sun come up. Clear skies.")],
}
# Revision BLUE: pages 9 and 10 become one page "9-10"; page 2 gets new text.
BLUE_9_10 = SCRIPT["9"] + SCRIPT["10"][:3] + [
    ("cue", "ROD"), ("line", "Can we all go home now?")] + SCRIPT["10"][3:]
BLUE_2 = SCRIPT["2"][:5] + [("line", "Which noise. There are four.")] + SCRIPT["2"][6:]
# An added scene typed outside the script software (no page number), lined by hand.
INSERT = [
    [("plain", "NEW SCENE - FOLLOWS SCENE 10"),
     ("heading", ("10A", "EXT. BAIT SHOP - DAWN")),
     ("action", "A hand-painted sign: LIVE BAIT, COLD SODA, NO CREDIT."),
     ("action", "Rod buys three sodas with exact change."),
     ("cue", "ROD"), ("line", "Uncle Ray's out at the ramp."),
     ("cue", "CLERK"), ("line", "Again?")],
    [("cue", "ROD"), ("line", "Again."),
     ("action", "He jogs back to Gene's car, sodas sweating in his arms."),
     ("action", "Gene already has the engine running."),
     ("cue", "GENE"), ("line", "Get in. He's had a twenty minute head start."),
     ("action", "Rod gets in. The car pulls out before the door is shut.")],
]

# Shot setups: slate -> (scene, page(s), camera, lens, description, takes, day,
# lines = list of (page, label x index, top fraction, bottom fraction))
SETUPS = {
    "1":  ("1", "1", "A", "35mm", "Sticks - wide. Porch, RAY on the step.", 3, 1),
    "1A": ("1", "1", "B", "85mm", "Sticks - mcu. RAY, radio in frame.", 2, 1),
    "2":  ("2", "1", "A", "28mm", "Dolly - wide. Kitchen, RAY to sink.", 2, 1),
    "2A": ("2", "1-2", "B", "50mm", "Sticks - ms. GENE enters with key.", 3, 1),
    "2B": ("2", "2", "A", "65mm", "Sticks - cu. RAY reacts.", 2, 1),
    "3":  ("3", "2", "A", "24mm", "Car mount - wide. Pickup on shoulder.", 2, 1),
    "4":  ("4", "3", "A", "32mm", "H/H - wide. Garage, GENE at pegboard.", 3, 2),
    "4A": ("4", "3", "B", "75mm", "Sticks - insert. Empty outline.", 1, 2),
    "5":  ("5", "4", "A", "40mm", "S/C - ms. Three heads under the hood.", 2, 2),
    "6":  ("6", "5", "A", "21mm", "Crane - wide. Diner lot, neon sign.", 2, 2),
    "6A": ("6", "5", "B", "50mm", "Sticks - two shot. ROD and RAY at door.", 3, 2),
    "7":  ("7", "6", "A", "35mm", "Sticks - wide. Diner interior.", 2, 3),
    "8":  ("8", "7", "A", "24mm", "Car mount - wide. Lake road.", 1, 3),
    "9":  ("9", "8", "A", "32mm", "Car mount - ms. RAY driving.", 2, 3),
    "10": ("10", "9-10", "A", "18mm", "Sticks - wide. Boat ramp.", 2, 3),
    "10B": ("10", "9-10", "B", "85mm", "Sticks - cu. GENE and ROD arrive.", 2, 3),
}


def setup_rows(slates, day):
    rows = []
    for s in slates:
        sc, _pg, cam, lens, desc, takes, d = SETUPS[s]
        rows.append((s, sc, cam, lens, desc, takes, day or d))
    return rows


# ------------------------------------------------------------------- drawing
def _txt(c, x, y, s, size=10, font="Helvetica", color=black):
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawString(x, y, s)


def facing_page(c, page, sheet, of, scene, rows, rev, date, layout="A",
                wrapped=None):
    """One facing sheet. layout A: rows with 'Scene(s):' and 'Shot on Day';
    layout B: plain rows ('5 1 S/C - ms...'), no per-row scene or day."""
    pg = f"Page: {page} ({sheet} of {of})" if page else f"Page: ({sheet} of {of})"
    _txt(c, W / 2 - 60, H - 50, "Script Facing Page", 14, "Helvetica-Bold")
    _txt(c, W / 2 - 55, H - 68, f"{TITLE} - {rev}", 13, "Helvetica-Bold")
    _txt(c, 40, H - 50, f"Date: {date}")
    _txt(c, W - 170, H - 50, pg)
    _txt(c, W - 170, H - 62, f"Scene: {scene}")
    y = H - 95
    for x, h in ((40, "Slate"), (85, "Take"), (120, "Description"), (330, "CR"),
                 (365, "SR"), (395, "Time"), (430, "Camera Info"), (510, "Comments")):
        _txt(c, x, y, h, 8, "Helvetica-Bold")
    c.line(40, y - 3, W - 40, y - 3)
    y -= 16
    for i, (slate, sc, cam, lens, desc, takes, day) in enumerate(rows):
        top = y
        if layout == "A":
            _txt(c, 42, y, slate, 10, "Helvetica-Bold")
            _txt(c, 90, y, "1")
            _txt(c, 120, y, f"Scene(s): {sc}", 9)
            _txt(c, 120, y - 11, desc, 9)
            _txt(c, 120, y - 22, f"Shot on Day: Day {day}", 8, color=GRAY)
            rows_y = y - 33
        else:
            if wrapped and slate == wrapped[0]:
                _txt(c, 42, y, wrapped[1], 10, "Helvetica-Bold")
                _txt(c, 42, y - 11, wrapped[2], 10, "Helvetica-Bold")
                _txt(c, 90, y, f"1 {desc}", 9)
            else:
                _txt(c, 42, y, slate, 10, "Helvetica-Bold")
                _txt(c, 90, y, f"1 {desc}", 9)
            rows_y = y - 22
        _txt(c, 330, top, f"{cam}0{10 + i}", 9)
        _txt(c, 365, top, str(day), 9)
        _txt(c, 395, top, f"{1 + i}:{15 + 7 * i:02d}", 9)
        _txt(c, 430, top, f"L: {lens}", 8)
        _txt(c, 430, top - 10, "FrR: 24.00", 8)
        for t in range(2, takes + 1):
            _txt(c, 90, rows_y, str(t), 9)
            _txt(c, 395, rows_y, f"{t}:0{t}", 9)
            rows_y -= 12
        y = rows_y - 8
        c.setStrokeColor(GRAY)
        c.line(40, y + 4, W - 40, y + 4)
        c.setStrokeColor(black)


def script_text(c, items, y0=H - 110, x0=110, scene_size=11):  # noqa: ARG001
    """Screenplay text; returns {scene: y of its heading}."""
    y = y0
    heads = {}
    for kind, val in items:
        if kind == "heading":
            sc, txt = val
            heads[sc] = y
            # one string, as screenwriting software writes it: "4   INT. ... 4"
            gap = " " * max(2, 8 - len(sc))
            line = f"{sc}{gap}{txt}"
            _txt(c, 60, y, line.ljust(66) + sc, 11, "Courier")
            y -= 26
        elif kind == "action":
            _txt(c, x0, y, val, 11, "Courier")
            y -= 13
        elif kind == "plain":
            _txt(c, x0, y, val, 11, "Courier-Bold")
            y -= 26
        elif kind == "cue":
            y -= 6
            _txt(c, x0, y, " " * 18 + val, 11, "Courier")
            y -= 13
        elif kind == "line":
            _txt(c, x0, y, " " * 9 + val, 11, "Courier")
            y -= 13
    return heads


def draw_lines(c, labels, top=H - 100, bottom=200, x0=300, step=26, zig=None):
    for i, lab in enumerate(labels):
        cam = SETUPS.get(lab, (None, None, "A"))[2]
        x = x0 + i * step
        c.setStrokeColor(CAM.get(cam, red))
        c.setLineWidth(1)
        c.line(x, top, x, bottom)
        c.line(x - 4, bottom, x + 4, bottom)
    c.setStrokeColor(black)


def lined_page(c, page, rev, items, labels, layout="A", overflow=None,
               take_mark=None, shot_notes=None, trunc=False):
    """Lined page. layout A: page number, title, label pieces, 'Camera Color
    Key', then the script (ScriptE order). layout B: page number, script,
    labels mid-page with shot notes, color key, title at the foot."""
    head = page
    if overflow:
        head += " (con…" if trunc else f" ({overflow})"
    _txt(c, W - 90, H - 40, head, 11, "Courier")
    if layout == "A":
        _txt(c, W / 2 - 50, 30, f"{TITLE} - {rev}", 9, "Courier")
        for i, lab in enumerate(labels):
            _txt(c, 300 + i * 26 - 6, H - 92, lab, 6, color=GRAY)
        if take_mark:
            _txt(c, 300 - 20, H - 260, take_mark, 12, color=red)
        _txt(c, W / 2 - 60, 45, "Camera Color Key: A -", 7)
        _txt(c, W / 2 + 30, 45, "B -", 7)
        if items:
            script_text(c, items)
        draw_lines(c, labels)
    else:
        script_text(c, items, scene_size=12)
        for i, lab in enumerate(labels):
            _txt(c, 300 + i * 30 - 6, H - 330, lab, 9, color=GRAY)
            if shot_notes and lab in shot_notes:
                _txt(c, 300 + i * 30 - 6, H - 338, shot_notes[lab], 7, color=GRAY)
        _txt(c, W / 2 - 60, 45, "Camera Color Key: A -", 7)
        _txt(c, W / 2 - 50, 30, f"{TITLE} - {rev}", 9, "Courier")
        draw_lines(c, labels, top=H - 342, step=30)


def report(c, kind, day, unit, date, setups, revised=False, rolls=None):
    t = "DAILY PROGRESS REPORT" if kind == "pr" else "EDITOR LOG"
    if revised:
        t += " (REVISED)"
    _txt(c, 40, H - 50, t, 14, "Helvetica-Bold")
    _txt(c, 40, H - 68, TITLE, 11)
    _txt(c, 40, H - 84, f"Date:{date} Day {day} - {unit}", 10)
    y = H - 120
    if kind == "pr":
        for label in ("Scenes", "Pages", "Setups", "Cam Rolls"):
            _txt(c, 40, y, f"{label}:", 9)
            if label == "Cam Rolls" and rolls:
                _txt(c, 120, y, rolls, 9)
            y -= 12
        y -= 8
        _txt(c, 40, y, "SETUPS", 9, "Helvetica-Bold")
        y -= 13
        for n, s in enumerate(setups, 1):
            _txt(c, 40, y, f"{n} {s}", 9)
            y -= 12
    else:
        _txt(c, 40, y, "Slate Take Time Notes", 9, "Helvetica-Bold")
        y -= 13
        for s in setups:
            _txt(c, 40, y, f"{s} 1 0:45 good", 9)
            y -= 12


def save(name, pages):
    """pages: list of callables taking a canvas."""
    os.makedirs(OUT, exist_ok=True)
    c = canvas.Canvas(os.path.join(OUT, name), pagesize=letter)
    c.setTitle("")
    c.setAuthor("")
    c.setCreator("make_fixtures.py")
    c.setProducer("make_fixtures.py")
    for draw in pages:
        draw(c)
        c.showPage()
    c.save()


def scanned_page(seed, lines_text):
    """An image-only page (a photocopier scan): no text layer at all."""
    rnd = random.Random(seed)
    img = Image.new("L", (850, 1100), 245)
    d = ImageDraw.Draw(img)
    y = 120
    for s in lines_text:
        d.text((150, y), s, fill=40)
        y += 22
    for i in range(3):
        x = 420 + i * 40
        d.line((x, 140, x + rnd.randint(-3, 3), 700), fill=60, width=3)
    for _ in range(4000):
        d.point((rnd.randrange(850), rnd.randrange(1100)), fill=rnd.randint(150, 230))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)

    def draw(c):
        c.drawImage(ImageReader(buf), 0, 0, W, H)
    return draw


# ------------------------------------------------------------- the deliveries
def day(n, unit="Main Unit"):
    return f"MY_FILM_Script_Notes_Day_{n}_{unit.replace(' ', '_')}.pdf"


def build():
    P = lambda f, *a, **k: (lambda c: f(c, *a, **k))
    WHITE = "WHITE"
    # Day 1: pages 1-2. Page 2 is a continuation of scene 2 (setup 2A
    # carries over from page 1).
    save(day(1), [
        P(report, "pr", 1, "Main Unit", "11/02/26", ["1", "1A", "2", "2A", "2B", "3"]),
        P(report, "log", 1, "Main Unit", "11/02/26", ["1", "1A", "2", "2A", "2B", "3"]),
        P(facing_page, "1", 1, 1, "1", setup_rows(["1", "1A", "2", "2A"], 1), WHITE, "11/02/26"),
        P(lined_page, "1", WHITE, SCRIPT["1"], ["1", "1A", "2", "2A"]),
        P(facing_page, "2", 1, 1, "2", setup_rows(["2B", "3"], 1), WHITE, "11/02/26"),
        P(lined_page, "2", WHITE, SCRIPT["2"], ["2A", "2B", "3"]),
    ])
    # Day 2: pages 3-5, a "(cont)" sheet for page 5, a take mark drawn larger
    # than the labels on page 3, and an extra scene with no script page.
    save(day(2), [
        P(report, "pr", 2, "Main Unit", "11/03/26", ["4", "4A", "5", "6", "6A", "10", "X200"]),
        P(report, "log", 2, "Main Unit", "11/03/26", ["4", "4A", "5", "6", "6A"]),
        P(facing_page, "3", 1, 1, "4", setup_rows(["4", "4A"], 2), WHITE, "11/03/26"),
        P(lined_page, "3", WHITE, SCRIPT["3"], ["4", "4A"], take_mark="3"),
        P(facing_page, "4", 1, 1, "5", setup_rows(["5"], 2), WHITE, "11/03/26"),
        P(lined_page, "4", WHITE, SCRIPT["4"], ["5"]),
        P(facing_page, "5", 1, 2, "6", setup_rows(["6"], 2), WHITE, "11/03/26"),
        P(facing_page, "5", 2, 2, "6", setup_rows(["6A"], 2), WHITE, "11/03/26"),
        P(lined_page, "5", WHITE, SCRIPT["5"], ["6"]),
        P(lined_page, "5", WHITE, [], ["6A"], overflow="cont"),
        # Scene 10's master, shot early on the WHITE pages 9 and 10 (the BLUE
        # revision later merges them into "9-10").
        P(facing_page, "9", 1, 1, "10", setup_rows(["10"], 2), WHITE, "11/03/26"),
        P(lined_page, "9", WHITE, SCRIPT["9"], ["10"]),
        P(lined_page, "10", WHITE, SCRIPT["10"], ["10"]),
        P(facing_page, None, 1, 1, "200",
          [("X200", "200", "A", "16mm", "Drone - wide. Town at dawn.", 2, 2)], WHITE, "11/03/26"),
        P(lambda c: (_txt(c, 60, H - 60, "200      ESTABLISHING SHOTS      200", 11, "Courier"),
                     _txt(c, W / 2 - 50, 30, f"{TITLE} - {WHITE}", 9, "Courier"))),
    ])
    # Revised progress report for Day 2, delivered on its own.
    save("MY_FILM_Progress_Report_Day_2_Main_Unit_Rev_001.pdf", [
        P(report, "pr", 2, "Main Unit", "11/03/26", ["4", "4A", "5", "6", "6A", "10", "X200",
                                                     "6B"], revised=True)])
    # (the revised report adds a setup the original missed)
    # Day 3: BLUE revision arrives. Page 2 re-lined on BLUE with its lines
    # dropped for 2B (re-shot later); pages 6-8 WHITE; pages 9 and 10 merged
    # into "9-10" on BLUE.
    BLUE = "BLUE"
    save(day(3), [
        P(report, "pr", 3, "Main Unit", "11/04/26", ["7", "8", "9", "10", "10B"]),
        P(report, "log", 3, "Main Unit", "11/04/26", ["7", "8", "9", "10", "10B"]),
        P(facing_page, "6", 1, 1, "7", setup_rows(["7"], 3), WHITE, "11/04/26"),
        P(lined_page, "6", WHITE, SCRIPT["6"], ["7"]),
        P(facing_page, "7", 1, 1, "8", setup_rows(["8"], 3), WHITE, "11/04/26"),
        P(lined_page, "7", WHITE, SCRIPT["7"], ["8"]),
        P(facing_page, "8", 1, 1, "9", setup_rows(["9"], 3), WHITE, "11/04/26"),
        P(lined_page, "8", WHITE, SCRIPT["8"], ["9"]),
        P(facing_page, "9-10", 1, 1, "10", setup_rows(["10", "10B"], 3), BLUE, "11/04/26"),
        P(lined_page, "9-10", BLUE, BLUE_9_10, ["10", "10B"]),
    ])
    # Day 4: a second unit shoots too. The delivery opens with an All Units
    # progress report (camera rolls given as ranges), then the main unit's
    # reports and pages, then the second unit's reports and pages.
    SETUPS["X13"] = ("13", "12", "A", "50mm", "Sticks - wide. Empty field, truck.", 2, 4)
    SETUPS["X13A"] = ("13", "12", "B", "135mm", "Sticks - insert. Tire tracks.", 1, 4)
    page12 = [("heading", ("13", "EXT. FIELD - DAY")),
              ("action", "The pickup sits in tall grass, door open, radio on."),
              ("action", "Tire tracks lead back toward the road.")]
    save("MY_FILM_Script_Notes_Day_4_All_Units.pdf", [
        P(report, "pr", 4, "All Units", "11/05/26", ["2B", "2C", "X13", "X13A"],
          rolls="A20-A22 B9-B11"),
        P(report, "pr", 4, "Main Unit", "11/05/26", ["2B", "2C"], rolls="A20-A21 B9-B10"),
        P(report, "log", 4, "Main Unit", "11/05/26", ["2B", "2C"]),
        P(facing_page, "2", 1, 1, "2",
          setup_rows(["2B"], 4) + [("2C", "2", "B", "100mm", "Sticks - insert. Spare key.", 2, 4)],
          BLUE, "11/05/26"),
        P(lined_page, "2", BLUE, BLUE_2, ["2A", "2B", "2C", "3"]),
        P(report, "pr", 4, "Second Unit", "11/05/26", ["X13", "X13A"], rolls="A22 B11"),
        P(report, "log", 4, "Second Unit", "11/05/26", ["X13", "X13A"]),
        P(facing_page, "12", 1, 1, "13", setup_rows(["X13", "X13A"], 4), BLUE, "11/05/26"),
        P(lined_page, "12", BLUE, page12, ["X13", "X13A"]),
    ])
    # Day 5: the added scene 10A, typed outside the script software and lined
    # by hand: no page number, labels only as handwriting-recognition text
    # ("IOA" for 10A, "IOAB" for 10AB).
    def insert_page(items, marks):
        def draw(c):
            script_text(c, items, y0=H - 80)
            for i, m in enumerate(marks):
                _txt(c, 300 + i * 30, H - 50, m, 5, color=Color(0.2, 0.2, 0.6))
            draw_lines(c, ["10A", "10AB"][:len(marks)], top=H - 60, bottom=300, step=30)
        return draw
    SETUPS["10A"] = ("10A", "", "A", "35mm", "Sticks - wide. Bait shop counter.", 2, 5)
    SETUPS["10AB"] = ("10A", "", "B", "50mm", "Sticks - ms. ROD with sodas.", 2, 5)
    SETUPS["10AC"] = ("10A", "", "A", "85mm", "Sticks - cu. CLERK.", 1, 6)
    save(day(5), [
        P(report, "pr", 5, "Main Unit", "11/06/26", ["10A", "10AB"]),
        P(facing_page, "9-10", 1, 1, "10A", setup_rows(["10A", "10AB"], 5), BLUE, "11/06/26"),
        insert_page(INSERT[0], ["IOA", "IOAB"]),
        insert_page(INSERT[1], ["IOA", "IOAB"]),
    ])
    # Day 6: the same insert re-lined with one more setup (10AC).
    save(day(6), [
        P(report, "pr", 6, "Main Unit", "11/07/26", ["10AC"]),
        P(facing_page, "9-10", 1, 1, "10A", setup_rows(["10AC"], 6), BLUE, "11/07/26"),
        insert_page(INSERT[0], ["IOA", "IOAB", "IOAC"]),
        insert_page(INSERT[1], ["IOA", "IOAB"]),
    ])
    # A second layout: plain facing rows (no "Scene(s):"), descriptions
    # starting "S/C" / "H/H", a slate wrapped in the Slate column, labels
    # mid-page with smaller shot notes under them, the title at the foot,
    # and a truncated "(con…" overflow header.
    SETUPS["V12PLATE"] = ("12", "11", "A", "24mm", "Sticks - plate. Empty lake.", 1, 7)
    SETUPS["12"] = ("12", "11", "A", "40mm", "S/C - ms. RAY on the dock.", 2, 7)
    SETUPS["12A"] = ("12", "11", "B", "85mm", "H/H - two shot. GENE and ROD.", 2, 7)
    page11 = [("heading", ("12", "EXT. DOCK - MORNING")),
              ("action", "Ray sits with his feet over the water."),
              ("cue", "GENE"), ("line", "You want a ride home?"),
              ("cue", "RAY"), ("line", "In a minute.")]
    save("MY_FILM_Other_Layout_Day_7_Main_Unit.pdf", [
        P(report, "pr", 7, "Main Unit", "11/08/26", ["12", "12A", "V12PLATE"]),
        P(facing_page, "11", 1, 1, "12", setup_rows(["12", "12A", "V12PLATE"], 7), "GREEN",
          "11/08/26", layout="B", wrapped=("V12PLATE", "V12PLAT", "E")),
        P(lined_page, "11", "GREEN", page11, ["12", "12A", "V12PLATE"], layout="B",
          shot_notes={"12A": "M2S"}),
        P(lined_page, "11", "GREEN", page11[:2], ["12A"], layout="B", overflow="cont",
          trunc=True),
    ])
    # Scanned paperwork: two image-only pages.
    save("MY_FILM_Scanned_Pages_Day_8.pdf", [
        scanned_page(1, ["13   EXT. FIELD - DAY", "", "The truck sits in tall grass."]),
        scanned_page(2, ["Slate 13  Take 1  wide", "Slate 13A Take 2  cu"]),
        scanned_page(3, ["14   INT. TRUCK CAB - DAY", "", "Gene finds the map."]),
        scanned_page(4, ["Slate 14  Take 1  ms"]),
    ])


if __name__ == "__main__":
    build()
    print("Wrote", len(os.listdir(OUT)), "files to", OUT)
