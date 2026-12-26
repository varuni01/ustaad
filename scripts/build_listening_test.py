"""Choose clips for the blind listening test and hide what they are.

Usage: python -m scripts.build_listening_test
A fixed seed picks from first takes only, so nobody can choose flattering clips.
"""

import json
import random
import shutil
from pathlib import Path

from ustaad.endurance import WINDOW_FRAMES, endurance
from ustaad.checker import FRAME_SECONDS

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "private" / "endurance_long"
OUT = ROOT / "public" / "listen"
KEY = ROOT / "private" / "listen_key.json"  # the answers: never published
SEED = 2026


def _choose(clips):
    rng = random.Random(SEED)
    first = {style: sorted(clips.glob(f"*-{style}-0.wav")) for style in ("whisper", "shout", "plain")}
    voices = sorted({path.name.split("-")[0] for path in first["whisper"]})
    whispers = [rng.choice([p for p in first["whisper"] if p.name.startswith(f"{v}-")]) for v in voices]
    whispers += rng.sample([p for p in first["whisper"] if p not in whispers], 4 - len(whispers))
    chosen = whispers + rng.sample(first["shout"], 2) + rng.sample(first["plain"], 2)
    rng.shuffle(chosen)
    return chosen


def build(clips, out, key_path, passages):
    out.mkdir(parents=True, exist_ok=True)
    key = []
    for number, path in enumerate(_choose(clips), 1):
        voice, passage, style, _ = path.stem.split("-")
        shutil.copyfile(path, out / f"{number}.wav")
        broke_at = None
        if style != "plain":
            words = len(passages[passage].split())
            plain = (clips / f"{voice}-{passage}-plain-0.wav").read_bytes()
            result = endurance(style, path.read_bytes(), plain, words)
            if result.lasted_words < words:
                share = result.lasted_words / words
                broke_at = round(share * len(result.timeline) * WINDOW_FRAMES * FRAME_SECONDS, 1)
        key.append({"clip": number, "voice": voice, "passage": passage, "style": style, "broke_at": broke_at})
    key_path.write_text(json.dumps(key, indent=1), encoding="utf-8")
    return key


if __name__ == "__main__":
    passages = json.loads((Path(__file__).resolve().parent / "passages.json").read_text(encoding="utf-8"))
    print(f"{len(build(CLIPS, OUT, KEY, passages))} clips written to {OUT}")
