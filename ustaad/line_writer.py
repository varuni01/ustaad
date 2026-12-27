"""Sarvam 105B writes a long line for a visitor to test."""

import json
import random
import re
from pathlib import Path

from ustaad.sarvam_client import ServiceError

MIN_WORDS = 40
ATTEMPTS = 3
MAX_CHARS = 400  # the model takes 500, tag included
SCENES = {
    "whisper": ("a sleeping baby", "hiding during a game", "a surprise party", "a library", "a noise at night"),
    "shout": ("a cricket match", "a crowded railway platform", "a flooded street", "a runaway goat", "a friend far across a field"),
}
EXAMPLE = json.loads((Path(__file__).parent.parent / "scripts/passages.json").read_text("utf-8"))["emergency"]
SYSTEM = f"""You write practice lines for a voice actor, in natural everyday spoken Hindi.
Write ONE unbroken sentence of about 55 words, at most 350 characters. It must be LONG: chain at least five
clauses with commas and words like और, क्योंकि, इसलिए, ताकि, लेकिन, फिर.
Use Devanagari only: no English letters, digits, quotes, brackets or stage directions.
It must be something a real person would say aloud in that situation, suitable for all ages.
This example has the right length. Do not copy its story:
{EXAMPLE}
Reply with JSON only: {{"line": "..."}}"""


def _read(reply):
    try:
        return " ".join(json.loads(reply)["line"].split())
    except (ValueError, TypeError, KeyError, AttributeError):
        return ""


def _usable(line):
    fits = len(line.split()) >= MIN_WORDS and len(line) <= MAX_CHARS
    return fits and not re.search(r"[A-Za-z0-9<>\[\]{}]", line)


def write_line(client, style):
    task = prompt = f"The person has to {style}. Situation: {random.choice(SCENES[style])}."
    for _ in range(ATTEMPTS):
        line = _read(client.think(SYSTEM, prompt))
        if _usable(line):
            return line
        prompt = f"{task}\nThis attempt had {len(line.split())} words; rewrite it with about 55 words: {line}"
    raise ServiceError("no usable line")
