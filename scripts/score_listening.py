"""Score the codes testers send back.

Usage: put one code per line in private/listen_codes.txt, then
       python -m scripts.score_listening
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIPS = 8
LETTER = {"whisper": "w", "shout": "s", "plain": "n"}
ANSWER = re.compile(r"(\d+):([wsn])([wsn])(-|\d+(?:\.\d+)?)")


def read_code(code):
    parts = code.split()
    found = [ANSWER.fullmatch(part) for part in parts[1:]]
    if not parts or parts[0] != "U1" or not all(found):
        raise ValueError(f"Not a complete code: {code!r}")
    answers = {
        int(m[1]): {"start": m[2], "end": m[3], "changed_at": None if m[4] == "-" else float(m[4])} for m in found
    }
    if sorted(answers) != list(range(1, CLIPS + 1)):
        raise ValueError(f"Not a complete code: {code!r}")
    return answers


def score(people, key):
    result = {}
    delays = []
    for style, letter in LETTER.items():
        heard = [(clip, person[clip["clip"]]) for clip in key if clip["style"] == style for person in people]
        result[style] = {
            "answers": len(heard),
            "started_in_style": sum(a["start"] == letter for _, a in heard),
            "ended_in_style": sum(a["end"] == letter for _, a in heard),
            "heard_a_change": sum(a["changed_at"] is not None for _, a in heard),
        }
        delays += [
            round(a["changed_at"] - clip["broke_at"], 1)
            for clip, a in heard
            if clip["broke_at"] is not None and a["changed_at"] is not None
        ]
    result["seconds_after_measured_break"] = sorted(delays)
    return result


if __name__ == "__main__":
    lines = (ROOT / "private" / "listen_codes.txt").read_text(encoding="utf-8").splitlines()
    codes = dict.fromkeys(" ".join(line.split()) for line in lines if line.strip())  # a code sent twice counts once
    try:
        people = [read_code(code) for code in codes]
    except ValueError as error:
        sys.exit(str(error))
    print(f"{len(people)} listeners")
    for name, value in score(people, json.loads((ROOT / "private" / "listen_key.json").read_text(encoding="utf-8"))).items():
        print(f"{name}: {value}")
