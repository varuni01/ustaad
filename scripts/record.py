"""Record yourself reading the control lines. Files stay in private/human.

The lines open in the browser, because Windows terminals draw Hindi badly.
Stop at any time with Ctrl+C; running it again carries on from the next line.

Usage: python -m scripts.record
"""

import json
import sys
import wave
import webbrowser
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

PLAN = [("normal", text) for text in STYLED + NORMAL]
PLAN += [(style, text) for style in ("whisper", "shout") for text in STYLED]
STYLE = """
body { max-width: 900px; margin: 40px auto; padding: 0 20px; background: #fff; color: #111;
       font-family: "Nirmala UI", "Segoe UI", sans-serif; }
li { margin: 0 0 28px; padding: 16px 20px; border-left: 10px solid #999; font-size: 34px; line-height: 1.6; list-style: none; }
b { display: block; font-size: 18px; }
.whisper { border-color: #3133a3; background: #eef; }
.shout { border-color: #c2410c; background: #fff1e8; }
"""


def page():
    rows = "\n".join(
        f'<li id="line-{number}" class="{style}"><b>{number}. {style.upper()} voice</b>{text}</li>'
        for number, (style, text) in enumerate(PLAN, 1)
    )
    return (
        f'<!doctype html><html lang="hi"><meta charset="utf-8"><title>Lines to record</title>'
        f"<style>{STYLE}</style><h1>Lines to record</h1><ul style=\"padding:0\">{rows}</ul></html>"
    )


def recorded(folder):
    """Lines kept earlier, up to the first one whose audio is missing."""
    path = folder / "lines.json"
    lines = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    for index, line in enumerate(lines):
        if not (folder / line["file"]).exists():
            return lines[:index]
    return lines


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
    lines = recorded(FOLDER)
    guide = FOLDER / "lines.html"
    guide.write_text(page(), encoding="utf-8")
    webbrowser.open(guide.as_uri())
    print("The lines are open in your browser. Keep this window next to it.")
    for number, (style, text) in list(enumerate(PLAN, 1))[len(lines) :]:
        print(f"\nLine {number} of {len(PLAN)}: {style.upper()} voice")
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
