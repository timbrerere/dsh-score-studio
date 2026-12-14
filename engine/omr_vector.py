"""Vector-first Optical Music Recognition.

Engravers keep the geometry of a score: staff lines, stems and noteheads are
lines / curves, and most notation software draws noteheads either as music-font
glyphs (MuseScore → SMuFL, Sibelius → Opus) or as small filled paths (printed
PDFs).  This module reads that geometry directly, which is much more accurate
than rasterising a vector PDF and guessing pixel blobs again.

Pipeline
--------
1. primitives  : staff lines, barlines, glyphs and small filled paths
2. staves      : groups of five evenly spaced horizontal lines
3. systems     : staves sharing a barline range
4. measures    : vertical barlines spanning the system
5. symbols     : clefs, key signature, time signature, notes, rests, dots
6. events      : per-staff voices, absolute quarter-note onsets

Everything that cannot be decided is marked with low confidence and a warning;
nothing is silently invented.
"""

from __future__ import annotations

import collections
import math
import os
import re
import sys

import pymupdf

from score_model import (ScoreBuilder, STEP_NAMES, VOICE_LABELS, INSTRUMENTS,
                         midi_from_step, key_alter_for, classify_label)

# --------------------------------------------------------------------------
# Music fonts
# --------------------------------------------------------------------------

SMUFL_FONTS = ("leland", "bravura", "petaluma", "emmentaler", "maestro",
               "sebastian", "musejazz", "gonville", "fravura", "gootville")
OPUS_FONTS = ("opusstd", "opusspecialstd", "opustextstd", "opusspecialextrastd")

SMUFL_NOTEHEAD = {
    0xE0A0: "whole", 0xE0A1: "whole", 0xE0A2: "whole",
    0xE0A3: "half",
    0xE0A4: "black",
    0xE0A9: "black",
    0xE0B2: "black",  # cross / percussion notehead
    0xE0B3: "black",
}
SMUFL_REST = {
    0xE4E3: "whole", 0xE4E4: "half", 0xE4E5: "quarter",
    0xE4E6: "8th", 0xE4E7: "16th", 0xE4E8: "32nd", 0xE4E9: "64th",
}
SMUFL_ACCIDENTAL = {
    0xE260: "flat", 0xE261: "natural", 0xE262: "sharp",
    0xE263: "doubleflat", 0xE264: "doublesharp",
}
SMUFL_CLEF = {
    0xE050: "treble", 0xE051: "treble8va", 0xE052: "treble8vb",
    0xE05C: "alto", 0xE05D: "tenor", 0xE05E: "soprano",
    0xE062: "bass", 0xE063: "bass8vb", 0xE064: "bass8va",
}
SMUFL_FLAG = {
    0xE240: (1, "up"), 0xE241: (1, "down"),
    0xE242: (2, "up"), 0xE243: (2, "down"),
    0xE244: (3, "up"), 0xE245: (3, "down"),
    0xE246: (4, "up"), 0xE247: (4, "down"),
}
SMUFL_DOT = 0xE1E7
SMUFL_BREATH = {0xE4CE, 0xE4CF, 0xE4D0}

# Sibelius "Opus" music font encoding.  Verified against rendered glyphs from a
# Sibelius 24 PDF (测试 B): clefs, noteheads, rests and accidentals.
OPUS_MAP = {
    0x0026: ("clef", "treble"),
    0x003F: ("clef", "bass"),
    0x2039: ("clef", "treble8vb"),
    0x00A2: ("clef", "bass8vb"),
    0x0153: ("notehead", "black"),
    0x02D9: ("notehead", "half"),
    0x0077: ("notehead", "whole"),
    0x004A: ("notehead", "half"),
    0x0023: ("accidental", "sharp"),
    0x0062: ("accidental", "flat"),
    0x2211: ("rest", "half"),
    0x00D3: ("rest", "whole"),
    0x0152: ("rest", "quarter"),
    0x006A: ("rest", "8th"),
    0x2030: ("rest", "16th"),
    0x0020: ("rest", "quarter"),
}
OPUS_DYNAMIC = {0x0066: "f", 0x006D: "mf", 0x0070: "p", 0x0071: "p"}

REST_BEATS = {"whole": 4.0, "half": 2.0, "quarter": 1.0, "8th": 0.5, "16th": 0.25, "32nd": 0.125, "64th": 0.0625}
TYPE_BEATS = {"whole": 4.0, "half": 2.0, "quarter": 1.0, "8th": 0.5, "16th": 0.25, "32nd": 0.125}

# bottom staff line (line 1) for each clef, as (letter, octave)
CLEF_BOTTOM = {
    "treble": ("E", 4),
    "treble8vb": ("E", 3),
    "treble8va": ("E", 5),
    "bass": ("G", 2),
    "bass8vb": ("G", 1),
    "bass8va": ("G", 3),
    "alto": ("F", 3),
    "tenor": ("D", 3),
    "soprano": ("C", 4),
    "percussion": ("E", 4),
}

DYNAMIC_TEXT = re.compile(r"^(ppp|pp|p|mp|mf|f|ff|fff|sfz|fp|sf|rfz|pf|fz)$")
TEMPO_TEXT = re.compile(r"([♩♪♫𝅗𝅥]|\bq\b)?\s*[=≈]\s*(\d{2,3})")


# --------------------------------------------------------------------------
# Primitive extraction
# --------------------------------------------------------------------------


def flush_subpath(paths, points, fill, is_white):
    """Add one sub-path of a compound drawing as its own path entry."""
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    if len(xs) < 3:
        return
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = x1 - x0, y1 - y0
    if w < 0.8 or h < 0.8 or w > 40 or h > 30:
        return
    paths.append({
        "bbox": (x0, y0, x1, y1), "w": w, "h": h, "items": len(points),
        "fill": fill, "color": None, "width": 0, "curves": 0,
        "pts": [(round(p.x, 2), round(p.y, 2)) for p in points[:200]],
    })


class PagePrimitives:
    def __init__(self, page, page_no):
        self.page = page
        self.page_no = page_no
        self.hlines = []      # (x0, x1, y, width)
        self.vlines = []      # (x, y0, y1, width)
        self.glyphs = []      # dicts
        self.paths = []       # filled / stroked small paths
        self.curves = []      # slurs, ties, hairpins
        self.braces = []      # (x, y0, y1)
        self.spans = []       # text runs with bbox (labels, lyrics, tempo)
        self._read()

    def _read(self):
        page = self.page
        white_rects = []
        raw_drawings = []
        for drawing in page.get_drawings():
            fill = drawing.get("fill")
            color = drawing.get("color")
            width = drawing.get("width") or 0
            items = drawing.get("items", [])
            xs, ys = [], []
            for item in items:
                kind = item[0]
                if kind == "l":
                    p1, p2 = item[1], item[2]
                    if abs(p1.y - p2.y) < 0.45 and abs(p1.x - p2.x) > 8:
                        raw_drawings.append(("h", min(p1.x, p2.x), max(p1.x, p2.x),
                                             (p1.y + p2.y) / 2, width, color, fill))
                    elif abs(p1.x - p2.x) < 0.45 and abs(p1.y - p2.y) > 6:
                        raw_drawings.append(("v", (p1.x + p2.x) / 2, min(p1.y, p2.y),
                                             max(p1.y, p2.y), width, color, fill))
                if kind == "re":
                    rect = item[1]
                    xs += [rect.x0, rect.x1]
                    ys += [rect.y0, rect.y1]
                    if rect.width > 8 and rect.height < 1.6:
                        raw_drawings.append(("h", rect.x0, rect.x1,
                                             (rect.y0 + rect.y1) / 2, rect.height, color, fill))
                    elif rect.height > 6 and rect.width < 1.6:
                        raw_drawings.append(("v", (rect.x0 + rect.x1) / 2, rect.y0,
                                             rect.y1, rect.width, color, fill))
                for point in item[1:]:
                    if hasattr(point, "x"):
                        xs.append(point.x)
                        ys.append(point.y)
                    elif isinstance(point, pymupdf.Rect):
                        xs += [point.x0, point.x1]
                        ys += [point.y0, point.y1]
            if xs and ys:
                bbox = (min(xs), min(ys), max(xs), max(ys))
                is_white = bool(fill) and all(c > 0.92 for c in fill)
                page_area = page.rect.width * page.rect.height
                area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                if is_white and 800 < area < page_area * 0.6:
                    white_rects.append(bbox)
                entry = {
                    "bbox": bbox,
                    "w": bbox[2] - bbox[0],
                    "h": bbox[3] - bbox[1],
                    "items": len(items),
                    "fill": fill,
                    "color": color,
                    "width": width,
                    "curves": sum(1 for i in items if i[0] in ("c", "qu")),
                }
                if fill is not None and not is_white:
                    self.paths.append(entry)
                # print-to-PDF exporters often merge a whole system into one
                # path: split it back into sub-paths, otherwise every notehead
                # except a handful is invisible to the notehead detector
                if len(items) > 12 and (bbox[2] - bbox[0]) > 60:
                    sub = []
                    for item in items:
                        if item[0] in ("m", "re") and sub:
                            flush_subpath(self.paths, sub, fill, is_white)
                            sub = []
                        for point in item[1:]:
                            if hasattr(point, "x"):
                                sub.append(point)
                            elif isinstance(point, pymupdf.Rect):
                                sub += [pymupdf.Point(point.x0, point.y0),
                                        pymupdf.Point(point.x1, point.y1)]
                    if sub:
                        flush_subpath(self.paths, sub, fill, is_white)
                if entry["curves"] and entry["fill"] is not None and entry["w"] > 6 and entry["h"] < 8:
                    self.curves.append(entry)
                if entry["h"] > 24 and entry["w"] > 8 and entry["w"] < 16 and fill is not None:
                    self.braces.append(entry)

        def masked(x, y):
            for x0, y0, x1, y1 in white_rects:
                if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                    return True
            return False

        for kind, a, b, c, width, color, fill in raw_drawings:
            if kind == "h":
                if masked((a + b) / 2, c):
                    continue
                self.hlines.append((a, b, c, width))
            else:
                if masked(a, (b + c) / 2):
                    continue
                self.vlines.append((a, b, c, width))

        # text glyphs
        raw = page.get_text("rawdict")
        for block in raw.get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    font = span.get("font", "")
                    size = span.get("size", 10)
                    chars = span.get("chars", [])
                    text = "".join(ch.get("c", "") for ch in chars).strip()
                    if not text:
                        continue
                    if masked(span["bbox"][0], span["bbox"][1]):
                        continue
                    self.spans.append({
                        "text": text,
                        "font": font,
                        "size": size,
                        "bbox": tuple(span["bbox"]),
                        "origin": tuple(span.get("origin", (span["bbox"][0], span["bbox"][3]))),
                        "chars": [{"text": ch.get("c", ""), "cp": ord(ch.get("c", " ")[0]),
                                   "x": ch["origin"][0], "y": ch["origin"][1],
                                   "bbox": tuple(ch["bbox"])} for ch in chars],
                    })
                    for ch in chars:
                        text = ch.get("c", "")
                        if not text:
                            continue
                        if masked(ch["origin"][0], ch["origin"][1]):
                            continue
                        self.glyphs.append({
                            "text": text,
                            "cp": ord(text[0]),
                            "font": font,
                            "size": size,
                            "x": ch["origin"][0],
                            "y": ch["origin"][1],
                            "bbox": tuple(ch["bbox"]),
                            "flags": span.get("flags", 0),
                        })

    def music_font(self, glyph):
        font = glyph["font"].lower()
        return any(f in font for f in SMUFL_FONTS + OPUS_FONTS) or 0xE000 <= glyph["cp"] <= 0xF8FF


