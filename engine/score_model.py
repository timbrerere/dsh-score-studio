"""Universal Score Studio — score data model.

A single, instrument-agnostic representation of a score:

    Score
      meta      title, composer, key, time signature, tempo, confidence
      systems   printed systems (page + vertical band + measure range)
      measures  bars with absolute position in quarter notes
      staves    printed staves; each belongs to one part
      parts     instruments / voices (SATB voices are just parts)
      events    notes, rests, chords with absolute onset + duration

Everything is JSON-serialisable.  Time is measured in quarter notes from the
start of the piece (float), so tempo changes never invalidate the model.
"""

from __future__ import annotations

import math
import re
import uuid

# --------------------------------------------------------------------------
# Pitch helpers
# --------------------------------------------------------------------------

STEP_NAMES = ["C", "D", "E", "F", "G", "A", "B"]
STEP_SEMITONES = [0, 2, 4, 5, 7, 9, 11]
LETTER_TO_INDEX = {name: i for i, name in enumerate(STEP_NAMES)}
FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"]
SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"]


def key_alter_for(letter: str, fifths: int) -> int:
    if fifths < 0:
        return -1 if letter in FLAT_ORDER[: -fifths] else 0
    if fifths > 0:
        return 1 if letter in SHARP_ORDER[:fifths] else 0
    return 0


def midi_from_step(letter: str, octave: int, alter: int = 0) -> int:
    return 12 * (octave + 1) + STEP_SEMITONES[LETTER_TO_INDEX[letter]] + alter


def step_from_midi(midi: int, fifths: int = 0):
    """Spell a MIDI pitch using the key signature (flats for flat keys)."""
    pc = midi % 12
    # choose spelling that matches key signature where possible
    candidates = []
    for i, name in enumerate(STEP_NAMES):
        for alter in (-1, 0, 1):
            if (STEP_SEMITONES[i] + alter) % 12 == pc:
                candidates.append((name, alter))
    if not candidates:
        return "C", 0, midi // 12 - 1
    # prefer key signature alteration
    for name, alter in candidates:
        if alter == key_alter_for(name, fifths):
            octave = (midi - alter - STEP_SEMITONES[LETTER_TO_INDEX[name]]) // 12 - 1
            return name, alter, octave
    name, alter = candidates[0]
    octave = (midi - alter - STEP_SEMITONES[LETTER_TO_INDEX[name]]) // 12 - 1
    return name, alter, octave


# --------------------------------------------------------------------------
# Instruments / families
# --------------------------------------------------------------------------

# General MIDI programs (0-based) for common score instruments.
INSTRUMENTS = {
    "piano": {"program": 0, "name": "钢琴", "family": "keyboard"},
    "electric-piano": {"program": 4, "name": "电钢琴", "family": "keyboard"},
    "organ": {"program": 19, "name": "管风琴", "family": "keyboard"},
    "harpsichord": {"program": 6, "name": "羽管键琴", "family": "keyboard"},
    "guitar": {"program": 24, "name": "吉他", "family": "plucked"},
    "bass-guitar": {"program": 32, "name": "贝斯", "family": "plucked"},
    "violin": {"program": 40, "name": "小提琴", "family": "strings"},
    "viola": {"program": 41, "name": "中提琴", "family": "strings"},
    "cello": {"program": 42, "name": "大提琴", "family": "strings"},
    "contrabass": {"program": 43, "name": "低音提琴", "family": "strings"},
    "strings": {"program": 48, "name": "弦乐合奏", "family": "strings"},
    "harp": {"program": 46, "name": "竖琴", "family": "strings"},
    "flute": {"program": 73, "name": "长笛", "family": "woodwind"},
    "oboe": {"program": 68, "name": "双簧管", "family": "woodwind"},
    "clarinet": {"program": 71, "name": "单簧管", "family": "woodwind"},
    "bassoon": {"program": 70, "name": "大管", "family": "woodwind"},
    "saxophone": {"program": 65, "name": "萨克斯", "family": "woodwind"},
    "trumpet": {"program": 56, "name": "小号", "family": "brass"},
    "trombone": {"program": 57, "name": "长号", "family": "brass"},
    "tuba": {"program": 58, "name": "大号", "family": "brass"},
    "horn": {"program": 60, "name": "圆号", "family": "brass"},
    "brass": {"program": 61, "name": "铜管合奏", "family": "brass"},
    "timpani": {"program": 47, "name": "定音鼓", "family": "percussion"},
    "drums": {"program": 0, "name": "打击乐", "family": "percussion", "channel": 9},
    "body-percussion": {"program": 0, "name": "身体打击乐", "family": "percussion"},
    "choir": {"program": 52, "name": "合唱“啊”", "family": "voice"},
    "voice": {"program": 53, "name": "人声", "family": "voice"},
}

