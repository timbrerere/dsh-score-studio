"""Export the internal score model to MusicXML 4.0 and Standard MIDI File."""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET
from xml.dom import minidom

DIVISIONS = 480


def _ticks(quarters: float) -> int:
    return max(1, int(round(quarters * DIVISIONS)))


def _duration_type(quarters: float):
    """Return (type name, dots) for a quarter-note duration."""
    table = [
        (8.0, "breve", 0), (4.0, "whole", 0), (6.0, "whole", 1),
        (2.0, "half", 0), (3.0, "half", 1), (1.0, "quarter", 0),
        (1.5, "quarter", 1), (0.75, "eighth", 1), (0.5, "eighth", 0),
        (0.375, "16th", 1), (0.25, "16th", 0), (0.125, "32nd", 0),
        (0.0625, "64th", 0),
    ]
    best = min(table, key=lambda row: abs(row[0] - quarters))
    return best[1], best[2]


def _key_name(fifths: int) -> str:
    names = {0: "C major", 1: "G major", 2: "D major", 3: "A major", 4: "E major",
             5: "B major", 6: "F# major", 7: "C# major", -1: "F major", -2: "Bb major",
             -3: "Eb major", -4: "Ab major", -5: "Db major", -6: "Gb major", -7: "Cb major"}
    return names.get(fifths, "C major")


