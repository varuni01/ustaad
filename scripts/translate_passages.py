"""Translate the Hindi passages into the other languages, and back to English to check them.

Usage: python -m scripts.translate_passages
Writes scripts/passages_by_language.json and a page to review in private/.
"""

import html
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HINDI = Path(__file__).resolve().parent / "passages.json"
OUT = Path(__file__).resolve().parent / "passages_by_language.json"
REVIEW = ROOT / "private" / "review_languages.html"
MAX_CHARS = 480  # the voice model takes 500, tag included
LANGUAGES = {
    "pa-IN": "Punjabi", "mr-IN": "Marathi", "en-IN": "English", "bn-IN": "Bengali", "gu-IN": "Gujarati",
    "kn-IN": "Kannada", "ml-IN": "Malayalam", "od-IN": "Odia", "ta-IN": "Tamil", "te-IN": "Telugu",
}


def as_one_sentence(text):
    return re.sub(r"\s*[.!?।]+\s+(?=\S)", ", ", text.strip())


def problem_with(text):
    """A second sentence would test something else: styles are known to fade after the first."""
    if not text.strip():
        return "empty"
    if len(text) > MAX_CHARS:
        return f"too long: {len(text)} characters"
    if re.search(r"[.!?।\n](?=\s*\S)", text.strip()):
        return "more than one sentence"
    return None


def review_page(lines, back):
    parts = []
    for code, name in LANGUAGES.items():
        parts.append(f"<h2>{name}</h2>")
        for number, (key, text) in enumerate(lines[code].items(), 1):
            problem = problem_with(text)
            note = f"<b class=bad>{html.escape(problem)}</b>" if problem else ""
            parts.append(
                f"<div><b>{name} {number}</b> {note}<p lang={code}>{html.escape(text)}</p>"
                f"<small>Back in English: {html.escape(back[code][key])}</small></div>"
            )
    style = (
        "body{max-width:900px;margin:40px auto;padding:0 20px;background:#fff;color:#111;font-family:'Nirmala UI','Segoe UI',sans-serif}"
        "div{border-left:8px solid #7c1f3a;background:#fdf7ec;padding:12px 20px;margin:0 0 18px}p{font-size:27px;line-height:1.7;margin:6px 0}"
        "small{font-size:16px;color:#444}.bad{color:#b00020}"
    )
    return f"<!doctype html><meta charset=utf-8><title>Check the translations</title><style>{style}</style><h1>Check the translations</h1>{''.join(parts)}"


def main():
    from dotenv import load_dotenv

    from ustaad.sarvam_client import FLASH_MODEL, SarvamClient

    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    hindi = json.loads(HINDI.read_text(encoding="utf-8"))

    def one(job):
        code, key = job
        client = SarvamClient(FLASH_MODEL, budget_rs=5)
        text = as_one_sentence(client.translate(hindi[key], "hi-IN", code))
        english = text if code == "en-IN" else client.translate(text, code, "en-IN")
        return code, key, text, english, client.spent_rs

    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(one, [(code, key) for code in LANGUAGES for key in hindi]))
    lines, back = {"hi-IN": hindi}, {}
    for code, key, text, english, _ in rows:
        lines.setdefault(code, {})[key] = text
        back.setdefault(code, {})[key] = english
        print(f"{code} {key:10} {len(text.split()):3} words {len(text):3} chars  {problem_with(text) or 'ok'}")
    OUT.write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
    REVIEW.write_text(review_page(lines, back), encoding="utf-8")
    print(f"Spent Rs {sum(row[4] for row in rows):.2f}. Review: {REVIEW}")


if __name__ == "__main__":
    main()
