"""Render one voice/instrument to an audio file (WAV, optionally MP3).

This is a practice track, not a sampled orchestra: each note is synthesised with
numpy so a single voice can be exported without any external sound library.
A piano-like timbre is the default; choir parts can use a soft formant "ah",
optionally doubled by a quiet piano so the pitch is easy to follow.
"""

from __future__ import annotations

import math
import os
import subprocess
import tempfile
import wave

import numpy as np

SAMPLE_RATE = 44100


def _envelope(length: int, attack: float, release: float, sustain_level: float = 0.7) -> np.ndarray:
    env = np.ones(length, dtype=np.float64)
    a = max(1, int(attack * SAMPLE_RATE))
    r = max(1, int(release * SAMPLE_RATE))
    if a < length:
        env[:a] = np.linspace(0.0, 1.0, a)
    if r < length:
        env[-r:] *= np.linspace(1.0, 0.0, r)
    env *= sustain_level
    return env


def _piano_note(freq: float, duration: float, velocity: float = 0.8) -> np.ndarray:
    length = int((duration + 0.5) * SAMPLE_RATE)
    t = np.arange(length) / SAMPLE_RATE
    out = np.zeros(length, dtype=np.float64)
    harmonics = ((1, 1.0), (2.002, 0.42), (3.005, 0.2), (4.01, 0.1), (5.02, 0.05))
    for ratio, level in harmonics:
        tau = 0.9 / (ratio ** 0.6)
        out += level * np.sin(2 * math.pi * freq * ratio * t) * np.exp(-t / tau)
    env = _envelope(length, 0.004, 0.35, 0.85)
    body = int(duration * SAMPLE_RATE)
    if 0 < body < length:
        env[body:] *= np.exp(-(np.arange(length - body) / SAMPLE_RATE) / 0.12)
    return out * env * velocity


def _voice_note(freq: float, duration: float, velocity: float = 0.8) -> np.ndarray:
    length = int((duration + 0.4) * SAMPLE_RATE)
    t = np.arange(length) / SAMPLE_RATE
    vibrato = 1 + 0.006 * np.sin(2 * math.pi * 5.1 * t)
    phase = 2 * math.pi * freq * np.cumsum(vibrato) / SAMPLE_RATE
    out = np.zeros(length, dtype=np.float64)
    formants = ((700, 120, 1.0), (1150, 160, 0.55), (2600, 260, 0.28), (3400, 360, 0.12))
    for harmonic in range(1, 24):
        f = freq * harmonic
        if f > 5000:
            break
        weight = 0.0
        for centre, width, gain in formants:
            weight += gain * math.exp(-((f - centre) ** 2) / (2 * width ** 2))
        if weight < 0.008:
            continue
        out += weight * np.sin(harmonic * phase) / (harmonic ** 0.35)
    env = _envelope(length, 0.06, 0.3, 0.8)
    body = int(duration * SAMPLE_RATE)
    if 0 < body < length:
        env[body:] *= np.exp(-(np.arange(length - body) / SAMPLE_RATE) / 0.1)
    return out * env * velocity


def _click(freq=1200.0, duration=0.045, gain=0.22) -> np.ndarray:
    length = int(duration * SAMPLE_RATE)
    t = np.arange(length) / SAMPLE_RATE
    tone = np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.012)
    return tone * gain