# --------------------------------------------------------------------------
# Staff / system / measure detection
# --------------------------------------------------------------------------

def _merge_intervals(intervals, gap=3.0):
    if not intervals:
        return []
    intervals = sorted(intervals)
    out = [list(intervals[0])]
    for lo, hi in intervals[1:]:
        if lo <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def detect_staves(prims):
    """Return staves sorted top-to-bottom, each with five line y's."""
    # cluster horizontal lines into levels; separate by x overlap
    lines = sorted(prims.hlines, key=lambda t: (t[2], t[0]))
    levels = []
    for x0, x1, y, width in lines:
        placed = False
        for level in levels:
            if abs(level["y"] - y) <= 0.8:
                level["segs"].append((x0, x1))
                level["y"] = (level["y"] * level["n"] + y) / (level["n"] + 1)
                level["n"] += 1
                placed = True
                break
        if not placed:
            levels.append({"y": y, "segs": [(x0, x1)], "n": 1})
    for level in levels:
        merged = _merge_intervals(level["segs"], gap=6)
        level["x0"] = min(a for a, b in merged)
        level["x1"] = max(b for a, b in merged)
        level["length"] = sum(b - a for a, b in merged)
        level["segments"] = merged
    # keep real staff lines: long enough and roughly horizontal
    levels = [l for l in levels if l["length"] > 80 and l["x1"] - l["x0"] > 100]
    levels.sort(key=lambda l: l["y"])

    staves = []
    used = set()
    for i, level in enumerate(levels):
        if i in used:
            continue
        group = [i]
        step = None
        for j in range(i + 1, len(levels)):
            if j in used:
                continue
            dy = levels[j]["y"] - levels[group[-1]]["y"]
            if step is None:
                if 2.5 <= dy <= 10.0:
                    step = dy
                    group.append(j)
                elif dy > 10.0:
                    break
            else:
                if abs(dy - step) <= 0.7:
                    group.append(j)
                elif dy > step + 0.7:
                    break
            if len(group) == 5:
                break
        if len(group) == 5:
            ys = [levels[k]["y"] for k in group]
            gaps = [ys[k + 1] - ys[k] for k in range(4)]
            if max(gaps) - min(gaps) <= 0.9:
                xs0 = max(levels[k]["x0"] for k in group)
                xs1 = min(levels[k]["x1"] for k in group)
                if xs1 - xs0 > 80:
                    staves.append({
                        "ys": ys,
                        "y0": ys[0], "y1": ys[4],
                        "space": sum(gaps) / 4,
                        "x0": xs0, "x1": xs1,
                        "lines": [levels[k] for k in group],
                    })
                    used.update(group)
    staves.sort(key=lambda s: (round(s["y0"]), s["x0"]))
    return staves


def _staff_barlines(prims, staff):
    space = staff["space"]
    xs = []
    for x, vy0, vy1, width in prims.vlines:
        if not (staff["x0"] - 6 <= x <= staff["x1"] + 6):
            continue
        if width > 3.0:
            continue
        if vy0 > staff["y0"] + space * 0.6 or vy1 < staff["y1"] - space * 0.6:
            continue
        xs.append(x)
    merged = []
    for x in sorted(xs):
        if merged and x - merged[-1] < 14.0:
            continue
        merged.append(x)
    return merged


def group_systems(prims, staves):
    """Group staves into systems by shared measure positions.

    A system is a vertical stack of staves whose barlines line up.  This holds
    for choir + piano layouts, where a single system line joins several parts of
    different sizes, and avoids merging two separate systems just because they
    are printed close together.
    """
    for staff in staves:
        staff["_bars"] = _staff_barlines(prims, staff) if prims is not None else []
    systems = []
    for staff in sorted(staves, key=lambda s: (s["y0"], s["x0"])):
        placed = False
        if systems:
            last = systems[-1]["staves"][-1]
            gap = staff["y0"] - last["y1"]
            overlap = min(last["x1"], staff["x1"]) - max(last["x0"], staff["x0"])
            width = min(last["x1"] - last["x0"], staff["x1"] - staff["x0"])
            common = len({round(x) for x in last["_bars"]} & {round(x) for x in staff["_bars"]})
            if gap < staff["space"] * 16 and overlap > 0.5 * width and common >= 2:
                systems[-1]["staves"].append(staff)
                placed = True
        if not placed:
            systems.append({"staves": [staff]})
    for system in systems:
        for staff in system["staves"]:
            staff.pop("_bars", None)
        system["y0"] = min(s["y0"] for s in system["staves"])
        system["y1"] = max(s["y1"] for s in system["staves"])
        system["x0"] = min(s["x0"] for s in system["staves"])
        system["x1"] = max(s["x1"] for s in system["staves"])
    systems.sort(key=lambda s: (round(s["y0"]), s["x0"]))
    return systems


