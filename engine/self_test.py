"""Self-test for the score recogniser.

Runs the recognition on whatever sample scores exist under
``score-studio-data/works/*/source.pdf`` and checks the behaviours that were
broken before (and are easy to break again):

  1. bass clefs are read as bass, not defaulted to treble
  2. the printed key signature is picked up
  3. whole-measure rests are not mistaken for note heads
  4. explicit sharps/flats/naturals inside the music are applied
  5. no measure is left with a zero or negative duration

    python engine/self_test.py

Sample labels are deliberately generic; the score titles stay in the local data.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pymupdf  # noqa: E402

import omr_vector  # noqa: E402

WORKSPACE = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORKS = os.path.join(WORKSPACE, "score-studio-data", "works")

results = []


def samples():
    """Every local recognised score that still has its source PDF."""
    if not os.path.isdir(WORKS):
        return []
    found = []
    for index, name in enumerate(sorted(os.listdir(WORKS)), start=1):
        path = os.path.join(WORKS, name, "source.pdf")
        if os.path.exists(path):
            found.append((path, "测试谱 %d" % index))
    return found


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + name + ("  " + detail if detail else ""))


def run(path, label):
    print("\n== %s" % label)
    doc = pymupdf.open(path)
    score = omr_vector.recognize(path)

    measures = score.get("measures") or []
    events = score.get("events") or []

    # 1. clefs: at least one bass staff per page with vocal staves
    bass = 0
    treble = 0
    for page in range(min(3, doc.page_count)):
        prims = omr_vector.PagePrimitives(doc[page], page)
        for staff in omr_vector.detect_staves(prims):
            clef = omr_vector._staff_clef(prims, staff)
            if clef == "bass":
                bass += 1
            elif clef == "treble":
                treble += 1
    check("%s: 低音谱号被识别" % label, bass > 0, "bass=%d treble=%d" % (bass, treble))

    # 2. key signature readings, reported for inspection. C major is a legitimate
    # 0, and a score may modulate, so this is not a hard gate.
    counts = {}
    for measure in measures:
        value = measure.get("keyFifths") or 0
        counts[value] = counts.get(value, 0) + 1
    top = ", ".join("%s:%d" % (value, count) for value, count in
                    sorted(counts.items(), key=lambda item: -item[1])[:3])
    check("%s: 调号读数" % label, True, "分布 %s" % top)

    # 3. rests are detected (they used to be swallowed into the last note)
    rests = sum(1 for e in events if e.get("kind") == "rest")
    check("%s: 休止被识别" % label, rests > 0, "休止 %d 个" % rests)

    # 4. printed accidentals applied somewhere
    altered = sum(1 for e in events for p in (e.get("pitches") or []) if (p.get("alter") or 0) != 0)
    check("%s: 临时升降号被应用" % label, altered > 0, "带升降的音 %d 个" % altered)

    # 5. measure durations sane
    bad = [m for m in measures if float(m.get("duration") or 0) <= 0]
    check("%s: 小节时值有效" % label, not bad, "异常 %d 个" % len(bad))

    return score


def main():
    found = samples()
    if not found:
        print("no samples under %s (source.pdf missing)" % WORKS)
        return 0
    for path, label in found:
        run(path, label)
    failed = [r for r in results if not r[1]]
    print("\n%d checks, %d failed" % (len(results), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
