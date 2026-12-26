"""Record the long passages in other languages, for the endurance map.

Usage: python -m scripts.endurance_run pa-IN mr-IN --budget 60
Clips stay in private/ until reviewed. Running it again only fills in missing clips.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ustaad.sarvam_client import BudgetExceeded, ServiceError

ROOT = Path(__file__).resolve().parent.parent
PASSAGES = Path(__file__).resolve().parent / "passages_by_language.json"
OUT = ROOT / "private" / "endurance_languages"
# The same voices in every language, so a difference comes from the language.
VOICES = ["roopa_hi_narration", "ratan_hi_latenight"]
STYLES = ("whisper", "shout")
WORKERS = 4  # more than this at once gets refused


def jobs(lines, langs, voices, takes):
    planned = []
    for lang in langs:
        for voice in voices:
            for passage in lines[lang]:
                planned.append((lang, voice, passage, "plain", 0))
                planned += [(lang, voice, passage, style, take) for style in STYLES for take in range(takes)]
    return planned


def record(make_client, lines, planned, out, workers=WORKERS):
    """Return the jobs that failed, with the reason."""
    out.mkdir(parents=True, exist_ok=True)

    def one(job):
        lang, voice, passage, style, take = job
        path = out / f"{lang[:2]}-{voice}-{passage}-{style}-{take}.wav"
        if path.exists():
            return None
        text = lines[lang][passage]
        try:
            path.write_bytes(make_client().speak(text if style == "plain" else f"<{style}>{text}", lang, voice))
        except (ServiceError, BudgetExceeded) as error:
            return job, str(error)

    with ThreadPoolExecutor(workers) as pool:
        return [failure for failure in pool.map(one, planned) if failure]


def main():
    from dotenv import load_dotenv

    from ustaad.sarvam_client import SarvamClient

    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    lines = json.loads(PASSAGES.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser()
    parser.add_argument("langs", nargs="+", choices=sorted(lines))
    parser.add_argument("--takes", type=int, default=2)
    parser.add_argument("--budget", type=float, required=True, help="rupees for this whole run")
    args = parser.parse_args()
    client = SarvamClient.from_env(args.budget)
    planned = jobs(lines, args.langs, VOICES, args.takes)
    failed = record(lambda: client, lines, planned, OUT)
    print(f"{len(planned) - len(failed)} of {len(planned)} clips ready. Spent up to Rs {client.spent_rs:.2f}")
    for job, reason in failed:
        print("failed:", *job, reason)


if __name__ == "__main__":
    main()