def render(score: dict, part_ids=None, timbre="auto", trim=True, voice=None,
           tempo=1.0, count_in=0, metronome=False, double=False) -> tuple[np.ndarray, float]:
    """Mix the selected part/voice into one mono float array.

    ``count_in`` starts the music right after that many click beats (the silence
    before the voice entry is skipped), which is what makes the file usable as a
    sing-along guide.  ``double`` adds a quiet piano under a vocal timbre so the
    pitch is easier to follow.
    """
    bpm = float(score.get("meta", {}).get("tempoBpm") or 96)
    sec_per_quarter = 60.0 / max(20.0, bpm * max(0.25, min(2.0, tempo)))
    parts = [part for part in score["parts"] if not part_ids or part["id"] in part_ids]
    if not parts:
        raise ValueError("没有匹配的声部")
    selected = {part["id"]: part for part in parts}

    notes = []
    for event in score["events"]:
        if event["partId"] not in selected or event["kind"] != "note":
            continue
        if voice is not None and int(event.get("voice", 1)) != int(voice):
            continue
        if not event.get("pitches"):
            continue
        notes.append(event)
    if not notes:
        raise ValueError("这个声部/层没有音符")

    first_q = min(event["start"] for event in notes)
    last_q = max(event["start"] + event["duration"] for event in notes)
    shift = first_q if count_in > 0 else 0.0
    offset = max(0, int(count_in)) * sec_per_quarter
    total_seconds = offset + (last_q - shift) * sec_per_quarter + 1.2
    buffer = np.zeros(max(1, int(total_seconds * SAMPLE_RATE)), dtype=np.float64)

    # click track: count-in before the entry, metronome through the piece
    if count_in > 0:
        for beat in range(int(count_in)):
            start = int(beat * sec_per_quarter * SAMPLE_RATE)
            click = _click(1600.0 if beat == 0 else 1150.0, gain=0.34 if beat == 0 else 0.22)
            end = min(len(buffer), start + len(click))
            buffer[start:end] += click[: end - start]
    if metronome:
        beat = 0.0
        while True:
            when = offset + beat * sec_per_quarter
            if int(when * SAMPLE_RATE) >= len(buffer):
                break
            # accent at the start of each printed measure
            accent = False
            for measure in score.get("measures", []):
                if abs(measure["start"] - (first_q + beat)) < 0.01:
                    accent = True
                    break
            click = _click(1600.0 if accent else 1100.0, gain=0.3 if accent else 0.16)
            start = int(when * SAMPLE_RATE)
            end = min(len(buffer), start + len(click))
            buffer[start:end] += click[: end - start]
            beat += 1.0

    for event in notes:
        start = int((offset + (event["start"] - shift) * sec_per_quarter) * SAMPLE_RATE)
        duration = max(0.05, event["duration"] * sec_per_quarter)
        part = selected[event["partId"]]
        use_voice = timbre == "voice" or (timbre == "auto" and part.get("family") == "voice")
        for pitch in event.get("pitches") or []:
            midi = int(pitch.get("midi") or 60)
            freq = 440.0 * (2 ** ((midi - 69) / 12))
            if use_voice:
                note = _voice_note(freq, duration)
                if double:
                    guide = _piano_note(freq, duration, velocity=0.42)
                    end = min(len(note), len(guide))
                    note = note[:end] + guide[:end]
            else:
                note = _piano_note(freq, duration)
            end = min(len(buffer), start + len(note))
            if end > start:
                buffer[start:end] += note[: end - start]

    if trim and count_in == 0 and len(buffer):
        threshold = max(1e-4, float(np.max(np.abs(buffer))) * 0.003)
        loud = np.where(np.abs(buffer) > threshold)[0]
        if len(loud):
            start = max(0, int(loud[0] - 0.08 * SAMPLE_RATE))
            end = min(len(buffer), int(loud[-1] + 0.35 * SAMPLE_RATE))
            buffer = buffer[start:end]
    peak = float(np.max(np.abs(buffer))) if len(buffer) else 0.0
    if peak > 0:
        buffer *= (10 ** (-1.5 / 20)) / peak
    return buffer, len(buffer) / SAMPLE_RATE


def write_wav(buffer: np.ndarray, path: str) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    samples = np.clip(buffer, -1.0, 1.0)
    pcm = (samples * 32767).astype("<i2")
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm.tobytes())
    return path


def to_mp3(wav_path: str, mp3_path: str, ffmpeg_path: str) -> str:
    os.makedirs(os.path.dirname(mp3_path) or ".", exist_ok=True)
    command = [ffmpeg_path, "-y", "-i", wav_path, "-codec:a", "libmp3lame", "-b:a", "192k", mp3_path]
    result = subprocess.run(command, capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError("ffmpeg 转 MP3 失败：" + result.stderr.decode("utf-8", "replace")[-500:])
    return mp3_path


def render_to_file(score: dict, out_path: str, part_ids=None, timbre="auto", ffmpeg_path=None,
                   trim=True, voice=None, tempo=1.0, count_in=0, metronome=False, double=False) -> dict:
    buffer, seconds = render(score, part_ids=part_ids, timbre=timbre, trim=trim, voice=voice,
                             tempo=tempo, count_in=count_in, metronome=metronome, double=double)
    extension = os.path.splitext(out_path)[1].lower()
    if extension == ".mp3":
        if not ffmpeg_path or not os.path.exists(ffmpeg_path):
            raise RuntimeError("找不到 ffmpeg，无法生成 MP3；可以先导出 WAV")
        with tempfile.TemporaryDirectory() as temp_dir:
            wav = os.path.join(temp_dir, "voice.wav")
            write_wav(buffer, wav)
            to_mp3(wav, out_path, ffmpeg_path)
    else:
        write_wav(buffer, out_path)
    return {"path": out_path, "seconds": round(seconds, 2), "bytes": os.path.getsize(out_path),
            "trimmed": trim, "tempo": tempo, "countIn": count_in, "metronome": metronome,
            "double": double}
