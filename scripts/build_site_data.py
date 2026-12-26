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
OUT = ROOT / "public" / "data"
STYLES = ("whisper", "shout")  # angry needs human listeners, so it is not published
PARTS = 11


def build(clips, out, passages):
    """Files are named <voice>-<passage>-<style>-<take>.wav, with one plain take per voice and passage."""
    # Delete files, not folders: cloud sync can hold a folder open and make removing it fail.
    (out / "audio").mkdir(parents=True, exist_ok=True)
    for old in (out / "audio").glob("*.wav"):
        old.unlink()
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
        "passages": passages,
        "curves": {name: curve(lines, PARTS) for name, lines in timelines.items() if lines},
        "clips": records,
    }
    (out / "endurance.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


if __name__ == "__main__":
    data = build(CLIPS, OUT, json.loads(PASSAGES.read_text(encoding="utf-8")))
    print(f"{len(data['clips'])} clips written to {OUT}")
