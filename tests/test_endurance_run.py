import json

import pytest

from scripts.endurance_run import jobs, record
from scripts.translate_passages import as_one_sentence, problem_with
from tests.fakes import FakeClient
from ustaad.sarvam_client import ServiceError

LINES = {"hi-IN": {"secret": "एक दो"}, "pa-IN": {"secret": "ਇੱਕ ਦੋ"}}


def test_every_voice_gets_each_style_and_one_plain_take():
    planned = jobs(LINES, ["pa-IN"], ["v"], takes=2)
    assert [(style, take) for _, _, _, style, take in planned] == [
        ("plain", 0), ("whisper", 0), ("whisper", 1), ("shout", 0), ("shout", 1),
    ]


def test_saves_tagged_clips_and_never_pays_twice(tmp_path):
    client = FakeClient()
    planned = jobs(LINES, ["pa-IN"], ["v"], takes=1)
    assert record(lambda: client, LINES, planned, tmp_path, workers=1) == []
    assert sorted(p.name for p in tmp_path.glob("*.wav")) == [
        "pa-v-secret-plain-0.wav", "pa-v-secret-shout-0.wav", "pa-v-secret-whisper-0.wav",
    ]
    record(lambda: client, LINES, planned, tmp_path, workers=1)
    assert client.speak_calls == 3


def test_failed_calls_are_reported_and_leave_no_file(tmp_path):
    client = FakeClient(speak_error=ServiceError("speech failed (HTTP 429)"))
    failed = record(lambda: client, LINES, jobs(LINES, ["pa-IN"], ["v"], 1), tmp_path, workers=1)
    assert len(failed) == 3 and not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "text, fine",
    [("ਇੱਕ ਲੰਬਾ ਵਾਕ, ਬਿਨਾਂ ਰੁਕੇ", True), ("ਇੱਕ। ਦੋ", False), ("One. Two", False), ("one two.", True), ("क" * 481, False), ("", False)],
)
def test_a_passage_must_be_one_sentence_that_fits(text, fine):
    assert (problem_with(text) is None) == fine


def test_joins_sentences_with_commas_and_keeps_the_ending():
    assert as_one_sentence("One. Two! Three.") == "One, Two, Three."
    assert as_one_sentence("ਇੱਕ। ਦੋ।") == "ਇੱਕ, ਦੋ।"
    assert as_one_sentence("one.two") == "one, two"
    assert as_one_sentence("one two") == "one two"