VOICE_LABELS = {
    "soprano": {"name": "Soprano", "zh": "女高音", "program": 52, "abbr": "S"},
    "mezzo": {"name": "Mezzo-Soprano", "zh": "女中音", "program": 52, "abbr": "Mz"},
    "alto": {"name": "Alto", "zh": "女低音", "program": 52, "abbr": "A"},
    "tenor": {"name": "Tenor", "zh": "男高音", "program": 52, "abbr": "T"},
    "baritone": {"name": "Baritone", "zh": "男中音", "program": 52, "abbr": "Bar"},
    "bass": {"name": "Bass", "zh": "男低音", "program": 52, "abbr": "B"},
    "voice": {"name": "Voice", "zh": "人声", "program": 52, "abbr": "V"},
}

PART_COLORS = [
    "#4f7cff", "#e2574c", "#2fa36b", "#c78a2b",
    "#8a63d2", "#2b9fb3", "#d1568f", "#6b8f3a",
]

LABEL_PATTERNS = [
    (r"soprano|女高音|^s\.?$|^sop", "soprano"),
    (r"mezzo", "mezzo"),
    (r"alto|女中音|女低音|^a\.?$|^alt", "alto"),
    (r"tenor|男高音|^t\.?$|^ten", "tenor"),
    (r"baritone|^bar", "baritone"),
    (r"bass|男中音|男低音|^b\.?$|^bas", "bass"),
    (r"body ?percussion|身体打击", "body-percussion"),
    (r"piano|钢琴|^pno\.?$|^pf\.?$", "piano"),
    (r"violin|小提琴", "violin"),
    (r"viola|中提琴", "viola"),
    (r"cello|大提琴", "cello"),
    (r"contrabass|double bass|低音提琴", "contrabass"),
    (r"flute|长笛", "flute"),
    (r"clarinet|单簧管|黑管", "clarinet"),
    (r"oboe|双簧管", "oboe"),
    (r"bassoon|大管|巴松", "bassoon"),
    (r"sax|萨克斯", "saxophone"),
    (r"trumpet|小号", "trumpet"),
    (r"trombone|长号", "trombone"),
    (r"tuba|大号", "tuba"),
    (r"horn|圆号", "horn"),
    (r"guitar|吉他", "guitar"),
    (r"drums?|percussion|打击乐|鼓", "drums"),
    (r"choir|chorus|合唱", "choir"),
]


def classify_label(label: str):
    """Map a printed staff label to a canonical role, or None."""
    if not label:
        return None
    text = label.strip().lower().replace("．", ".").replace("　", " ")
    for pattern, role in LABEL_PATTERNS:
        if re.search(pattern, text):
            return role
    return None


# --------------------------------------------------------------------------
# Score builder
# --------------------------------------------------------------------------

