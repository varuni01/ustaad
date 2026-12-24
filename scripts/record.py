"""Record yourself reading the control lines. Files stay in private/human.

Usage: python -m scripts.record
"""

import json
import sys
import wave
from pathlib import Path

import numpy as np
import sounddevice

FOLDER = Path(__file__).resolve().parent.parent / "private" / "human"
RATE = 16000
STYLED = ["चाबी नीले डिब्बे के पीछे रखी है", "रुको, आगे रास्ता बंद है", "locker का code 7391 है"]
NORMAL = [
    "मेरा PIN 98409 है",
    "मेरा number 9840950950 है, note कर लो",
    "3 November को 4725 रुपये देने हैं",
    "तिरुवनंतपुरम से विशाखापट्टनम की train पकड़ो",
    "मेरा laptop hang हो गया तो presentation reschedule करो",
    "राम ने श्याम को, श्याम ने मोहन को और मोहन ने राम को बुलाया",
    "कच्चा पापड़ पक्का पापड़, पक्का पापड़ कच्चा पापड़",
]


def record():
    chunks = []
    with sounddevice.InputStream(
        samplerate=RATE, channels=1, dtype="int16", callback=lambda data, *_: chunks.append(data.copy())
    ):
        input("   Recording... press Enter to stop ")
    return np.concatenate(chunks)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to Latin text
    FOLDER.mkdir(parents=True, exist_ok=True)
    plan = [("normal", text) for text in STYLED + NORMAL]
    plan += [(style, text) for style in ("whisper", "shout") for text in STYLED]
    lines = []
    for number, (style, text) in enumerate(plan, 1):
        print(f"\n{number}/{len(plan)}  Say this in a {style.upper()} voice:\n\n   {text}\n")
        while True:
            input("   Press Enter to start ")
            samples = record()
            if input("   Enter to keep, r to redo: ").strip().lower() != "r":
                break
        name = f"{number:02}-{style}.wav"
        with wave.open(str(FOLDER / name), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(RATE)
            audio.writeframes(samples.tobytes())
        lines.append({"file": name, "text": text, "style": style, "lang": "hi-IN"})
        (FOLDER / "lines.json").write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nDone, thank you!")


if __name__ == "__main__":
    main()