def detect_barlines(prims, system):
    """Measure separators: a line covering a staff from its top line to bottom.

    MuseScore/Sibelius usually draw one barline segment per staff instead of a
    single system-spanning line, so accept an x that appears on most staves.
    Stems are excluded by requiring the segment to start at the top staff line
    and reach the bottom line.
    """
    staves = system["staves"]
    votes = collections.Counter()
    examples = {}
    for staff in staves:
        space = staff["space"]
        for x, vy0, vy1, width in prims.vlines:
            if not (staff["x0"] - 6 <= x <= staff["x1"] + 6):
                continue
            if width > 3.0:
                continue
            if vy0 > staff["y0"] + space * 0.6 or vy1 < staff["y1"] - space * 0.6:
                continue
            key = round(x / 1.5)
            votes[key] += 1
            examples.setdefault(key, x)
    threshold = 1 if len(staves) == 1 else max(2, (len(staves) + 1) // 2)
    xs = sorted(examples[key] for key, count in votes.items() if count >= threshold)
    merged = []
    for x in xs:
        if merged and x - merged[-1] < 14.0:
            continue
        merged.append(x)
    return merged


# --------------------------------------------------------------------------
# Symbol classification
# --------------------------------------------------------------------------

def classify_glyph(prims, glyph, staff):
    """Return (kind, detail) for a music-font glyph, or None."""
    cp = glyph["cp"]
    font = glyph["font"].lower()
    is_smufl = any(f in font for f in SMUFL_FONTS)
    if any(f in font for f in OPUS_FONTS) and cp in OPUS_MAP:
        return OPUS_MAP[cp]
    if is_smufl or cp in SMUFL_NOTEHEAD:
        if cp in SMUFL_NOTEHEAD:
            return "notehead", SMUFL_NOTEHEAD[cp]
        if cp in SMUFL_REST:
            return "rest", SMUFL_REST[cp]
        if cp in SMUFL_ACCIDENTAL:
            return "accidental", SMUFL_ACCIDENTAL[cp]
        if cp in SMUFL_CLEF:
            return "clef", SMUFL_CLEF[cp]
        if cp in SMUFL_FLAG:
            return "flag", SMUFL_FLAG[cp]
        if cp == SMUFL_DOT:
            return "dot", None
    return None


def glyph_profile(prims, glyph):
    """Rasterise one glyph and describe its shape (unknown font encodings)."""
    key = (glyph["font"], glyph["cp"], round(glyph["size"], 1))
    cache = prims.__dict__.setdefault("_profile_cache", {})
    if key in cache:
        return cache[key]
    size = glyph["size"]
    x, y = glyph["x"], glyph["y"]
    clip = pymupdf.Rect(x - size * 1.3, y - size * 1.7, x + size * 1.6, y + size * 0.9)
    try:
        pix = prims.page.get_pixmap(clip=clip, dpi=300, alpha=False)
        w, h, n = pix.width, pix.height, pix.n
        samples = pix.samples
        grid = [[samples[(row * w + col) * n] < 110 for col in range(w)] for row in range(h)]
        # erase staff lines / barlines that cross the glyph box
        for row in range(h):
            if sum(grid[row]) > w * 0.55:
                grid[row] = [False] * w
        for col in range(w):
            if sum(grid[r][col] for r in range(h)) > h * 0.55:
                for r in range(h):
                    grid[r][col] = False
        rows = [sum(row) for row in grid]
        cols = [sum(grid[r][c] for r in range(h)) for c in range(w)]
        ys = [i for i, v in enumerate(rows) if v]
        xs = [i for i, v in enumerate(cols) if v]
        if ys and xs:
            bw = (xs[-1] - xs[0] + 1) / w * clip.width
            bh = (ys[-1] - ys[0] + 1) / h * clip.height
            centre = (ys[0] + ys[-1]) // 2
            centre_ink = rows[centre] / max(xs[-1] - xs[0] + 1, 1)
            top_ink = rows[ys[0]] / max(xs[-1] - xs[0] + 1, 1)
            bottom_ink = rows[ys[-1]] / max(xs[-1] - xs[0] + 1, 1)
        else:
            bw = bh = centre_ink = top_ink = bottom_ink = 0
        ink = sum(rows) / max(w * h, 1)
        profile = {
            "ink": ink, "bw": bw, "bh": bh,
            "solid_center": centre_ink > 0.4,
            "symmetric": abs(top_ink - bottom_ink) < 0.15,
            "w": w, "h": h,
        }
    except Exception:
        profile = {"ink": 0.2, "bw": size * 0.6, "bh": size * 0.5, "solid_center": True,
                   "symmetric": True, "w": 1, "h": 1}
    cache[key] = profile
    return profile


def classify_unknown(prims, glyph, staff):
    """Classify a glyph from a font we do not have a table for (Sibelius Opus)."""
    profile = glyph_profile(prims, glyph)
    space = staff["space"] if staff else 6
    rel = (glyph["y"] - staff["y1"]) / space if staff else 0
    bh = profile["bh"] / space
    bw = profile["bw"] / space
    ink = profile["ink"]
    if 0.75 <= bh <= 1.35 and 0.8 <= bw <= 1.6:
        if ink > 0.42:
            return "notehead", "black"
        if ink > 0.18:
            return "notehead", "half" if profile["solid_center"] else "whole"
        return "notehead", "whole"
    if 1.6 <= bh <= 3.2 and bw <= 1.4 and -2.5 <= rel <= 2.5:
        return "rest", "quarter"
    if bh >= 3.2 and bw >= 1.2:
        return "clef", None
    if 0.5 <= bh <= 1.0 and 0.4 <= bw <= 0.9:
        return "dot", None
    if 1.2 <= bh <= 2.4 and bw <= 1.1:
        return "rest", "eighth"
    return None


# --------------------------------------------------------------------------
# Page recognition
# --------------------------------------------------------------------------

def _nearest_staff(staves, glyph):
    best = None
    for staff in staves:
        if staff["x0"] - 8 <= glyph["x"] <= staff["x1"] + 8 and staff["y0"] - staff["space"] * 3 <= glyph["y"] <= staff["y1"] + staff["space"] * 3:
            distance = 0 if staff["y0"] <= glyph["y"] <= staff["y1"] else min(abs(glyph["y"] - staff["y0"]), abs(glyph["y"] - staff["y1"]))
            if best is None or distance < best[0]:
                best = (distance, staff)
    return best[1] if best else None


def _pitch_from_y(y, staff, clef, fifths, explicit_alter=0):
    """Diatonic pitch for a symbol whose vertical centre is ``y``."""
    bottom_letter, bottom_octave = CLEF_BOTTOM.get(clef, ("E", 4))
    steps = round((staff["y1"] - y) / (staff["space"] / 2))
    letter_index = STEP_NAMES.index(bottom_letter) + steps
    octave = bottom_octave + letter_index // 7
    letter = STEP_NAMES[letter_index % 7]
    alter = explicit_alter if explicit_alter else key_alter_for(letter, fifths)
    return midi_from_step(letter, octave, alter), letter, alter, octave


def _staff_clef(prims, staff):
    """Read the clef glyph at the start of a staff."""
    candidates = []
    for glyph in prims.glyphs:
        if not prims.music_font(glyph):
            continue
        if not (staff["x0"] - 1.5 <= glyph["x"] <= staff["x0"] + staff["space"] * 8):
            continue
        if not (staff["y0"] - staff["space"] * 4.2 <= glyph["y"] <= staff["y1"] + staff["space"] * 4.2):
            continue
        kind = classify_glyph(prims, glyph, staff)
        if kind and kind[0] == "clef":
            candidates.append((glyph["x"], glyph, kind[1]))
        else:
            profile = glyph_profile(prims, glyph)
            if profile["bh"] >= staff["space"] * 2.6 and profile["bw"] >= staff["space"] * 0.8 and glyph["x"] >= staff["x0"] - 1:
                # unknown clef: treble clef is tall and narrow, bass clef shorter
                clef = "treble" if profile["bh"] / max(profile["bw"], 0.1) > 2.4 else "bass"
                candidates.append((glyph["x"], glyph, clef))
    if candidates:
        clef = sorted(candidates, key=lambda item: item[0])[0][2]
        for glyph in prims.glyphs:
            if glyph["cp"] not in (0x2039, 0x00A2, 0x0038):
                continue
            if abs(glyph["x"] - (staff["x0"] + staff["space"] * 1.5)) > staff["space"] * 3.5:
                continue
            if staff["y1"] - staff["space"] * 0.5 <= glyph["y"] <= staff["y1"] + staff["space"] * 5.5:
                clef = clef + "8vb"
                break
        return clef
    # vector-drawn clefs (print-to-PDF scores store glyphs as filled paths)
    space = staff["space"]
    best = None
    for path in prims.paths:
        w, h = path["w"], path["h"]
        # a bass clef is drawn with its two dots, which makes it nearly four
        # staff spaces wide: the old 2.8-space cap threw it away and left the
        # staff with no clef at all (which then defaulted to treble)
        if not (0.7 * space <= w <= 4.2 * space and 1.8 * space <= h <= 7.5 * space):
            continue
        cx = (path["bbox"][0] + path["bbox"][2]) / 2
        cy = (path["bbox"][1] + path["bbox"][3]) / 2
        if not (staff["x0"] - 3 <= cx <= staff["x0"] + 4.5 * space):
            continue
        if not (staff["y0"] - 3 * space <= cy <= staff["y1"] + 3 * space):
            continue
        if best is None or path["h"] > best["h"]:
            best = path
    if best is not None:
        ratio = best["h"] / space
        # a treble clef stands about seven staff spaces high, a bass clef only
        # about four: the old cut-off left 3.4-4.4 to default to treble, which
        # is exactly where every bass clef in a print-to-PDF score lands
        if ratio >= 5.0:
            return "treble"
        cx = (best["bbox"][0] + best["bbox"][2]) / 2
        if ratio <= 4.3:
            # a bass clef is wide (curl plus dots); a C-clef of the same height
            # is a narrow stroke
            if best["w"] >= space * 2.2:
                return "bass"
            if cx <= staff["x0"] + space * 2.2:
                return "bass"
            return "alto"
        # ambiguous height: fall back to the drawn top/bottom extent
        top = staff["y0"] - best["bbox"][1]
        bottom = best["bbox"][3] - staff["y1"]
        return "treble" if top > bottom else "bass"
    return "treble"


def _key_signature(prims, staff, clef, x_limit):
    """Count accidentals at the start of a system (before the first note)."""
    flats = sharps = 0
    xs = []
    for glyph in prims.glyphs:
        if not prims.music_font(glyph):
            continue
        if glyph["x"] < staff["x0"] - 2 or glyph["x"] > x_limit:
            continue
        if not (staff["y0"] - staff["space"] * 2 <= glyph["y"] <= staff["y1"] + staff["space"] * 2):
            continue
        kind = classify_glyph(prims, glyph, staff)
        if kind and kind[0] == "accidental":
            xs.append(glyph["x"])
            if kind[1] in ("flat", "doubleflat"):
                flats += 1
            elif kind[1] in ("sharp", "doublesharp"):
                sharps += 1
    if flats and not sharps:
        return -min(flats, 7)
    if sharps and not flats:
        return min(sharps, 7)
    if not xs:
        # print-to-PDF scores store the signature as filled paths, not as
        # music-font glyphs: count the narrow symbols between the clef and the
        # first note and tell sharps (wide, two strokes) from flats (narrow)
        space = staff["space"]
        found = []
        for path in prims.paths:
            if not (space * 1.8 <= path["h"] <= space * 3.4):
                continue
            if path["w"] > space * 1.8:
                continue
            cx = (path["bbox"][0] + path["bbox"][2]) / 2
            cy = (path["bbox"][1] + path["bbox"][3]) / 2
            if not (staff["x0"] + space * 1.4 <= cx <= x_limit):
                continue
            if not (staff["y0"] - space * 3.6 <= cy <= staff["y1"] + space * 3.6):
                continue
            found.append((cx, path["w"] / max(space, 0.01)))
        if found:
            widths = [w for _, w in found]
            sharp_like = sum(1 for w in widths if w >= 0.93)
            flat_like = sum(1 for w in widths if w < 0.93)
            if sharp_like >= flat_like:
                return min(sharp_like, 7)
            return -min(flat_like, 7)
    return 0


def _time_signature(prims, staff, x_limit):
    """Read a stacked printed time signature (SMuFL digits or plain text)."""
    space = staff["space"]
    candidates = []
    for glyph in prims.glyphs:
        cp = glyph["cp"]
        if 0xE080 <= cp <= 0xE089:
            value = cp - 0xE080
            if not (staff["x0"] + 3 <= glyph["x"] <= min(x_limit, staff["x0"] + 130)):
                continue
            if not (staff["y0"] - space * 2.2 <= glyph["y"] <= staff["y1"] + space * 2.2):
                continue
            candidates.append((glyph["x"], glyph["y"], glyph["y"] + 1, value))
    if not candidates:
        for span in prims.spans:
            if span["size"] > 20 or span["size"] < 7:
                continue
            for ch in (span.get("chars") or []):
                text = (ch.get("text") or "").strip()
                if len(text) != 1 or not text.isdigit():
                    continue
                x, y = ch["x"], ch["y"]
                if not (staff["x0"] + 3 <= x <= min(x_limit, staff["x0"] + 120)):
                    continue
                if not (staff["y0"] - space * 2.2 <= y <= staff["y1"] + space * 2.2):
                    continue
                candidates.append((x, y, y + span["size"] * 0.7, int(text)))
    columns = []
    for x, y0, y1, value in sorted(candidates):
        placed = False
        for column in columns:
            if abs(column["x"] - x) < space * 1.8:
                column["items"].append((y0, y1, value))
                placed = True
                break
        if not placed:
            columns.append({"x": x, "items": [(y0, y1, value)]})
    for column in columns:
        items = sorted(column["items"], key=lambda item: (item[0], item[1]))
        if len(items) < 2:
            continue
        rows = []
        for item in items:
            if rows and abs(rows[-1][0] - item[0]) < space * 0.8:
                rows[-1][1].append(item[2])
            else:
                rows.append([item[0], [item[2]]])
        if len(rows) < 2:
            continue
        top_digits, bottom_digits = rows[0][1], rows[-1][1]
        if rows[0][0] >= rows[-1][0]:
            continue
        try:
            num = int("".join(str(d) for d in top_digits))
            den = int("".join(str(d) for d in bottom_digits))
        except ValueError:
            continue
        if 1 <= num <= 64 and den in (2, 4, 8, 16, 32):
            return (num, den)
    return None


def _noteheads_from_glyphs(prims, staff, clef, fifths):
    heads = []
    flags = []
    rests = []
    dots = []
    accidentals = []
    for glyph in prims.glyphs:
        if not prims.music_font(glyph):
            continue
        if not (staff["x0"] - 6 <= glyph["x"] <= staff["x1"] + 6):
            continue
        if not (staff["y0"] - staff["space"] * 4 <= glyph["y"] <= staff["y1"] + staff["space"] * 4):
            continue
        kind = classify_glyph(prims, glyph, staff)
        if kind is None and not any(f in glyph["font"].lower() for f in SMUFL_FONTS):
            kind = classify_unknown(prims, glyph, staff)
        if kind is None:
            continue
        category, detail = kind
        item = {"x": glyph["x"], "y": glyph["y"], "glyph": glyph, "detail": detail}
        if category == "notehead":
            heads.append(item)
        elif category == "rest":
            rests.append(item)
        elif category == "flag":
            flags.append(item)
        elif category == "dot":
            dots.append(item)
        elif category == "accidental":
            accidentals.append(item)
    return heads, rests, flags, dots, accidentals


def _noteheads_from_paths(prims, staff):
    """Noteheads drawn as filled/stroked paths (print-to-PDF case)."""
    heads = []
    space = staff["space"]
    for path in prims.paths:
        w, h = path["w"], path["h"]
        if not (0.65 * space <= w <= 1.75 * space):
            continue
        if 0.40 * space <= h <= 1.10 * space:
            # a rest is a flat bar (about 1.3 spaces wide, half a space tall);
            # a notehead is rounder, so never mistake one for the other
            if h < space * 0.66 and w > space * 0.95:
                continue
            cy = (path["bbox"][1] + path["bbox"][3]) / 2
        elif 1.6 * space < h <= 3.9 * space and path.get("pts"):
            # head and stem exported as one shape: the head is the end with the
            # most outline points, so take the densest one-space window
            ys = sorted(pt[1] for pt in path["pts"])
            window, start = [], 0
            for i in range(len(ys)):
                while ys[i] - ys[start] > space * 1.25:
                    start += 1
                if i - start + 1 > len(window):
                    window = ys[start:i + 1]
            if not window:
                continue
            cy = (window[0] + window[-1]) / 2
        else:
            continue
        cx = (path["bbox"][0] + path["bbox"][2]) / 2
        if not (staff["x0"] - 4 <= cx <= staff["x1"] + 4):
            continue
        if not (staff["y0"] - space * 6 <= cy <= staff["y1"] + space * 6):
            continue
        # contours: a hollow notehead has a hole; 16-item solid vs 40+ item hollow
        hollow = path["items"] > 30 and w > 1.1 * space
        heads.append({
            "x": cx, "y": cy, "path": path,
            "detail": "half" if hollow else "black",
            "hollow": hollow,
        })
    return heads


def _stems(prims, staff):
    """Vertical stems inside a staff band."""
    space = staff["space"]
    stems = []
    for x, y0, y1, width in prims.vlines:
        length = y1 - y0
        if not (2.2 * space <= length <= 5.2 * space):
            continue
        if not (staff["x0"] - 4 <= x <= staff["x1"] + 4):
            continue
        if not (staff["y0"] - 4 * space <= y0 <= staff["y1"] + 4 * space):
            continue
        stems.append({"x": x, "y0": y0, "y1": y1})
    return stems


def _beams(prims, staff):
    """Thick slanted quads used for beams."""
    space = staff["space"]
    beams = []
    for path in prims.paths:
        w, h = path["w"], path["h"]
        if not (1.4 * space <= w <= 6.0 * space and 0.15 * space <= h <= 0.85 * space):
            continue
        if not (staff["x0"] - 4 <= path["bbox"][0] <= staff["x1"] + 4):
            continue
        if not (staff["y0"] - 8 * space <= path["bbox"][1] <= staff["y1"] + 8 * space):
            continue
        beams.append({
            "x0": path["bbox"][0], "x1": path["bbox"][2],
            "y0": path["bbox"][1], "y1": path["bbox"][3],
            "slope": (path["bbox"][3] - path["bbox"][1]) / max(path["bbox"][2] - path["bbox"][0], 0.1),
        })
    return beams


def _nominal_duration(group, measure_duration):
    """Notated duration of one chord/rest, in quarter notes."""
    if group["kind"] == "rest":
        rest = group.get("rest") or "quarter"
        if rest == "whole":
            return measure_duration
        return REST_BEATS.get(rest, 1.0)
    head = group.get("head")
    if head == "whole":
        base = 4.0
    elif head == "half":
        base = 2.0
    else:
        beams = group.get("beams", 0)
        flags = group.get("flags", 0)
        level = max(beams, 1 if flags else 0)
        if level >= 3:
            base = 0.125
        elif level == 2:
            base = 0.25
        elif level == 1:
            base = 0.5
        else:
            base = 1.0
    if group.get("dot"):
        base *= 1.5
    return base


def _assign_durations(events, measure_duration, space):
    """Lay out a voice using notated durations, aligned to the bar.

    The notehead type and beams give the engraved value; when the bar does not
    add up (an undetected rest, a grace note, a misread flag) the durations are
    scaled to the bar and the voice is marked as corrected, never silently
    stretched into nonsense.
    """
    if not events:
        return
    events.sort(key=lambda e: (e["x"], e.get("y", 0)))
    for event in events:
        event["duration"] = _nominal_duration(event, measure_duration)
    total = sum(e["duration"] for e in events)
    if total > measure_duration + 0.01:
        scale = measure_duration / total
        for event in events:
            event["duration"] = max(0.0625, event["duration"] * scale)
        total = measure_duration
    cursor = 0.0
    for event in events:
        event["onset"] = round(cursor, 4)
        cursor += event["duration"]
    remainder = measure_duration - cursor
    if remainder > 0.02:
        # an undetected rest at the end of the bar: keep it as a rest instead of
        # stretching the last note over it (that turned quarters into tied longs)
        last = events[-1]
        events.append({
            "x": (last.get("x") or 0) + 0.1,
            "y": last.get("y") or 0,
            "kind": "rest",
            "rest": "quarter" if remainder >= 0.75 else "eighth",
            "duration": round(remainder, 4),
            "onset": round(cursor, 4),
            "stem": None, "beams": 0, "flags": 0, "dot": False,
        })
    elif remainder < -0.02:
        events[-1]["duration"] = max(0.0625, events[-1]["duration"] + remainder)


def _quantize(value, grid=0.25):
    return max(0.25, round(value / grid) * grid)


def _type_for(duration):
    for name, beats in sorted(TYPE_BEATS.items(), key=lambda kv: -kv[1]):
        if abs(duration - beats) < 0.01:
            return name, 0
    dotted = [(name, beats * 1.5) for name, beats in TYPE_BEATS.items()]
    for name, beats in sorted(dotted, key=lambda kv: -kv[1]):
        if abs(duration - beats) < 0.01:
            return name, 1
    return "quarter", 0


def _clean_label(label):
    if not label:
        return None
    text = label.strip().strip(".").strip()
    if not text or len(text) > 24:
        return None
    if re.match(r"^[0-9]+$", text):
        return None
    return text


def _fit_barlines(barlines, expected):
    """Reduce over-detected barlines to the printed measure count."""
    if not barlines or expected is None:
        return barlines
    bars = list(barlines)
    while len(bars) - 1 > expected and len(bars) > 2:
        best = None
        for index in range(1, len(bars) - 1):
            gap = bars[index + 1] - bars[index - 1]
            if best is None or gap < best[0]:
                best = (gap, index)
        if best is None:
            break
        drop = best[1]
        # keep the boundary that sits closer to the average of its neighbours
        left, middle, right = bars[drop - 1], bars[drop], bars[drop + 1]
        keep = middle if abs(middle - (left + right) / 2) <= abs((left + right) / 2 - middle) else middle
        bars.pop(drop)
    return bars

def _system_measure_number(prims, system):
    """Printed measure number at the top-left of a system (if any)."""
    lead = system["staves"][0]
    space = lead["space"]
    best = None
    for span in prims.spans:
        text = span["text"].strip()
        if not text.isdigit() or len(text) > 3:
            continue
        x0, y0, x1, y1 = span["bbox"]
        if x0 > lead["x0"] + 10 or x1 > lead["x0"] + 42:
            continue
        if not (lead["y0"] - space * 3.5 <= y1 <= lead["y0"] + space * 1.2):
            continue
        if span["size"] > 12 or span["size"] < 5:
            continue
        value = int(text)
        if 1 <= value <= 999:
            distance = abs(y1 - lead["y0"]) + (lead["x0"] - x1) * 0.05
            if best is None or distance < best[0]:
                best = (distance, value)
    return best[1] if best else None

def _measure_for_x(builder, system, measure0, x, prims, staves):
    if not system:
        return None
    bars = system["barlines"]
    for i in range(len(bars) - 1):
        if bars[i] - 1 <= x < bars[i + 1]:
            return measure0 + i
    if x >= bars[-1]:
        return measure0 + len(bars) - 2
    return measure0


def _stem_for(head, stems, staff):
    best = None
    for stem in stems:
        if abs(stem["x"] - head["x"]) > staff["space"] * 1.3:
            continue
        if stem["y0"] - 2 <= head["y"] <= stem["y1"] + 2:
            if best is None or abs(stem["x"] - head["x"]) < abs(best["x"] - head["x"]):
                best = stem
    return best


def _beam_count(head, stems, beams):
    stem = head.get("stem")
    if not stem:
        return 0
    count = 0
    tips = [stem["y0"], stem["y1"]]
    for beam in beams:
        if not (beam["x0"] - 4 <= stem["x"] <= beam["x1"] + 4):
            continue
        for tip in tips:
            y_at = beam["y0"] + (stem["x"] - beam["x0"]) * beam["slope"]
            if abs(tip - y_at) < 6 or abs(tip - (beam["y1"] + (stem["x"] - beam["x0"]) * beam["slope"])) < 6:
                count += 1
                break
    return min(count, 3)



def _accidentals_from_paths(prims, staff):
    """Sharp/flat/natural signs drawn as filled paths (print-to-PDF scores)."""
    out = []
    space = staff["space"]
    for path in prims.paths:
        w, h = path["w"] / space, path["h"] / space
        if not (0.6 <= w <= 1.7 and 1.6 <= h <= 3.3):
            continue
        cx = (path["bbox"][0] + path["bbox"][2]) / 2
        cy = (path["bbox"][1] + path["bbox"][3]) / 2
        if not (staff["x0"] - 2 <= cx <= staff["x1"] + 2):
            continue
        if not (staff["y0"] - space * 3.2 <= cy <= staff["y1"] + space * 3.2):
            continue
        # measured on this edition: a sharp is about 0.98 space wide and 2.7
        # tall with few outline points, a natural is narrower but has two
        # verticals plus two slants (many points), a flat is narrow and short
        if w >= 0.93 and h >= 2.7:
            kind = "sharp"
        elif path["items"] >= 40:
            kind = "natural"
        else:
            kind = "flat"
        out.append({"x": cx, "y": cy, "detail": kind})
    return out

def _accidental_for(head, accidentals, staff):
    for acc in accidentals:
        if abs(acc["x"] - head["x"]) > staff["space"] * 2.4:
            continue
        if abs(acc["y"] - head["y"]) > staff["space"] * 2.2:
            continue
        return {"sharp": 1, "flat": -1, "natural": 0}.get(acc["detail"], 0)
    return 0


def _split_voices(items, staff):
    """Separate two layers sharing one staff.

    Stem direction is the engraver's own voice marker (upper layer stems up,
    lower layer stems down).  When stems are ambiguous, fall back to the side of
    the middle line, and only split when the two sides genuinely interleave
    (i.e. the staff carries two independent rhythmic lines, not one chord).
    """
    if len(items) < 4:
        return [items]
    middle = (staff["y0"] + staff["y1"]) / 2
    up, down, unknown = [], [], []
    for item in items:
        stem = item.get("stem")
        if stem:
            if stem["y1"] < item["y"] - staff["space"] * 0.4:
                up.append(item)
            elif stem["y0"] > item["y"] + staff["space"] * 0.4:
                down.append(item)
            else:
                unknown.append(item)
        else:
            unknown.append(item)
    if len(up) >= 2 and len(down) >= 2:
        up_x = {round(i["x"] / 2) for i in up}
        down_x = {round(i["x"] / 2) for i in down}
        if len(up_x & down_x) >= 1:
            return [sorted(up + unknown, key=lambda i: i["x"]),
                    sorted(down, key=lambda i: i["x"])]
    upper = [i for i in items if i["y"] <= middle + staff["space"] * 0.2]
    lower = [i for i in items if i["y"] > middle + staff["space"] * 0.2]
    if len(upper) >= 2 and len(lower) >= 2:
        upper_x = {round(i["x"] / 2) for i in upper}
        lower_x = {round(i["x"] / 2) for i in lower}
        if len(upper_x & lower_x) >= 2:
            return [sorted(upper, key=lambda i: i["x"]), sorted(lower, key=lambda i: i["x"])]
    return [items]


def _group_chords(items, staff):
    items = sorted(items, key=lambda i: (i["x"], i["y"]))
    groups = []
    for item in items:
        is_rest = "detail" in item and item["detail"] in REST_BEATS and item.get("glyph") is not None
        is_rest = is_rest or item.get("kind") == "rest"
        if is_rest:
            groups.append({"kind": "rest", "x": item["x"], "y": item["y"],
                           "rest": item.get("detail") or item.get("rest") or "quarter",
                           "heads": []})
            continue
        if groups and groups[-1]["kind"] == "note" and abs(groups[-1]["x"] - item["x"]) < staff["space"] * 0.9:
            groups[-1]["heads"].append(item)
            groups[-1]["y"] = min(groups[-1]["y"], item["y"])
            groups[-1]["beams"] = max(groups[-1].get("beams", 0), item.get("beams", 0))
            groups[-1]["flags"] = max(groups[-1].get("flags", 0), item.get("flags", 0))
            if item.get("dot"):
                groups[-1]["dot"] = True
            if item.get("head") in ("whole", "half"):
                groups[-1]["head"] = item["head"]
        else:
            groups.append({"kind": "note", "x": item["x"], "y": item["y"],
                           "heads": [item], "head": item.get("detail"),
                           "beams": item.get("beams", 0), "flags": item.get("flags", 0),
                           "dot": bool(item.get("dot"))})
    # chord pitch order high → low
    for group in groups:
        group["heads"].sort(key=lambda h: h["y"])
    return groups


LYRIC_FONT_SKIP = ("leland", "opus", "edwin", "bravura", "petaluma", "maestro", "simsun", "kai")


_TEMPO_WORDS = {
    "leggiero", "leggiero*", "a tempo", "adagio", "allegro", "allegrante", "allegramente",
    "andante", "moderato", "presto", "rit.", "rit", "rall.", "rall", "dolce", "cantabile",
    "espressivo", "legato", "staccato", "sostenuto", "tranquillo", "vivace", "largo",
    "meno mosso", "piu mosso", "rubato", "grazioso", "pesante", "scherzando", "calando",
}


def _attach_lyrics(prims, builder, staff, system, measure0):
    """Attach sung syllables printed under a staff to the nearest note onset."""
    space = staff["space"]
    events = [e for e in builder.data["events"]
              if e["staffId"] == staff["id"] and e["kind"] == "note"]
    if not events:
        return
    events.sort(key=lambda e: e.get("x", 0))
    for span in prims.spans:
        font = span["font"].lower()
        if any(f in font for f in ("leland", "opus", "bravura", "petaluma", "maestro", "edwin", "musejazz", "sebastian")):
            continue
        if span["size"] > 16 or span["size"] < 5:
            continue
        text = span["text"].strip()
        if not text:
            continue
        lowered = text.lower().strip(".")
        if lowered in _TEMPO_WORDS or DYNAMIC_TEXT.match(text):
            continue
        if re.match(r"^[\d\W]+$", text):
            continue
        x0, y0, x1, y1 = span["bbox"]
        if not (staff["y1"] + space * 0.6 <= y0 <= staff["y1"] + space * 8.5):
            continue
        if x1 < staff["x0"] - 8 or x0 > staff["x1"] + 8:
            continue
        tokens = []
        chars = span.get("chars") or []
        if len(text) > 1 and any("\u4e00" <= ch <= "\u9fff" for ch in text) and chars:
            for ch in chars:
                if ch["text"].strip():
                    tokens.append((ch["x"], ch["text"]))
        else:
            tokens.append(((x0 + x1) / 2, text))
        for x, token in tokens:
            best = None
            for event in events:
                distance = abs(event.get("x", 0) - x)
                if distance < space * 3.2 and (best is None or distance < best[0]):
                    best = (distance, event)
            if best is not None:
                event = best[1]
                existing = event.get("lyric") or ""
                if existing and existing != token:
                    event["lyric"] = existing + " " + token
                elif not existing:
                    event["lyric"] = token


def system_for_staff(systems, staff):
    for system in systems:
        if staff in system["staves"]:
            return system
    return None


def staffs_of_system(builder, system):
    result = []
    for staff in builder.data["staves"]:
        if staff["page"] == system["page"] and any(
            abs(staff["yTop"] - s["y0"]) < 0.6 and abs(staff["x0"] - s["x0"]) < 0.6
            for s in system["staves"]
        ):
            result.append(staff)
    return result


# --------------------------------------------------------------------------
# Whole-file entry
# --------------------------------------------------------------------------

def merge_duplicate_parts(builder):
    """Collapse auto-created parts that share the same role/name."""
    parts = builder.data["parts"]
    groups = {}
    for part in parts:
        base = re.sub(r"\s+\d+$", "", part["name"])
        groups.setdefault((part["role"], base), []).append(part)
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda p: -len(p.get("staffIds") or []))
        target = group[0]
        for part in group[1:]:
            for staff in builder.data["staves"]:
                if staff["partId"] == part["id"]:
                    staff["partId"] = target["id"]
                    if staff["id"] not in target["staffIds"]:
                        target["staffIds"].append(staff["id"])
            for event in builder.data["events"]:
                if event["partId"] == part["id"]:
                    event["partId"] = target["id"]
            if part in builder.data["parts"]:
                builder.data["parts"].remove(part)
    builder.data["parts"] = [p for p in builder.data["parts"] if p.get("staffIds") or any(
        e["partId"] == p["id"] for e in builder.data["events"])]

