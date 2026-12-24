import json

import pytest

from scripts.human_control import control_report
from scripts.hunt import play_and_save
from tests.fakes import FakeClient, drops_last_digit
from ustaad.sarvam_client import ServiceError

VOICE = "simran_enhi_companion"


def play(client, root, **kwargs):
    folder = play_and_save(client, "numbers", "hi-IN", VOICE, root, "d1", **kwargs)
    return json.loads((folder / "duel.json").read_text(encoding="utf-8")), folder


def test_saves_a_bug_with_its_audio_and_confirmation(tmp_path):
    saved, folder = play(FakeClient(drops_last_digit), tmp_path)
    assert saved["result"]["type"] == "candidate"
    assert saved["confirmation"]["repeatable"] is True
    assert saved["model_label"] == "latest"
    attempts = [e for e in saved["events"] if e["type"] == "attempt"]
    assert attempts and all((folder / a["audio"]).stat().st_size > 0 for a in attempts)
    assert {"speaker", "lang", "skill", "cost_rs"} <= saved.keys()
    assert all({"text", "heard", "passed", "time"} <= a.keys() for a in attempts)


def test_service_error_is_saved_as_an_error(tmp_path):
    saved, _ = play(FakeClient(speak_error=ServiceError("speech failed (HTTP 402)")), tmp_path)
    assert saved["result"]["type"] == "error"
    assert saved["confirmation"] is None


def test_interrupted_duel_keeps_finished_attempts(tmp_path):
    client = FakeClient()
    real_listen = client.listen

    def listen(wav, lang):
        if client.speak_calls == 3:
            raise KeyboardInterrupt
        return real_listen(wav, lang)

    client.listen = listen
    with pytest.raises(KeyboardInterrupt):
        play(client, tmp_path)
    saved = json.loads((tmp_path / "d1" / "duel.json").read_text(encoding="utf-8"))
    assert len([e for e in saved["events"] if e["type"] == "attempt"]) == 2
    assert saved["result"] is None


def test_existing_duel_is_never_overwritten(tmp_path):
    play(FakeClient(), tmp_path)
    with pytest.raises(FileExistsError):
        play(FakeClient(), tmp_path)


def test_same_words_are_tried_on_the_older_model(tmp_path):
    saved, _ = play(FakeClient(drops_last_digit), tmp_path, older=FakeClient())
    assert saved["older_model"] == {"tries": 3, "fails": 0, "text": "98410"}


def test_control_reports_correct_recordings_the_checker_fails(tmp_path):
    client = FakeClient()
    lines = []
    for name, said, written in [
        ("1.wav", "मेरा PIN 98409 है", "मेरा PIN 98409 है"),
        ("2.wav", "मेरा PIN 9840 है", "मेरा PIN 98409 है"),
    ]:
        (tmp_path / name).write_bytes(client.speak(said, "hi-IN", VOICE))
        lines.append({"file": name, "text": written, "style": "normal", "lang": "hi-IN"})
    (tmp_path / "lines.json").write_text(json.dumps(lines), encoding="utf-8")
    report = control_report(client, tmp_path)
    assert (report["false_alarms"], report["total"]) == (1, 2)
    assert [row["passed"] for row in report["rows"]] == [True, False]