class ScoreBuilder:
    def __init__(self, title="未命名乐谱", source=None, pages=1):
        self.data = {
            "schemaVersion": 1,
            "id": "score-" + uuid.uuid4().hex[:10],
            "title": title,
            "composer": "",
            "arranger": "",
            "source": source or {},
            "pageCount": pages,
            "meta": {
                "keyFifths": 0,
                "keyName": "C major",
                "timeSignature": [4, 4],
                "tempoBpm": 96,
                "confidence": 0.0,
                "engine": "vector",
            },
            "parts": [],
            "staves": [],
            "systems": [],
            "measures": [],
            "events": [],
            "warnings": [],
            "stats": {},
        }
        self._measure_index = {}

    # -- parts ---------------------------------------------------------
    def add_part(self, name, role="voice", instrument="piano", clef="treble",
                 staff_ids=None, program=None, confidence=1.0, short=None):
        idx = len(self.data["parts"])
        spec = INSTRUMENTS.get(instrument, INSTRUMENTS["piano"])
        part = {
            "id": "p%d" % (idx + 1),
            "name": name,
            "shortName": short or (VOICE_LABELS.get(role, {}).get("abbr") if role in VOICE_LABELS else name[:3]),
            "role": role,
            "instrument": instrument,
            "program": program if program is not None else spec["program"],
            "family": spec["family"],
            "midiChannel": 9 if spec.get("channel") == 9 else idx,
            "color": PART_COLORS[idx % len(PART_COLORS)],
            "clef": clef,
            "staffIds": staff_ids or [],
            "confidence": confidence,
        }
        self.data["parts"].append(part)
        return part

    def add_staff(self, part_id, clef, page, x0, x1, y_top, y_bottom, index):
        staff = {
            "id": "st%d" % (len(self.data["staves"]) + 1),
            "partId": part_id,
            "clef": clef,
            "page": page,
            "x0": round(x0, 1),
            "x1": round(x1, 1),
            "yTop": round(y_top, 1),
            "yBottom": round(y_bottom, 1),
            "index": index,
        }
        self.data["staves"].append(staff)
        return staff

    def add_system(self, page, y_top, y_bottom, staff_ids, measure_start, measure_end, index):
        system = {
            "index": index,
            "page": page,
            "yTop": round(y_top, 1),
            "yBottom": round(y_bottom, 1),
            "staffIds": staff_ids,
            "measureStart": measure_start,
            "measureEnd": measure_end,
        }
        self.data["systems"].append(system)
        return system

    def add_measure(self, number, start, duration, time_signature=None,
                    key_fifths=None, tempo=None, page=1, x0=None, x1=None,
                    rehearsal=None, confidence=1.0):
        idx = len(self.data["measures"])
        measure = {
            "index": idx,
            "number": str(number),
            "start": round(start, 4),
            "duration": round(duration, 4),
            "timeSignature": list(time_signature or self.data["meta"]["timeSignature"]),
            "keyFifths": key_fifths if key_fifths is not None else self.data["meta"]["keyFifths"],
            "tempo": tempo,
            "rehearsal": rehearsal,
            "page": page,
            "x0": round(x0, 1) if x0 is not None else None,
            "x1": round(x1, 1) if x1 is not None else None,
            "confidence": confidence,
        }
        self.data["measures"].append(measure)
        self._measure_index[idx] = measure
        return measure

    def add_event(self, part_id, staff_id, measure_index, start, duration,
                  pitches=None, kind="note", rest=None, voice=1, type_="quarter",
                  dots=0, tie=None, lyric=None, dynamic=None, confidence=0.8,
                  page=None, x=None, y=None, source="vector", slur=None,
                  articulations=None):
        event = {
            "id": "e%d" % (len(self.data["events"]) + 1),
            "partId": part_id,
            "staffId": staff_id,
            "measure": measure_index,
            "start": round(start, 4),
            "duration": round(max(duration, 0.0625), 4),
            "kind": kind,
            "voice": voice,
            "type": type_,
            "dots": dots,
            "pitches": pitches or [],
            "rest": rest,
            "tie": tie,
            "slur": slur,
            "lyric": lyric,
            "dynamic": dynamic,
            "confidence": round(confidence, 2),
            "source": source,
        }
        if articulations:
            event["articulations"] = articulations
        if page is not None:
            event["page"] = page
        if x is not None:
            event["x"] = round(x, 1)
        if y is not None:
            event["y"] = round(y, 1)
        self.data["events"].append(event)
        return event

    def warn(self, code, message, page=None, severity="warning", count=1):
        self.data["warnings"].append({
            "code": code,
            "message": message,
            "page": page,
            "severity": severity,
            "count": count,
        })

    def finish(self, confidence):
        events = self.data["events"]
        notes = sum(len(e["pitches"]) for e in events if e["kind"] == "note")
        rests = sum(1 for e in events if e["kind"] == "rest")
        self.data["meta"]["confidence"] = round(confidence, 2)
        self.data["stats"] = {
            "parts": len(self.data["parts"]),
            "staves": len(self.data["staves"]),
            "systems": len(self.data["systems"]),
            "measures": len(self.data["measures"]),
            "events": len(events),
            "notes": notes,
            "rests": rests,
            "durationQuarters": round(max((e["start"] + e["duration"] for e in events), default=0), 3),
        }
        return self.data


# --------------------------------------------------------------------------
# Post-processing
# --------------------------------------------------------------------------

def infer_ensemble(parts):
    """Describe the ensemble from the parts, without assuming SATB."""
    roles = [p["role"] for p in parts]
    voices = [r for r in roles if r in VOICE_LABELS]
    if len(voices) >= 2:
        code = "".join(VOICE_LABELS[r]["abbr"] for r in voices)
        if set(voices) == {"soprano", "alto", "tenor", "bass"}:
            code = "SATB"
        return {"kind": "choir", "label": "合唱 · " + code, "code": code}
    families = {p["family"] for p in parts}
    if len(parts) == 1 and parts[0]["instrument"] == "piano":
        return {"kind": "piano", "label": "钢琴独奏", "code": "Piano"}
    if len(parts) == 1:
        return {"kind": "solo", "label": "独奏 · " + parts[0]["name"], "code": parts[0]["name"]}
    if "strings" in families and len(parts) >= 3:
        return {"kind": "ensemble", "label": "合奏（%d 个声部）" % len(parts), "code": "Ensemble"}
    return {"kind": "ensemble", "label": "多重声部（%d 个声部）" % len(parts), "code": "Ensemble"}


def validate_measures(score):
    """Flag gaps / overlaps that the correction UI should surface."""
    issues = []
    by_measure = {}
    for event in score["events"]:
        by_measure.setdefault(event["measure"], []).append(event)
    for measure in score["measures"]:
        events = by_measure.get(measure["index"], [])
        if not events:
            issues.append({"measure": measure["index"], "code": "empty",
                           "message": "第 %s 小节没有任何音符" % measure["number"]})
            continue
        end = max(e["start"] + e["duration"] for e in events)
        expected = measure["start"] + measure["duration"]
        if end < expected - 0.26:
            issues.append({"measure": measure["index"], "code": "short",
                           "message": "第 %s 小节少了 %.2f 拍" % (measure["number"], expected - end)})
        elif end > expected + 0.26:
            issues.append({"measure": measure["index"], "code": "long",
                           "message": "第 %s 小节多了 %.2f 拍" % (measure["number"], end - expected)})
    return issues


