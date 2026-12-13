"""Singing renderer: TTS syllables -> pitch/time aligned notes -> one track.

The user's own cloned TTS voice is used as the sound source. Each lyric syllable
is synthesised once, its fundamental is measured, then rubberband shifts it to
the target note pitch (formants preserved) and stretches it to the note length.
It is intentionally a "forced" singing voice: speaking prosody is not removed,
but the pitch and rhythm follow the score.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import tempfile
import time
import urllib.request
import wave

import numpy as np

from render import SAMPLE_RATE, _click, _piano_note, write_wav, to_mp3


def _read_wav(path: str):
    with wave.open(path, "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if width != 2:
        raise ValueError("只支持 16-bit WAV")
    data = np.frombuffer(frames, dtype="<i2").astype(np.float64) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def _trim(data: np.ndarray, rate: int):
    peak = float(np.max(np.abs(data))) if len(data) else 0.0
    if peak <= 0:
        return data
    threshold = max(1e-4, peak * 0.02)
    loud = np.where(np.abs(data) > threshold)[0]
    if not len(loud):
        return data
    start = max(0, int(loud[0] - 0.02 * rate))
    end = min(len(data), int(loud[-1] + 0.03 * rate))
    return data[start:end]


def _estimate_f0(data: np.ndarray, rate: int) -> float:
    frame = int(0.04 * rate)
    hop = int(0.02 * rate)
    values = []
    for start in range(0, max(1, len(data) - frame), hop):
        x = data[start:start + frame]
        x = x - x.mean()
        if math.sqrt(float(np.mean(x * x))) < 0.008:
            continue
        corr = np.correlate(x, x, "full")[frame - 1:]
        low = int(rate / 500)
        high = min(int(rate / 70), len(corr) - 1)
        if high <= low:
            continue
        lag = low + int(np.argmax(corr[low:high]))
        if corr[lag] > 0.3 * corr[0]:
            values.append(rate / lag)
    return float(np.median(values)) if values else 120.0


def _tts(text: str, profile: str, profiles: dict, engine_url: str, cache_dir: str) -> str:
    entry = (profiles or {}).get(profile)
    if not entry:
        available = ", ".join(sorted(profiles or {})) or "none"
        raise RuntimeError(
            "音色档案 %r 没有配置。请在插件配置 voiceProfiles 里配置 refAudio / promptText"
            "（可参考 dsh-local-voice 的音色档案），当前可用：%s" % (profile, available)
        )
    ref_audio = entry.get("refAudio") or entry.get("ref_audio")
    prompt_text = entry.get("promptText") or entry.get("prompt_text") or ""
    lang = entry.get("language") or "zh"
    if not ref_audio or not os.path.exists(ref_audio):
        raise RuntimeError("音色档案 %r 的参考音不存在：%s" % (profile, ref_audio))
    key = hashlib.sha256((profile + "|" + text).encode("utf-8")).hexdigest()[:16]
    path = os.path.join(cache_dir, "tts", profile, key + ".wav")
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {
        "text": text,
        "text_lang": lang,
        "ref_audio_path": ref_audio,
        "prompt_text": prompt_text,
        "prompt_lang": lang,
        "media_type": "wav",
        "speed_factor": 1.0,
        "text_split_method": "cut5",
        "streaming_mode": False,
        "temperature": 0.7,
    }
    request = urllib.request.Request(
        engine_url.rstrip("/") + "/tts",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    last_error = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                data = response.read()
            if len(data) < 2000 or data[:1] == b"{":
                raise RuntimeError("TTS 没有返回音频：" + data[:200].decode("utf-8", "replace"))
            with open(path, "wb") as handle:
                handle.write(data)
            return path
        except Exception as error:  # noqa: BLE001 - retry once, engine may be warming up
            last_error = error
            time.sleep(1.5)
    raise RuntimeError("TTS 合成失败（%s）：%s" % (text, last_error))


def _sing_clip(source_wav: str, cache_dir: str, target_hz: float, target_seconds: float,
               ffmpeg_path: str, key: str) -> str:
    """Pitch-shift and time-fit one syllable with rubberband."""
    path = os.path.join(cache_dir, "sing", key + ".wav")
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data, rate = _read_wav(source_wav)
    data = _trim(data, rate)
    if len(data) < 200:
        raise RuntimeError("音节太短")
    source_seconds = len(data) / rate
    f0 = _estimate_f0(data, rate)
    pitch = max(0.25, min(4.0, target_hz / max(60.0, f0)))
    tempo = max(0.25, min(4.0, source_seconds / max(0.12, target_seconds)))
    # write the trimmed mono source so rubberband only sees the syllable
    temp_wav = os.path.join(cache_dir, "sing", key + "_src.wav")
    write_wav(data, temp_wav)
    filters = "rubberband=pitch=%.5f:tempo=%.5f:formant=preserved" % (pitch, tempo)
    command = [ffmpeg_path, "-y", "-i", temp_wav, "-filter:a", filters,
               "-ar", str(SAMPLE_RATE), "-ac", "1", path]
    result = subprocess.run(command, capture_output=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError("rubberband 失败：" + result.stderr.decode("utf-8", "replace")[-400:])
    return path


def _note_seconds(duration_quarters: float, sec_per_quarter: float) -> float:
    return max(0.12, duration_quarters * sec_per_quarter)


def sing(score: dict, out_path: str, part_selector=None, voice=None, profile="zh-c",
         profiles=None, engine_url="http://127.0.0.1:9880", tempo=1.0, count_in=2, piano=0.12,
         ffmpeg_path=None, cache_dir=None, trim=True, limit=None) -> dict:
    profiles = profiles or {}
    if profile not in profiles:
        available = ", ".join(sorted(profiles)) or "none"
        raise ValueError(
            "音色档案 %r 没有配置（可用：%s）。请在 cordis.patch.yml 的 config.voiceProfiles 里配置。"
            % (profile, available)
        )
    bpm = float(score.get("meta", {}).get("tempoBpm") or 96)
    sec_per_quarter = 60.0 / max(20.0, bpm * max(0.25, min(2.0, tempo)))
    parts = [p for p in score["parts"] if not part_selector or p["id"] in part_selector]
    if not parts:
        raise ValueError("没有匹配的声部")
    selected = {p["id"]: p for p in parts}
    notes = []
    for event in score["events"]:
        if event["partId"] not in selected or event["kind"] != "note" or not event.get("pitches"):
            continue
        if voice is not None and int(event.get("voice", 1)) != int(voice):
            continue
        notes.append(event)
    if not notes:
        raise ValueError("这个声部/层没有音符")
    notes.sort(key=lambda e: e["start"])
    if limit:
        notes = notes[: int(limit)]

    first_q = min(e["start"] for e in notes)
    last_q = max(e["start"] + e["duration"] for e in notes)
    shift = first_q if count_in > 0 else 0.0
    offset = max(0, int(count_in)) * sec_per_quarter
    total_seconds = offset + (last_q - shift) * sec_per_quarter + 1.2
    buffer = np.zeros(max(1, int(total_seconds * SAMPLE_RATE)), dtype=np.float64)
    cache_dir = cache_dir or tempfile.mkdtemp(prefix="uss-sing-")

    # count-in clicks
    for beat in range(max(0, int(count_in))):
        start = int(beat * sec_per_quarter * SAMPLE_RATE)
        click = _click(1600.0 if beat == 0 else 1150.0, gain=0.34 if beat == 0 else 0.22)
        end = min(len(buffer), start + len(click))
        buffer[start:end] += click[: end - start]

    carried = "啊"
    synthesized = 0
    clips = 0
    for index, event in enumerate(notes):
        lyric = (event.get("lyric") or "").strip()
        if lyric:
            carried = lyric
        text = carried if lyric or index > 0 else "啊"
        # for long melismas a single vowel is safer than repeating a word
        if not lyric and event["duration"] >= 1.0:
            text = "啊"
        syllable = text.replace(" ", "").replace("\n", "")
        if not syllable:
            syllable = "啊"
        source = _tts(syllable, profile, profiles, engine_url, cache_dir)
        midi = int(event["pitches"][0].get("midi") or 60)
        target_hz = 440.0 * (2 ** ((midi - 69) / 12))
        duration = _note_seconds(event["duration"], sec_per_quarter)
        key = hashlib.sha256(("%s|%d|%.2f" % (syllable, midi, duration)).encode("utf-8")).hexdigest()[:16]
        clip_path = _sing_clip(source, cache_dir, target_hz, duration, ffmpeg_path, key)
        clip, rate = _read_wav(clip_path)
        if rate != SAMPLE_RATE:
            ratio = SAMPLE_RATE / rate
            positions = np.arange(int(len(clip) * ratio)) / ratio
            clip = np.interp(positions, np.arange(len(clip)), clip)
        # fade in/out and place
        fade = min(int(0.008 * SAMPLE_RATE), len(clip) // 4)
        if fade > 0:
            clip[:fade] *= np.linspace(0.0, 1.0, fade)
            clip[-fade:] *= np.linspace(1.0, 0.0, fade)
        start = int((offset + (event["start"] - shift) * sec_per_quarter) * SAMPLE_RATE)
        end = min(len(buffer), start + len(clip))
        if end > start:
            buffer[start:end] += clip[: end - start]
        if piano > 0:
            guide = _piano_note(target_hz, duration, velocity=piano)
            end = min(len(buffer), start + len(guide))
            if end > start:
                buffer[start:end] += guide[: end - start]
        synthesized += 1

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
    extension = os.path.splitext(out_path)[1].lower()
    if extension == ".mp3":
        if not ffmpeg_path or not os.path.exists(ffmpeg_path):
            raise RuntimeError("找不到 ffmpeg，无法生成 MP3")
        with tempfile.TemporaryDirectory() as temp_dir:
            wav = os.path.join(temp_dir, "sing.wav")
            write_wav(buffer, wav)
            to_mp3(wav, out_path, ffmpeg_path)
    else:
        write_wav(buffer, out_path)
    return {"path": out_path, "bytes": os.path.getsize(out_path),
            "seconds": round(len(buffer) / SAMPLE_RATE, 2), "notes": synthesized,
            "profile": profile, "cache": cache_dir}


