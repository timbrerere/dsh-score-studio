# Universal Score Studio · dsh-score-studio

[中文](README.md) | English

A DeepSeek Harness plugin for anyone who reads, plays, teaches, or sings from
sheet music: import a score PDF or image, recognise it, proofread it, export
MusicXML/MIDI, and rehearse part by part.

> The engine is a general score model, not a choir tool. SATB, piano
> left/right hand, and orchestral parts are views that appear after
> recognition; nothing is hard-coded to a specific ensemble.

**Status: 0.3.0, under active development.** The OMR engine is honest about its
limits — see [Known limits](#7-known-limits).

## 1. Install

### From GitHub (recommended)

In DeepSeek Harness open **Plugins → Add plugin** and enter:

```
github:timbrerere/dsh-score-studio
```

Or from a shell:

```sh
dsh plugin --profile <profile> add github:timbrerere/dsh-score-studio
```

Then reload the app (or refresh the page). A **乐谱工作室** entry appears in the
sidebar, and the `score_studio_*` tools become available to the agent.

### From a local checkout

Point **Plugins → Add plugin** at this directory, or use
`plugin_manager install_bundle` with the absolute path.

### Requirements

- Python 3.10+ with `pymupdf` (PyMuPDF), `numpy`, `Pillow`
- The plugin looks for, in order: `config.pythonPath`, `DSH_PYTHON`, the DSH
  bundled runtime Python (`~/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe`),
  then `python` on `PATH`.
- `ffmpeg` is only needed for MP3 export of a single part; the plugin looks for
  `config.ffmpegPath`, `DSH_FFMPEG`, the bundled ffmpeg-static path, then
  `ffmpeg` on `PATH`.

## 2. Use it

1. Open **乐谱工作室** in the sidebar.
2. Drop a PDF/PNG/JPG, or choose **上传乐谱**.
3. After recognition, the workspace shows:
   - left: parts/tracks (rename, change instrument, mute M, solo S, volume)
   - centre: piano roll / original page / lyrics views
   - right: note proofreading (pitch, duration, lyric, delete)
   - bottom: play/pause/stop, 30%–150% tempo without pitch change, bar loop,
     play from the current bar
4. Choral scores get practice presets (selected only / all / highlight / mute
   and sing along); piano scores are split by staff.
5. Export MusicXML or MIDI from the top right.

## 2.1 Export one part or voice

1. Open a work and select a part (for example **Bass**) on the left.
2. **导出所选声部** appears at the bottom of the panel. If the part has
   layers, choose **第1层 (B1)** or **第2层** first.
3. Pick **MIDI / MP3 / WAV** to download that part alone.

The agent tool is `score_studio_export_voice` (`workId`, `part`, optional
`voice`, `format`). The CLI equivalent:

```powershell
python engine/cli.py render --score <score.json> --part Bass --voice 1 --out B1.mp3 --ffmpeg <ffmpeg.exe>
python engine/cli.py export --score <score.json> --format midi --part Bass --voice 1 --out B1.mid
```

MP3 export trims the leading silence before the part enters; use WAV (and
`--no-trim` on the CLI) when you need the full timeline.

## 2.2 AI singing (your cloned voice, forced onto the score)

The score studio can drive a local GPT-SoVITS voice: every lyric syllable is
synthesised, its pitch is shifted to the note (formants preserved) and stretched
to the note length, then the syllables are placed on the score with a count-in.

1. Start the local voice engine (`voice_engine start`).
2. Choose **AI 跟唱** in the part export panel; the first run is slow because
   each syllable is synthesised, later runs reuse the cache.
3. The result is a "forced" singing track: speaking prosody remains, long notes
   stretch, and it is not an OpenUtau-style singing model.

The published plugin ships no voice samples. Configure profiles in the profile
patch:

```yaml
- id: score-studio
  config:
    voiceEngineUrl: 'http://127.0.0.1:9880'
    voiceProfiles:
      zh-c:
        refAudio: 'C:\path\to\reference.wav'
        promptText: 'the exact words spoken in the reference recording'
        language: zh
```

`refAudio` is a 3–10 s recording of your own voice and `promptText` must match
it word for word (same format as `dsh-local-voice`). Without a configured
profile, AI singing fails with a clear "profile not configured" error instead of
borrowing someone else's voice.

## 3. The recognition engine

`engine/omr_vector.py` reads the vector geometry of a PDF instead of
rasterising the page and guessing:

- staff detection from groups of five evenly spaced horizontal lines
- systems and measures from shared barlines
- clefs from SMuFL code points (MuseScore), Sibelius Opus tables, then path shapes
- key/time signatures from accidentals and stacked digits
- notes from note-head code points, Opus tables, or printed head shapes
- rhythm from head type + stem + beam + dots, aligned by x position
- lyrics from text blocks under the staff, aligned to note x
- multiple voices by stem direction, else by side of the middle line
- instruments from header name blocks, staff labels, and clef/staff geometry;
  grand staves merge into a piano part

Output is one model (`engine/score_model.py`): work → system → staff → part →
measure → note/rest/chord, with lyrics, dynamics, confidence, source page and
coordinates, and warnings. Exporters live in `engine/exporters.py` (MusicXML
4.0 and SMF format 1).

### Print-to-PDF scores (0.3.0)

PDF exports from notation software carry no music-font text. 0.3.0 fixes the
cases that broke on them: glyphs merged into one path are split back into
sub-paths, bass clefs are told apart from treble clefs by width and height
(they used to become treble clefs, raising a whole male part by 12 steps),
key signatures are read from path shapes, whole-measure rest bars are no
longer mistaken for note heads, and a rest missed at the end of a bar is
written as a rest instead of stretching the previous note.

`python engine/self_test.py` runs these five regressions over every local
`score-studio-data/works/*/source.pdf`.

## 4. Agent tools

| Tool | Purpose |
| --- | --- |
| `score_studio_status` | engine status, Python path, number of works |
| `score_studio_import` | import a local PDF/image, returns a workId |
| `score_studio_recognize` | recognise and write `score.json` |
| `score_studio_tracks` | list parts/tracks with statistics |
| `score_studio_export` | export musicxml / midi / json |
| `score_studio_export_voice` | export one part or voice as midi / mp3 / wav |
| `score_studio_sing_voice` | sing one part with a local cloned voice (needs voiceProfiles) |

HTTP surface: `/score/api/*`, sharing the same operations as the web panel and
guarded by the Harness browser session.

## 5. What was tested

On one machine (2026-12-12), three scores:

| Score | Pages | Time | Parts | Measures | Notes | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 测试 A (MuseScore 4) | 11 | ~2 s | SATB + piano | 130 | 1173 | playable/proofreadable; lyrics mostly complete |
| 测试 B (Sibelius 24) | 8 | ~3 s | SATB | 72 | 967 | playable/proofreadable; requested lyric fixes applied |
| 测试 C (print to PDF) | 31 | ~9 s | SATB + piano | 453 | 4541 | note positions usable; measures and SATB split unreliable |

Exported MusicXML was read back by an independent parser: part count, measure
count, chords, lyrics, key and time signatures matched. MIDI headers were
format 1, division 480, and the note-on count matched the model.

## 6. Data and privacy

Everything stays local. Works are written to
`~/.dsh/dsh-score-studio/works/<workId>/` by default (`source.*`, `score.json`,
`pages/`, `exports/`); set `config.dataDir` in `cordis.patch.yml` to change it.
The HTTP surface is session-guarded; non-local or unauthenticated requests are
refused.

## 7. Known limits

- **OMR is not 100%.** Rhythm is inferred from note heads/beams and x position;
  complex tuplets, cross-staff slurs, ornaments, and repeats are incomplete.
  Every uncertain point is recorded in `warnings`/`issues` and per-note
  `confidence`; fix it in the proofreading panel.
- **Print-to-PDF scores** carry no music font text. Clefs, key signatures, and
  rests fall back to path shapes; voice layering and measure splitting can be
  unreliable (the 31-page test needed manual work).
- **Sibelius Opus tables** cover the glyphs seen in the tested scores; other
  fonts may fall back to shape inference with lower accuracy.
- **AI singing is not implemented.** Choral playback uses a Web Audio formant
  "ah" choir, not OpenUtau or a voice model.
- **Microphone performance feedback** is not implemented.
- **SoundFont/FluidSynth** is not integrated; export MIDI and play it in any
  sampler you like.
- **Audiveris** was tried but not integrated (about 95–110 s per page, no
  lyrics).

## 8. Layout

```
engine/            Python recognition, model, exporters, CLI
index.js           host: /score/api, seven agent tools, workspace storage
client.js          web: sidebar entry and the full-screen workbench (React, no build step)
locale/            zh/en strings
docs/              plugin detail page and preview
```

## License

MIT, see [LICENSE](LICENSE).