def _name_two_staff_choir(builder):
    """When a choir is printed on two staves, name them before voice splitting."""
    voices = [p for p in builder.data["parts"] if p["role"] == "voice" and len(p.get("staffIds") or []) >= 5]
    if len(voices) != 2:
        return
    scored = []
    for part in voices:
        pitches = []
        for event in builder.data["events"]:
            if event["partId"] == part["id"] and event["kind"] == "note":
                for pitch in event.get("pitches") or []:
                    pitches.append(pitch["midi"])
        median = sorted(pitches)[len(pitches) // 2] if pitches else 60
        scored.append((median, part))
    scored.sort(key=lambda item: -item[0])
    high, low = scored[0][1], scored[1][1]
    high["name"] = "Soprano / Alto"
    high["shortName"] = "SA"
    low["name"] = "Tenor / Bass"
    low["shortName"] = "TB"

def order_parts(builder):
    order = {"soprano": 0, "mezzo": 1, "alto": 2, "tenor": 3, "baritone": 4, "bass": 5,
             "voice": 6, "choir": 7, "piano": 8, "harp": 9, "organ": 10}
    builder.data["parts"].sort(key=lambda part: (order.get(part["role"], 20), part["name"]))

def merge_stray_parts(builder):
    """Fold one-off parts (odd systems) back into the main voice parts."""
    parts = builder.data["parts"]
    if len(parts) < 2:
        return
    staff_counts = {p["id"]: len(p.get("staffIds") or []) for p in parts}
    biggest = max(staff_counts.values())
    if biggest < 4:
        return
    main = [p for p in parts if staff_counts[p["id"]] >= max(3, biggest * 0.4)]
    if not main:
        return
    by_role = {}
    for part in main:
        by_role.setdefault(part["role"], part)
    for part in list(parts):
        if part in main:
            continue
        if not (part["role"] in ("voice", "part") or part["name"].startswith("Part")):
            continue
        if staff_counts[part["id"]] >= 3:
            continue
        stray_staff = [s for s in builder.data["staves"] if s["partId"] == part["id"]]
        reassigned = True
        for staff in stray_staff:
            clef = staff.get("clef") or "treble"
            if "bass" in clef:
                target = by_role.get("bass")
            elif "8vb" in clef:
                target = by_role.get("tenor")
            else:
                target = by_role.get("soprano") or by_role.get("alto")
            if target is None:
                reassigned = False
                break
            staff["partId"] = target["id"]
            if staff["id"] not in target["staffIds"]:
                target["staffIds"].append(staff["id"])
            for event in builder.data["events"]:
                if event["staffId"] == staff["id"]:
                    event["partId"] = target["id"]
        if reassigned:
            builder.data["parts"].remove(part)


def recognize(path, progress=None, debug=False):
    """Recognise a PDF or image file into a Score dict."""
    doc = pymupdf.open(path)
    title = doc.metadata.get("title") or os.path.splitext(os.path.basename(path))[0]
    builder = ScoreBuilder(title=title, source={"file": os.path.basename(path), "path": path,
                                                "type": "pdf" if path.lower().endswith(".pdf") else "image"},
                           pages=doc.page_count)
    state = {
        "measure_cursor": 0,
        "quarter_cursor": 0.0,
        "measure_number": 1,
        "key_fifths": 0,
        "time_signature": (4, 4),
        "tempo": 96,
        "system_cursor": 0,
        "staves": [],
        "renumbered": False,
    }
    # collect staves/systems across pages first so parts can be shared by label
    page_prims = []
    all_staves = []
    for page_no in range(doc.page_count):
        prims = PagePrimitives(doc[page_no], page_no)
        staves = detect_staves(prims)
        systems = group_systems(prims, staves)
        for staff in staves:
            staff["clef"] = _staff_clef(prims, staff)
        page_prims.append((prims, staves, systems))
        all_staves.append(staves)
        if progress:
            progress(page_no + 1, doc.page_count, "解析矢量图元")

    _build_parts(builder, page_prims, all_staves)

    for page_no in range(doc.page_count):
        if progress:
            progress(page_no + 1, doc.page_count, "识别第 %d 页" % (page_no + 1))
        _recognize_page_with_parts(doc, page_no, builder, state, page_prims[page_no], debug=debug)

    # key / tempo from text
    for prims, staves, systems in page_prims:
        for glyph in prims.glyphs:
            text = glyph["text"]
            match = TEMPO_TEXT.search(text)
            if match:
                bpm = int(match.group(2))
                if 30 <= bpm <= 300:
                    state["tempo"] = bpm
                    builder.data["meta"]["tempoBpm"] = bpm
                    break
    merge_stray_parts(builder)
    _name_two_staff_choir(builder)
    split_voice_parts(builder)
    merge_duplicate_parts(builder)
    order_parts(builder)
    builder.data["meta"]["keyFifths"] = (builder.data["measures"][0]["keyFifths"] if builder.data["measures"] else state["key_fifths"])
    builder.data["meta"]["timeSignature"] = list(builder.data["measures"][0]["timeSignature"]) if builder.data["measures"] else list(state["time_signature"])
    builder.finish(0.7 if not builder.data["warnings"] else 0.55)
    score = builder.data
    score["ensemble"] = __import__("score_model").infer_ensemble(score["parts"])
    score["issues"] = __import__("score_model").validate_measures(score)
    doc.close()
    return score


def _read_staff_labels(prims, staves):
    """Read the printed instrument/voice name left of each staff."""
    for staff in staves:
        best = None
        for span in prims.spans:
            if span["size"] > 18 or span["size"] < 6:
                continue
            x0, y0, x1, y1 = span["bbox"]
            if y1 < staff["y0"] - staff["space"] * 3.2 or y0 > staff["y1"] + staff["space"] * 3.2:
                continue
            if x1 > staff["x0"] + 2 or x0 < 5:
                continue
            text = span["text"].strip()
            if not text or len(text) > 24:
                continue
            if not re.search(r"[A-Za-z\u4e00-\u9fff]", text):
                continue
            if re.search(r"\d{2,}", text):
                continue
            center = (y0 + y1) / 2
            distance = abs(center - (staff["y0"] + staff["y1"]) / 2)
            if best is None or distance < best[0]:
                best = (distance, text)
        staff["label"] = _clean_label(best[1]) if best else None


def _top_block_labels(prims, staves):
    """Voice/instrument names printed as a block in the page header."""
    if not staves:
        return []
    first_y = min(s["y0"] for s in staves)
    items = []
    for span in prims.spans:
        text = span["text"].strip()
        if not text or len(text) > 30:
            continue
        x0, y0, x1, y1 = span["bbox"]
        if y1 >= first_y - 2:
            continue
        if x0 > 240 or span["size"] < 7 or span["size"] > 16:
            continue
        if classify_label(text) is None:
            continue
        items.append((y0, x0, text))
    items.sort()
    return [item[2] for item in items]


def _has_brace(prims, upper, lower):
    for brace in prims.braces:
        x0, y0, x1, y1 = brace["bbox"]
        if brace["h"] > 30:
            continue
        if x1 <= upper["x0"] + 4 and y0 <= upper["y0"] + 4 and y1 >= lower["y1"] - 4:
            if brace["h"] <= (lower["y1"] - upper["y0"]) * 1.25 + 6:
                return True
    for span in prims.spans:
        text = span["text"].strip()
        if text in ("{", "｛", "(", "（") and span["bbox"][2] <= upper["x0"] + 4 and span["bbox"][1] <= upper["y0"] + 4 and span["bbox"][3] >= lower["y1"] - 4:
            return True
    return False


def _new_part_for(builder, specs, occurrence, staff):
    role, name, instrument = specs
    if role in VOICE_LABELS and instrument == "choir":
        spec = VOICE_LABELS[role]
        label = spec["name"] if occurrence == 0 else "%s %d" % (spec["name"], occurrence + 1)
        return builder.add_part(label, role=role, instrument="choir",
                                program=spec["program"], short=spec["abbr"], confidence=0.9)
    spec = INSTRUMENTS.get(instrument, INSTRUMENTS["piano"])
    label = name if occurrence == 0 else "%s %d" % (name, occurrence + 1)
    return builder.add_part(label, role=role, instrument=instrument, clef=staff["clef"], confidence=0.85)


def _plan_geometry(prims, staves):
    """Guess part roles for an unlabeled system from clefs and braces."""
    n = len(staves)
    clefs = [s["clef"] for s in staves]
    braced = [False] * n
    for i in range(n - 1):
        braced[i] = braced[i + 1] = _has_brace(prims, staves[i], staves[i + 1])
    if n == 4 and clefs[0] == "treble" and clefs[1] == "treble" and clefs[2] in ("treble8vb", "treble") and clefs[3] == "bass":
        return [("soprano", "Soprano", "choir"), ("alto", "Alto", "choir"),
                ("tenor", "Tenor", "choir"), ("bass", "Bass", "choir")]
    if n == 4 and clefs[0] == "treble" and clefs[1] == "treble" and clefs[2] == "bass" and clefs[3] == "bass":
        return [("soprano", "Soprano", "choir"), ("alto", "Alto", "choir"),
                ("tenor", "Tenor", "choir"), ("bass", "Bass", "choir")]
    if n == 4 and clefs[0] == "treble" and clefs[2] == "treble" and not braced[2]:
        return [("voice", "Soprano / Alto", "choir"), ("voice", "Tenor / Bass", "choir"),
                ("piano", "Piano", "piano"), ("piano", "Piano", "piano")]
    if n == 2 and clefs[0] == "treble" and clefs[1] == "bass":
        return [("piano", "Piano", "piano"), ("piano", "Piano", "piano")]
    if n >= 4 and clefs[0] == "treble" and clefs[1] == "treble":
        result = []
        names = ["soprano", "alto", "tenor", "bass"]
        for index, staff in enumerate(staves):
            if index < 4:
                result.append((names[index], names[index].capitalize(), "choir"))
            else:
                result.append(("piano", "Piano", "piano"))
        return result
    result = []
    for staff in staves:
        if "bass" in staff["clef"]:
            result.append(("bass", "Bass", "choir"))
        elif "treble" in staff["clef"]:
            result.append(("voice", "Voice", "choir"))
        else:
            result.append(("voice", "Voice", "choir"))
    return result


def _build_parts(builder, page_prims, all_staves):
    """Create parts from labels, header blocks, or geometry and map every staff.

    A part is identified by its slot in a system layout, not by the literal
    label, so "女高音" on page 1 and "S." on page 3 stay one part, and an
    unlabeled print-to-PDF score still yields stable Soprano/Alto/Tenor/Bass
    tracks instead of one new part per staff.
    """
    for prims, staves, systems in page_prims:
        _read_staff_labels(prims, staves)

    top_labels = _top_block_labels(page_prims[0][0], page_prims[0][1]) if page_prims else []
    if top_labels and page_prims and page_prims[0][2]:
        first_system = page_prims[0][2][0]
        n = len(first_system["staves"])
        labels = list(top_labels)
        if len(labels) > n and re.search(r"percussion|打击", labels[0], re.I):
            labels = labels[1:]
        if len(labels) > n:
            deduped = []
            for label in labels:
                if deduped and deduped[-1] == label:
                    continue
                deduped.append(label)
            labels = deduped[:n]
            while len(labels) < n:
                labels.append(None)
        if len(labels) == n:
            for staff, label in zip(first_system["staves"], labels):
                staff["label"] = _clean_label(label)

    role_parts = {}
    layouts = {}

    def ensure(role, name, instrument, occurrence, staff):
        key = (role, occurrence)
        if key not in role_parts:
            role_parts[key] = _new_part_for(builder, (role, name, instrument), occurrence, staff)
        return role_parts[key]

    for page_no, (prims, staves, systems) in enumerate(page_prims):
        for system in systems:
            members = system["staves"]
            seen = collections.Counter()
            labelled = any(s.get("label") for s in members)
            if labelled:
                part_ids = []
                prev = None
                for index, staff in enumerate(members):
                    label = staff.get("label")
                    role = classify_label(label) if label else None
                    if role:
                        occurrence = seen[role]
                        seen[role] += 1
                        if role in ("piano", "harp", "organ") and prev is not None:
                            prev_part = next(p for p in builder.data["parts"] if p["id"] == prev["partId"])
                            if prev_part["role"] == role and (staff["y0"] - prev["y1"]) < staff["space"] * 14:
                                staff["partId"] = prev["partId"]
                                prev = staff
                                continue
                        part = ensure(role, label, role if role not in VOICE_LABELS else "choir", occurrence, staff)
                    elif prev is not None and prev.get("partId"):
                        prev_part = next(p for p in builder.data["parts"] if p["id"] == prev["partId"])
                        if prev_part["role"] in ("piano", "harp", "organ") or _has_brace(prims, prev, staff):
                            staff["partId"] = prev["partId"]
                            prev = staff
                            continue
                        part = builder.add_part("Part %d" % (index + 1), role="voice",
                                                instrument="choir", clef=staff["clef"], confidence=0.35)
                    else:
                        part = builder.add_part("Part %d" % (index + 1), role="voice",
                                                instrument="choir", clef=staff["clef"], confidence=0.35)
                    staff["partId"] = part["id"]
                    prev = staff
                if all(s.get("partId") for s in members):
                    layouts.setdefault(len(members),
                                       [next(p for p in builder.data["parts"] if p["id"] == s["partId"]) for s in members])
                continue

            key = len(members)
            if key not in layouts:
                plan = _plan_geometry(prims, members)
                parts = []
                seen2 = collections.Counter()
                for index, (staff, (role, name, instrument)) in enumerate(zip(members, plan)):
                    if index > 0 and role == "piano" and parts and parts[-1]["role"] == "piano" and (
                            _has_brace(prims, members[index - 1], staff) or (staff["y0"] - members[index - 1]["y1"]) < staff["space"] * 14):
                        parts.append(parts[-1])
                        staff["partId"] = parts[-1]["id"]
                        continue
                    occurrence = seen2[role]
                    seen2[role] += 1
                    part = ensure(role, name, instrument, occurrence, staff)
                    staff["partId"] = part["id"]
                    parts.append(part)
                layouts[key] = parts
            else:
                parts = layouts[key]
                for staff, part in zip(members, parts):
                    staff["partId"] = part["id"]

    # register staves in reading order
    for page_no, (prims, staves, systems) in enumerate(page_prims):
        for index, staff in enumerate(staves):
            record = builder.add_staff(staff["partId"], staff["clef"], page_no + 1,
                                       staff["x0"], staff["x1"], staff["y0"], staff["y1"], index)
            staff["id"] = record["id"]
            part_index = int(staff["partId"][1:]) - 1
            if staff["id"] not in builder.data["parts"][part_index]["staffIds"]:
                builder.data["parts"][part_index]["staffIds"].append(staff["id"])

    used = {p["id"] for p in builder.data["parts"] if p["staffIds"]}
    builder.data["parts"] = [p for p in builder.data["parts"] if p["id"] in used]


def split_voice_parts(builder):
    """Turn a two-voice staff part ("Soprano / Alto") into two real parts."""
    parts = list(builder.data["parts"])
    mapping = {}
    for part in parts:
        name = part["name"]
        if "/" not in name or part["role"] != "voice":
            continue
        names = [piece.strip() for piece in name.split("/")]
        if len(names) != 2:
            continue
        roles = [classify_label(piece) or ("soprano" if i == 0 else "alto") for i, piece in enumerate(names)]
        created = []
        for role, label in zip(roles, names):
            spec = VOICE_LABELS.get(role, VOICE_LABELS["voice"])
            created.append(builder.add_part(label, role=role, instrument="choir",
                                             program=spec["program"], short=spec["abbr"], confidence=0.6))
        for event in builder.data["events"]:
            if event["partId"] != part["id"]:
                continue
            event["partId"] = created[0]["id"] if int(event.get("voice", 1)) <= 1 else created[1]["id"]
        for staff in builder.data["staves"]:
            if staff["partId"] == part["id"]:
                staff["partId"] = created[0]["id"]
                created[0]["staffIds"].append(staff["id"])
        mapping[part["id"]] = created
        builder.data["parts"].remove(part)


def _infer_roles_geometric(prims, members):
    """Name unlabeled staves from layout: choral score on two staves + piano."""
    result = []
    clefs = [s["clef"] for s in members]
    # a braced grand staff is a keyboard instrument
    keyboard_pair = None
    for i in range(len(members) - 1):
        if _has_brace(prims, members[i], members[i + 1]):
            keyboard_pair = i
            break
    if len(members) == 4 and clefs[0] == "treble" and clefs[2] == "treble":
        # two choral staves + piano grand staff
        result.append(("Soprano / Alto", "voice", "choir"))
        result.append(("Tenor / Bass", "voice", "choir"))
        result.append(("Piano", "piano", "piano"))
        result.append(("Piano", "piano", "piano"))
        return result
    if len(members) == 4 and clefs[0] == "treble" and clefs[1] == "treble" and clefs[3] == "bass":
        return [("Soprano", "soprano", "choir"), ("Alto", "alto", "choir"),
                ("Tenor", "tenor", "choir"), ("Bass", "bass", "choir")]
    if keyboard_pair is not None:
        for index, staff in enumerate(members):
            if index in (keyboard_pair, keyboard_pair + 1):
                result.append(("Piano", "piano", "piano"))
            elif "bass" in staff["clef"]:
                result.append(("Bass", "bass", "choir"))
            else:
                result.append(("Voice", "voice", "choir"))
        return result
    for staff in members:
        if "bass" in staff["clef"]:
            result.append(("Bass", "bass", "choir"))
        elif "treble" in staff["clef"]:
            result.append(("Voice", "voice", "choir"))
        else:
            result.append(("Part", "voice", "choir"))
    return result


def _infer_choral_roles(system_staves):
    roles = []
    treble = [s for s in system_staves if "treble" in s["clef"]]
    bass = [s for s in system_staves if "bass" in s["clef"]]
    if len(system_staves) == 4 and len(treble) == 2 and len(bass) == 2:
        return ["soprano", "alto", "tenor", "bass"]
    for staff in system_staves:
        roles.append("soprano" if "treble" in staff["clef"] else "bass")
    return roles


def _recognize_page_with_parts(doc, page_no, builder, state, prims_bundle, debug=False):
    """Like recognize_page but reuses the primitives/staves already collected."""
    prims, staves, systems = prims_bundle
    page = doc[page_no]
    if not staves:
        builder.warn("no_staff", "第 %d 页没有找到五线谱" % (page_no + 1), page=page_no + 1, severity="error")
        return

    measure_cursor = state["measure_cursor"]
    for system in systems:
        barlines = detect_barlines(prims, system)
        system["barlines"] = barlines if len(barlines) >= 2 else [system["x0"], system["x1"]]
        system["page"] = page_no + 1
    printed_list = [_system_measure_number(prims, system) for system in systems]
    for index, system in enumerate(systems):
        printed = printed_list[index]
        next_printed = printed_list[index + 1] if index + 1 < len(printed_list) else None
        expected = None
        if printed is not None and next_printed is not None and 1 <= next_printed - printed <= 12:
            expected = next_printed - printed
        elif printed is not None and next_printed is None and system["measureCount"] if "measureCount" in system else False:
            expected = None
        if expected is not None:
            system["barlines"] = _fit_barlines(system["barlines"], expected)
        system["measureStart"] = measure_cursor
        system["measureCount"] = max(1, len(system["barlines"]) - 1)
        measure_cursor += system["measureCount"]
    state["measure_cursor"] = measure_cursor

    start_q = state["quarter_cursor"]
    for system in systems:
        lead = system["staves"][0]
        time_signature = _time_signature(prims, lead, system["x0"] + 130)
        if time_signature is None and page_no == 0:
            time_signature = _time_signature(prims, lead, lead["x0"] + 120)
        if time_signature is not None:
            state["time_signature"] = time_signature
        time_signature = state["time_signature"]
        key_fifths = _key_signature(prims, lead, lead["clef"], system["barlines"][0] + 60)
        state["key_fifths"] = key_fifths
        beats, beat_type = time_signature
        measure_duration = beats * 4.0 / beat_type
        printed = _system_measure_number(prims, system)
        if printed is not None:
            current = state["measure_number"]
            if printed == current - 1 and current > 1 and not state.get("renumbered"):
                # a pickup measure: printed numbering starts at 0 for it
                for index, measure in enumerate(builder.data["measures"]):
                    measure["number"] = str(index)
                state["measure_number"] = printed
                state["renumbered"] = True
            elif current - 1 <= printed <= current + 6:
                state["measure_number"] = printed
        for m in range(system["measureCount"]):
            x0 = system["barlines"][m] if m < len(system["barlines"]) else system["x0"]
            x1 = system["barlines"][m + 1] if m + 1 < len(system["barlines"]) else system["x1"]
            builder.add_measure(
                number=state["measure_number"], start=start_q, duration=measure_duration,
                time_signature=time_signature, key_fifths=state["key_fifths"],
                tempo=state["tempo"], page=page_no + 1, x0=x0, x1=x1,
            )
            state["measure_number"] += 1
            start_q += measure_duration
    state["quarter_cursor"] = start_q

    for staff in staves:
        clef = staff["clef"]
        system = system_for_staff(systems, staff)
        first_bar = system["barlines"][0] if system else staff["x0"]
        heads, rests, flags, dots, accidentals = _noteheads_from_glyphs(prims, staff, clef, state["key_fifths"])
        accidentals = list(accidentals) + _accidentals_from_paths(prims, staff)
        path_heads = _noteheads_from_paths(prims, staff)
        if len(heads) < 2 and path_heads:
            heads = path_heads
        stems = _stems(prims, staff)
        beams = _beams(prims, staff)
        for head in heads:
            head["stem"] = _stem_for(head, stems, staff)
            head["beams"] = _beam_count(head, stems, beams)
            head["flags"] = sum(1 for flag in flags if abs(flag["x"] - head["x"]) < staff["space"] * 1.5
                                and abs(flag["y"] - head["y"]) < staff["space"] * 3.5)
            head["dot"] = any(abs(dot["x"] - head["x"]) < staff["space"] * 1.6
                              and abs(dot["y"] - head["y"]) < staff["space"] * 1.2 for dot in dots)
        staff_measure0 = system["measureStart"] if system else 0
        events_by_measure = collections.defaultdict(list)
        for head in heads:
            measure = _measure_for_x(builder, system, staff_measure0, head["x"], prims, staves)
            if measure is None:
                continue
            explicit = _accidental_for(head, accidentals, staff)
            midi, letter, alter, octave = _pitch_from_y(head["y"], staff, clef, state["key_fifths"], explicit)
            head["pitch"] = {"midi": midi, "step": letter, "alter": alter, "octave": octave}
            head["measure"] = measure
            events_by_measure[measure].append(head)
        rests_by_measure = collections.defaultdict(list)
        for rest in rests:
            measure = _measure_for_x(builder, system, staff_measure0, rest["x"], prims, staves)
            if measure is None:
                continue
            rests_by_measure[measure].append(rest)

        for measure_index in sorted(set(events_by_measure) | set(rests_by_measure)):
            measure = builder.data["measures"][measure_index]
            items = events_by_measure.get(measure_index, []) + rests_by_measure.get(measure_index, [])
            voices = _split_voices(items, staff)
            for voice_index, voice_items in enumerate(voices, start=1):
                grouped = _group_chords(voice_items, staff)
                _assign_durations(grouped, measure["duration"], staff["space"])
                for group in grouped:
                    onset = measure["start"] + group["onset"]
                    duration = group["duration"]
                    if group["kind"] == "rest":
                        rest_type = group.get("rest") or "quarter"
                        builder.add_event(
                            part_id=staff["partId"], staff_id=staff["id"], measure_index=measure_index,
                            start=onset, duration=duration, kind="rest", rest=rest_type,
                            voice=voice_index, type_=rest_type, confidence=0.55,
                            page=page_no + 1, x=group["x"], y=group["y"], source="vector",
                        )
                    else:
                        type_name, dotted = _type_for(duration)
                        if group.get("head") in ("half", "whole"):
                            type_name = group["head"]
                        builder.add_event(
                            part_id=staff["partId"], staff_id=staff["id"], measure_index=measure_index,
                            start=onset, duration=duration, kind="note",
                            pitches=[p["pitch"] for p in group["heads"]],
                            voice=voice_index, type_=type_name,
                            dots=1 if (group.get("dot") or dotted) else 0,
                            confidence=0.72,
                            page=page_no + 1, x=group["x"], y=group["y"], source="vector",
                        )
        _attach_lyrics(prims, builder, staff, system, staff_measure0)

    for system_index, system in enumerate(systems):
        builder.add_system(
            page=page_no + 1, y_top=system["y0"], y_bottom=system["y1"],
            staff_ids=[s["id"] for s in staves if s in system["staves"]],
            measure_start=system["measureStart"],
            measure_end=system["measureStart"] + system["measureCount"] - 1,
            index=state["system_cursor"] + system_index,
        )
    state["system_cursor"] += len(systems)

    if debug:
        _debug_overlay(page, prims, staves, systems, builder, page_no + 1)


def _debug_overlay(page, prims, staves, systems, builder, page_no):
    """Draw what was recognised back onto the page, for verification."""
    red = (1, 0, 0)
    blue = (0, 0.2, 1)
    green = (0, 0.65, 0.25)
    for staff in staves:
        for y in staff["ys"]:
            page.draw_line(pymupdf.Point(staff["x0"], y), pymupdf.Point(staff["x1"], y), color=blue, width=0.4)
    for system in systems:
        for x in system.get("barlines", []):
            page.draw_line(pymupdf.Point(x, system["y0"] - 4), pymupdf.Point(x, system["y1"] + 4), color=green, width=0.8)
    for event in builder.data["events"]:
        if event.get("page") != page_no:
            continue
        x = event.get("x")
        y = event.get("y")
        if x is None:
            continue
        color = red if event["kind"] == "note" else (1, 0.5, 0)
        page.draw_circle(pymupdf.Point(x, y), 2.2, color=color, width=0.7)
        page.insert_text(pymupdf.Point(x + 3, y - 3), str(event.get("type", ""))[:2], fontsize=4, color=color)


def main(argv):
    path = argv[1]
    import json
    out = argv[2] if len(argv) > 2 else None
    score = recognize(path, progress=lambda i, n, msg: print("[%d/%d] %s" % (i, n, msg), file=sys.stderr),
                      debug="--debug" in argv)
    text = json.dumps(score, ensure_ascii=False, indent=1)
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("written", out, len(score["events"]), "events", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main(sys.argv)




























