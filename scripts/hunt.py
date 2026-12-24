"""Run duels and save everything heard. Raw results stay in private/ until reviewed.

Example: python -m scripts.hunt numbers code_mix --budget 40
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ustaad.challenger import LANGUAGES, SKILLS
from ustaad.checker import check_words, strip_tags
from ustaad.duel import confirm, run_duel
from ustaad.sarvam_client import FLASH_MODEL, BudgetExceeded, SarvamClient, ServiceError

OUTPUT = Path(__file__).resolve().parent.parent / "private" / "duels"
VOICES = {
    "hi-IN": "simran_enhi_companion",
    "pa-IN": "anand_pa_conversation",
    "mr-IN": "ishita_mr_conversational",
}
WHISPER_VOICE = "simran_hi_latenight"
OLDER_TRIES = 3


class _Recorder:
    """Writes duel.json after every event, so an interruption loses nothing finished."""

    def __init__(self, folder, details):
        folder.mkdir(parents=True)
        self.folder, self.count = folder, 0
        self.data = {**details, "result": None, "confirmation": None, "older_model": None, "events": []}

    def keep(self, event):
        event = {**event, "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if "audio" in event:
            self.count += 1
            name = f"{self.count:03}.wav"
            (self.folder / name).write_bytes(event["audio"])
            event["audio"] = name
        return event

    def save(self, cost):
        self.data["cost_rs"] = round(cost, 3)
        text = json.dumps(self.data, ensure_ascii=False, indent=1)
        (self.folder / "duel.json").write_text(text, encoding="utf-8")


def play_and_save(client, skill, lang, speaker, root, duel_id, older=None, on_event=lambda e: None):
    started = client.spent_rs
    recorder = _Recorder(
        Path(root) / duel_id,
        {"id": duel_id, "skill": skill, "lang": lang, "speaker": speaker, "model_label": client.model_label},
    )
    data = recorder.data
    for event in run_duel(client, skill, lang, speaker):
        event = recorder.keep(event)
        data["events"].append(event)
        if event["type"] in ("candidate", "survived", "error"):
            data["result"] = event
        recorder.save(client.spent_rs - started)
        on_event(event)

    result = data["result"]
    if result["type"] == "candidate":
        try:
            checks = confirm(client, result["text"], result["twin"], result["kind"], skill, lang, speaker)
            checks["attempts"] = [recorder.keep(attempt) for attempt in checks["attempts"]]
            data["confirmation"] = checks
            recorder.save(client.spent_rs - started)
            if older:
                data["older_model"] = _try_older(older, result, skill, lang, speaker)
        except (ServiceError, BudgetExceeded) as error:
            data["confirmation_error"] = str(error)
        recorder.save(client.spent_rs - started)
    return recorder.folder


def _try_older(older, result, skill, lang, speaker):
    """Is the problem new? The older model has no tags, so it gets the plain words."""
    plain = " ".join(strip_tags(result["text"]).split())
    fails = 0
    for _ in range(OLDER_TRIES):
        heard = older.listen(older.speak(plain, lang, speaker), lang)
        fails += not check_words(plain, heard).passed
    return {"tries": OLDER_TRIES, "fails": fails, "text": plain}


def _show(event):
    if event["type"] == "attempt":
        mark = "ok  " if event["passed"] else "FAIL"
        print(f"  {mark} [{event['purpose']}] {event['text']}\n       heard: {event['heard']} {event['detail']}")
    elif event["type"] != "shrink":
        print({key: event[key] for key in event if key in ("type", "level", "kind", "text", "message", "stopped_by")})


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to Latin text
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("skills", nargs="+", choices=SKILLS)
    parser.add_argument("--lang", default="hi-IN", choices=LANGUAGES)
    parser.add_argument("--speaker")
    parser.add_argument("--budget", type=float, required=True, help="rupees for this whole run")
    args = parser.parse_args()
    client = SarvamClient.from_env(args.budget)
    older = SarvamClient(FLASH_MODEL, 5) if client.model_label == "latest" else None
    for skill in args.skills:
        default = WHISPER_VOICE if skill == "whisper" and args.lang == "hi-IN" else VOICES[args.lang]
        stamp = datetime.now().strftime("%m%d-%H%M%S")
        duel_id = f"{stamp}-{skill}-{args.lang[:2]}-{client.model_label}"
        print(f"\n=== {duel_id}")
        play_and_save(client, skill, args.lang, args.speaker or default, OUTPUT, duel_id, older, _show)
        print(f"Spent so far: Rs {client.spent_rs:.2f}")


if __name__ == "__main__":
    main()