def to_musicxml(score: dict) -> str:
    root = ET.Element("score-partwise", {"version": "4.0"})

    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = score.get("title") or "Untitled"

    identification = ET.SubElement(root, "identification")
    encoding = ET.SubElement(identification, "encoding")
    ET.SubElement(encoding, "software").text = "Universal Score Studio"
    creator = score.get("composer")
    if creator:
        ET.SubElement(identification, "creator", {"type": "composer"}).text = creator

    part_list = ET.SubElement(root, "part-list")
    parts = score["parts"]
    for index, part in enumerate(parts):
        score_part = ET.SubElement(part_list, "score-part", {"id": "P%d" % (index + 1)})
        ET.SubElement(score_part, "part-name").text = part["name"]
        ET.SubElement(score_part, "part-abbreviation").text = part.get("shortName") or part["name"][:3]
        si = ET.SubElement(score_part, "score-instrument", {"id": "P%d-I1" % (index + 1)})
        ET.SubElement(si, "instrument-name").text = part["name"]
        mi = ET.SubElement(score_part, "midi-instrument", {"id": "P%d-I1" % (index + 1)})
        ET.SubElement(mi, "midi-channel").text = str((part.get("midiChannel") or index) + 1)
        ET.SubElement(mi, "midi-program").text = str(int(part.get("program", 0)) + 1)
        if part.get("family") == "voice":
            ET.SubElement(mi, "volume").text = "80"

    measures = score["measures"]
    if not measures:
        return _pretty(root)
    total_measures = len(measures)
    measure_by_part = {}
    for event in score["events"]:
        measure_by_part.setdefault(event["partId"], {}).setdefault(event["measure"], []).append(event)

    for index, part in enumerate(parts):
        part_el = ET.SubElement(root, "part", {"id": "P%d" % (index + 1)})
        part_events = measure_by_part.get(part["id"], {})
        staff_ids = part.get("staffIds") or []
        for measure in measures:
            m_el = ET.SubElement(part_el, "measure", {"number": str(measure["number"])})
            if measure["index"] == 0 or (index == 0 and measure["index"] == 0):
                attrs = ET.SubElement(m_el, "attributes")
                ET.SubElement(attrs, "divisions").text = str(DIVISIONS)
                key = ET.SubElement(attrs, "key")
                ET.SubElement(key, "fifths").text = str(measure.get("keyFifths", 0))
                time = ET.SubElement(attrs, "time")
                ts = measure.get("timeSignature") or [4, 4]
                ET.SubElement(time, "beats").text = str(ts[0])
                ET.SubElement(time, "beat-type").text = str(ts[1])
                clef = ET.SubElement(attrs, "clef")
                ET.SubElement(clef, "sign").text = "F" if "bass" in (part.get("clef") or "") else "G"
                ET.SubElement(clef, "line").text = "4" if "bass" in (part.get("clef") or "") else "2"
                staves = max(1, len(staff_ids))
                if staves > 1:
                    ET.SubElement(attrs, "staves").text = str(staves)
                if measure["index"] == 0:
                    direction = ET.SubElement(m_el, "direction", {"placement": "above"})
                    dtype = ET.SubElement(direction, "direction-type")
                    metronome = ET.SubElement(dtype, "metronome")
                    ET.SubElement(metronome, "beat-unit").text = "quarter"
                    ET.SubElement(metronome, "per-minute").text = str(int(measure.get("tempo") or 96))
                    ET.SubElement(direction, "sound", {"tempo": str(int(measure.get("tempo") or 96))})
                if measure["index"] == 0 and measure.get("rehearsal"):
                    direction = ET.SubElement(m_el, "direction", {"placement": "above"})
                    dtype = ET.SubElement(direction, "direction-type")
                    ET.SubElement(dtype, "rehearsal").text = str(measure["rehearsal"])

            events = part_events.get(measure["index"], [])
            if not events:
                rest = ET.SubElement(m_el, "note")
                ET.SubElement(rest, "rest", {"measure": "yes"})
                ET.SubElement(rest, "duration").text = str(_ticks(measure["duration"]))
                ET.SubElement(rest, "voice").text = "1"
                continue

            # group by voice then onset
            by_voice = {}
            for event in events:
                by_voice.setdefault(event.get("voice", 1), []).append(event)
            voice_numbers = sorted(by_voice)
            for v_index, voice in enumerate(voice_numbers):
                voice_events = sorted(by_voice[voice], key=lambda e: (e["start"], e.get("y", 0)))
                grouped = []
                for event in voice_events:
                    key = round(event["start"], 3)
                    if grouped and abs(grouped[-1][0] - key) < 0.001:
                        grouped[-1][1].append(event)
                    else:
                        grouped.append([key, [event]])
                written = 0.0
                for start, group in grouped:
                    gap = start - written
                    if gap > 0.001:
                        rest = ET.SubElement(m_el, "note")
                        ET.SubElement(rest, "rest")
                        ET.SubElement(rest, "duration").text = str(_ticks(gap))
                        if len(voice_numbers) > 1:
                            ET.SubElement(rest, "voice").text = str(voice)
                        written += gap
                    first = group[0]
                    duration = max(e["duration"] for e in group)
                    type_name, dots = _duration_type(duration)
                    if first["kind"] == "rest" or not first.get("pitches"):
                        note_el = ET.SubElement(m_el, "note")
                        ET.SubElement(note_el, "rest")
                    else:
                        for pitch_index, pitch in enumerate(first["pitches"]):
                            note_el = ET.SubElement(m_el, "note")
                            if pitch_index > 0:
                                ET.SubElement(note_el, "chord")
                            p = ET.SubElement(note_el, "pitch")
                            ET.SubElement(p, "step").text = pitch["step"]
                            alter = int(pitch.get("alter") or 0)
                            if alter:
                                ET.SubElement(p, "alter").text = str(alter)
                            ET.SubElement(p, "octave").text = str(pitch["octave"])
                            if pitch_index == 0:
                                _write_common_note(note_el, duration, type_name, dots, first,
                                                   voice, len(voice_numbers), part, staff_ids)
                            else:
                                ET.SubElement(note_el, "duration").text = str(_ticks(duration))
                                ET.SubElement(note_el, "voice").text = str(voice)
                        written += duration
                        continue
                    _write_common_note(note_el, duration, type_name, dots, first,
                                       voice, len(voice_numbers), part, staff_ids)
                    written += duration
                if v_index < len(voice_numbers) - 1:
                    backup = ET.SubElement(m_el, "backup")
                    ET.SubElement(backup, "duration").text = str(_ticks(measure["duration"]))
    return _pretty(root)


