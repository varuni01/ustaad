"""Turn saved clips into the files the website reads.

Usage: python -m scripts.build_site_data
"""

import json
import shutil
from pathlib import Path

from ustaad.endurance import curve, endurance

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "private" / "endurance_long"
PASSAGES = Path(__file__).resolve().parent / "passages.json"
OUT = ROOT / "site_data"  # served only after the passcode
COPY = ROOT / "private" / "site_copy.json"  # headline and summary: they state the findings
STYLES = ("whisper", "shout")  # angry needs human listeners, so it is not published
PARTS = 11


def build(clips, out, passages, copy=None):
    """Files are named <voice>-<passage>-<style>-<take>.wav, with one plain take per voice and passage."""
    shutil.rmtree(out, ignore_errors=True)
    (out / "audio").mkdir(parents=True)
    records, timelines = [], {style: [] for style in (*STYLES, "normal speech")}
    for path in sorted(clips.glob("*.wav")):
        voice, passage, style, take = path.stem.split("-")
        wav = path.read_bytes()
        words = len(passages[passage].split())
        if style == "plain":
            # The control: untagged speech judged as if a whisper had been asked for.
            timelines["normal speech"].append(endurance("whisper", wav, wav, words).timeline)
            continue
        if style not in STYLES:
            continue
        plain = (clips / f"{voice}-{passage}-plain-0.wav").read_bytes()
        result = endurance(style, wav, plain, words)
        timelines[style].append(result.timeline)
        shutil.copyfile(path, out / "audio" / path.name)
        records.append(
            {
                "voice": voice,
                "passage": passage,
                "style": style,
                "take": int(take) + 1,
                "words": words,
                "lasted_words": result.lasted_words,
                "timeline": result.timeline,
                "file": f"audio/{path.name}",
            }
        )
    data = {
        "copy": copy or {},
        "passages": passages,
        "curves": {name: curve(lines, PARTS) for name, lines in timelines.items() if lines},
        "clips": records,
    }
    (out / "endurance.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


if __name__ == "__main__":
    copy = json.loads(COPY.read_text(encoding="utf-8")) if COPY.exists() else None
    data = build(CLIPS, OUT, json.loads(PASSAGES.read_text(encoding="utf-8")), copy)
    print(f"{len(data['clips'])} clips written to {OUT}")
