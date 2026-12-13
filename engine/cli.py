"""Command line entry used by the Universal Score Studio host plugin.

Every command prints a JSON object on stdout (the host forwards it to the Web
panel) and may print progress lines on stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import pymupdf

from exporters import to_musicxml, to_midi
import omr_vector
import render as audio_render
import sing as singing


def _title_from_page(prims):
    best = None
    page_height = prims.page.rect.height
    for span in prims.spans:
        text = span["text"].strip()
        if not text or len(text) > 60:
            continue
        x0, y0, x1, y1 = span["bbox"]
        if y1 > page_height * 0.32:
            continue
        if span["size"] < 14:
            continue
        if span["size"] > 40:
            continue
        score = span["size"] * (1.0 + min(len(text), 30) / 60.0)
        if best is None or score > best[0]:
            best = (score, text)
    return best[1] if best else None


def cmd_recognize(args):
    started = time.time()
    path = args.input
    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)
    doc = pymupdf.open(path)
    page_count = doc.page_count
    title = _title_from_page(omr_vector.PagePrimitives(doc[0], 0))
    doc.close()

    progress_path = os.path.join(outdir, "progress.json")

    def progress(page, total, message):
        with open(progress_path, "w", encoding="utf-8") as handle:
            json.dump({"page": page, "total": total, "message": message}, handle, ensure_ascii=False)
        print("PROGRESS %d/%d %s" % (page, total, message), file=sys.stderr, flush=True)

    score = omr_vector.recognize(path, progress=progress)
    final_title = title or score.get("title") or ""
    for suffix in (".pdf", ".PDF", ".png", ".PNG", ".jpg", ".JPG", ".jpeg", ".JPEG"):
        if final_title.endswith(suffix):
            final_title = final_title[: -len(suffix)]
            break
    if final_title.strip():
        score["title"] = final_title.strip()
    # page images are rendered lazily, but record the page count
    score["pageCount"] = page_count
    score_path = os.path.join(outdir, "score.json")
    with open(score_path, "w", encoding="utf-8") as handle:
        json.dump(score, handle, ensure_ascii=False)
    elapsed = round(time.time() - started, 1)
    return {
        "scorePath": score_path,
        "title": score["title"],
        "pages": page_count,
        "elapsedSeconds": elapsed,
        "stats": score.get("stats", {}),
        "ensemble": score.get("ensemble", {}),
        "warnings": len(score.get("warnings", [])),
        "issues": len(score.get("issues", [])),
    }


def cmd_page(args):
    doc = pymupdf.open(args.input)
    page = doc[args.page - 1]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    pix = page.get_pixmap(dpi=args.dpi)
    pix.save(args.out)
    doc.close()
    return {"path": args.out, "width": pix.width, "height": pix.height}


def resolve_parts(score, selector):
    """Resolve "Bass", "bass", "p4", "B1" or a comma list to part ids."""
    if not selector:
        return None
    tokens = [token.strip() for token in str(selector).split(",") if token.strip()]
    ids = []
    for token in tokens:
        lowered = token.lower()
        matched = None
        for part in score["parts"]:
            candidates = [part.get("id", ""), part.get("role", ""), part.get("name", ""), part.get("shortName", "")]
            if any(lowered == str(value).lower() for value in candidates if value):
                matched = part
                break
        if matched is None:
            for part in score["parts"]:
                if lowered in str(part.get("name", "")).lower() or lowered in str(part.get("role", "")).lower():
                    matched = part
                    break
        if matched is None:
            raise SystemExit("找不到声部：%s（可用：%s）" % (token, ", ".join(p["name"] for p in score["parts"])))
        if matched["id"] not in ids:
            ids.append(matched["id"])
    return ids


def cmd_render(args):
    with open(args.score, encoding="utf-8") as handle:
        score = json.load(handle)
    part_ids = resolve_parts(score, args.part)
    result = audio_render.render_to_file(score, args.out, part_ids=part_ids,
                                         timbre=args.timbre, ffmpeg_path=args.ffmpeg,
                                         trim=not getattr(args, "no_trim", False),
                                         voice=getattr(args, "voice", None),
                                         tempo=getattr(args, "tempo", 1.0),
                                         count_in=getattr(args, "count_in", 0),
                                         metronome=getattr(args, "metronome", False),
                                         double=getattr(args, "double", False))
    result["parts"] = [p["name"] for p in score["parts"] if not part_ids or p["id"] in part_ids]
    return result

def cmd_sing(args):
    with open(args.score, encoding="utf-8") as handle:
        score = json.load(handle)
    part_ids = resolve_parts(score, args.part)
    profiles = json.loads(args.profiles_json or "{}")
    result = singing.sing(score, args.out, part_selector=part_ids, voice=args.voice,
                          profile=args.profile, profiles=profiles, engine_url=args.engine,
                          tempo=args.tempo, count_in=args.count_in, piano=args.piano,
                          ffmpeg_path=args.ffmpeg, cache_dir=args.cache, limit=args.limit)
    result["parts"] = [p["name"] for p in score["parts"] if not part_ids or p["id"] in part_ids]
    return result

def cmd_export(args):
    with open(args.score, encoding="utf-8") as handle:
        score = json.load(handle)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    if args.format == "musicxml":
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(to_musicxml(score))
    elif args.format == "midi":
        part_ids = resolve_parts(score, getattr(args, "part", None))
        with open(args.out, "wb") as handle:
            handle.write(to_midi(score, part_ids=part_ids, voice=getattr(args, "voice", None)))
    elif args.format == "json":
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(score, handle, ensure_ascii=False, indent=1)
    else:
        raise SystemExit("unknown format: %s" % args.format)
    return {"path": args.out, "bytes": os.path.getsize(args.out)}


def cmd_info(args):
    doc = pymupdf.open(args.input)
    result = {
        "pages": doc.page_count,
        "title": _title_from_page(omr_vector.PagePrimitives(doc[0], 0)) or doc.metadata.get("title"),
        "metadata": {k: v for k, v in doc.metadata.items() if v},
    }
    doc.close()
    return result


def main(argv):
    parser = argparse.ArgumentParser(prog="score-studio-engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("recognize")
    p.add_argument("--input", required=True)
    p.add_argument("--outdir", required=True)
    p.set_defaults(func=cmd_recognize)

    p = sub.add_parser("page")
    p.add_argument("--input", required=True)
    p.add_argument("--page", type=int, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--dpi", type=int, default=150)
    p.set_defaults(func=cmd_page)

    p = sub.add_parser("export")
    p.add_argument("--score", required=True)
    p.add_argument("--format", required=True, choices=["musicxml", "midi", "json"])
    p.add_argument("--part", help="只导出指定声部（名称/角色/id，可逗号分隔）")
    p.add_argument("--voice", type=int, help="只导出该声部内的第几层（1/2），用于 B1/B2 这类分声部")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("render")
    p.add_argument("--score", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--part", help="只渲染指定声部（名称/角色/id，可逗号分隔）")
    p.add_argument("--voice", type=int, help="只渲染该声部内的第几层（1/2）")
    p.add_argument("--timbre", default="auto", choices=["auto", "piano", "voice"])
    p.add_argument("--ffmpeg", default=None)
    p.add_argument("--no-trim", action="store_true", help="保留声部进入前的静音")
    p.add_argument("--tempo", type=float, default=1.0, help="练习速度倍率，例如 0.75")
    p.add_argument("--count-in", type=int, default=0, help="预备拍数（四分音符）")
    p.add_argument("--metronome", action="store_true", help="整首带节拍器")
    p.add_argument("--double", action="store_true", help="人声音色下叠一层轻钢琴，便于跟唱")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("sing")
    p.add_argument("--score", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--part", required=True)
    p.add_argument("--voice", type=int, default=None)
    p.add_argument("--profile", default="zh-c")
    p.add_argument("--profiles-json", default="{}", help="音色档案 JSON（id → refAudio/promptText/language）")
    p.add_argument("--engine", default="http://127.0.0.1:9880")
    p.add_argument("--tempo", type=float, default=1.0)
    p.add_argument("--count-in", type=int, default=2)
    p.add_argument("--piano", type=float, default=0.12)
    p.add_argument("--ffmpeg", default=None)
    p.add_argument("--cache", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.set_defaults(func=cmd_sing)

    p = sub.add_parser("info")
    p.add_argument("--input", required=True)
    p.set_defaults(func=cmd_info)

    args = parser.parse_args(argv[1:])
    try:
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:  # surface the real reason to the panel
        import traceback
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv)