def _write_common_note(note_el, duration, type_name, dots, event, voice, voice_count, part, staff_ids):
    ET.SubElement(note_el, "duration").text = str(_ticks(duration))
    if voice_count > 1:
        ET.SubElement(note_el, "voice").text = str(voice)
    ET.SubElement(note_el, "type").text = type_name
    for _ in range(dots):
        ET.SubElement(note_el, "dot")
    tie = event.get("tie")
    if tie in ("start", "stop", "continue"):
        ET.SubElement(note_el, "tie", {"type": tie})
    lyric = event.get("lyric")
    if lyric and event.get("kind") == "note":
        lyric_el = ET.SubElement(note_el, "lyric", {"number": "1"})
        ET.SubElement(lyric_el, "syllabic").text = "single"
        ET.SubElement(lyric_el, "text").text = lyric
    if len(staff_ids) > 1:
        staff_number = 1
        for i, sid in enumerate(staff_ids):
            if sid == event.get("staffId"):
                staff_number = i + 1
                break
        ET.SubElement(note_el, "staff").text = str(staff_number)


def _pretty(root) -> str:
    raw = ET.tostring(root, encoding="utf-8")
    return minidom.parseString(raw).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


# --------------------------------------------------------------------------
# MIDI
# --------------------------------------------------------------------------

def _vlq(value: int) -> bytes:
    buffer = [value & 0x7F]
    value >>= 7
    while value:
        buffer.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(buffer))


def _track(events: list) -> bytes:
    data = b""
    last_tick = 0
    for tick, payload in sorted(events, key=lambda item: item[0]):
        delta = tick - last_tick
        last_tick = tick
        data += _vlq(delta) + payload
    data += _vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def to_midi(score: dict, part_ids=None, voice=None) -> bytes:
    measures = score["measures"]
    tempo = int(measures[0].get("tempo") or 96) if measures else 96
    ticks_per_quarter = DIVISIONS
    # tempo track
    tempo_micro = int(60000000 / max(tempo, 20))
    meta = [(0, b"\xff\x51\x03" + tempo_micro.to_bytes(3, "big")),
            (0, b"\xff\x58\x04" + bytes([4, 2, 24, 8]))]
    for measure in measures:
        if measure.get("timeSignature"):
            ts = measure["timeSignature"]
            tick = _ticks(measure["start"])
            denominator = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6}.get(int(ts[1]), 2)
            meta.append((tick, b"\xff\x58\x04" + bytes([int(ts[0]), denominator, 24, 8])))
        if measure.get("tempo") and measure["tempo"] != tempo:
            tick = _ticks(measure["start"])
            value = int(60000000 / max(measure["tempo"], 20))
            meta.append((tick, b"\xff\x51\x03" + value.to_bytes(3, "big")))
    meta.append((0, b"\xff\x03" + b"Universal Score Studio"))
    tracks = [_track(meta)]

    parts = [part for part in score["parts"] if not part_ids or part["id"] in part_ids]
    for index, part in enumerate(parts):
        channel = 9 if part.get("family") == "percussion" else min(15, index)
        channel = max(0, min(15, channel))
        events = []
        events.append((0, bytes([0xC0 | channel, int(part.get("program", 0)) & 0x7F])))
        notes = [e for e in score["events"]
                 if e["partId"] == part["id"] and e["kind"] == "note" and e.get("pitches")
                 and (voice is None or int(e.get("voice", 1)) == int(voice))]
        for event in notes:
            start = _ticks(event["start"])
            end = _ticks(event["start"] + event["duration"])
            velocity = 64 if part.get("family") == "voice" else 78
            for pitch in event["pitches"]:
                midi = int(pitch.get("midi") or 60)
                events.append((start, bytes([0x90 | channel, midi, velocity])))
                events.append((max(end, start + 1), bytes([0x80 | channel, midi, 0])))
        tracks.append(_track(events))

    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), ticks_per_quarter)
    return header + b"".join(tracks)



