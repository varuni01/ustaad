import pytest

from tests.fakes import FakeClient, drops_last_digit, fails_at_random, fails_first_try_only
from ustaad import duel
from ustaad.duel import confirm, run_duel
from ustaad.sarvam_client import BudgetExceeded, ServiceError

VOICE = "simran_enhi_companion"


def play(client, skill="numbers", **kwargs):
    return list(run_duel(client, skill, "hi-IN", VOICE, **kwargs))


def test_perfect_voice_survives_every_level():
    events = play(FakeClient())
    assert events[-1]["type"] == "survived"
    assert events[-1]["level"] == 10
    assert events[-1]["stopped_by"] is None


def test_known_bug_is_found_and_shrunk_to_one_number():
    events = play(FakeClient(drops_last_digit))
    last = events[-1]
    assert last["type"] == "candidate"
    assert last["text"] == "98410"
    assert last["original"] == "कल मेरा नया number 98410 note करो"
    assert last["kind"] == "digits"
    assert last["level"] == 1


def test_shrinking_steps_are_visible_as_they_happen():
    events = play(FakeClient(drops_last_digit))
    steps = [event for event in events if event["type"] == "shrink"]
    assert any(step["still_fails"] for step in steps)
    assert any(not step["still_fails"] for step in steps)


def test_one_off_failure_is_not_a_candidate():
    events = play(FakeClient(fails_first_try_only))
    assert events[-1]["type"] == "survived"
    flaky = [e for e in events if e["type"] == "level_passed" and e["flaky"]]
    assert [e["level"] for e in flaky] == [1]


@pytest.mark.parametrize("limit", [1, 2, 3, 7, 12])
def test_call_limit_is_never_exceeded(limit):
    client = FakeClient(drops_last_digit)
    events = play(client, max_calls=limit)
    assert client.speak_calls <= limit
    assert events[-1]["type"] in ("candidate", "survived")


def test_limit_reached_before_any_failure_reports_levels_passed():
    last = play(FakeClient(), max_calls=4)[-1]
    assert (last["type"], last["level"], last["stopped_by"]) == ("survived", 4, "limit")


def test_can_be_stopped_from_outside():
    client = FakeClient()
    last = play(client, should_stop=lambda: client.speak_calls >= 2)[-1]
    assert (last["level"], last["stopped_by"]) == (2, "limit")


@pytest.mark.parametrize("error", [ServiceError("speech failed (HTTP 503)"), BudgetExceeded("over")])
def test_service_problems_are_errors_not_failures(error):
    events = play(FakeClient(speak_error=error))
    assert events[-1]["type"] == "error"
    assert not any(event["type"] in ("failure", "candidate") for event in events)


def test_whisper_that_drops_out_is_a_failure(monkeypatch):
    monkeypatch.setattr(duel, "measure", lambda wav: {"loudness_db": -20, "longest_voiced": 1.5})
    events = play(FakeClient(replies=[]), skill="whisper")
    assert events[-1]["type"] == "candidate"
    assert events[-1]["kind"] == "cue_missing"
    assert "<whisper>" in events[-1]["text"]


def test_shout_is_compared_with_the_same_words_untagged(monkeypatch):
    monkeypatch.setattr(duel, "measure", lambda wav: {"loudness_db": -20, "longest_voiced": 1.5})
    events = play(FakeClient(replies=[]), skill="shout")
    assert events[-1]["kind"] == "cue_missing"
    assert "<shout>" in events[-1]["text"]


def test_confirm_accepts_a_repeatable_bug():
    result = confirm(FakeClient(drops_last_digit), "98409", "मेरा number", "digits", "numbers", "hi-IN", VOICE)
    assert (result["fails"], result["tries"], result["twin_passed"]) == (5, 5, True)
    assert result["repeatable"]
    assert len(result["attempts"]) == 6


def test_confirm_rejects_when_the_twin_also_fails():
    result = confirm(FakeClient(drops_last_digit), "98409", "12345", "digits", "numbers", "hi-IN", VOICE)
    assert not result["twin_passed"] and not result["repeatable"]


@pytest.mark.parametrize("seed", range(20))
def test_random_failures_are_never_confirmed(seed):
    client = FakeClient(fails_at_random(seed))
    last = play(client)[-1]
    if last["type"] == "candidate":
        result = confirm(client, last["text"], last["twin"], last["kind"], "numbers", "hi-IN", VOICE)
        assert not result["repeatable"]


def test_line_whose_easy_twin_also_fails_is_set_aside_and_the_duel_goes_on():
    client = FakeClient(lambda text, call: text.replace("कल", "") if "98410" in text or call == 3 else text)
    events = play(client)
    aside = [e for e in events if e["type"] == "set_aside"]
    assert [e["level"] for e in aside] == [1]
    assert events[-1]["type"] == "survived" and events[-1]["level"] == 10


def test_misheard_words_in_a_whisper_are_not_blamed_on_the_voice(monkeypatch):
    # The recogniser misheard 2 of 3 real human whispers, so its words prove nothing here.
    monkeypatch.setattr(duel, "measure", lambda wav: {"loudness_db": -35, "longest_voiced": 0.0})
    client = FakeClient(lambda text, call: "कुछ और ही", replies=[])
    events = play(client, skill="whisper", max_level=3)
    assert events[-1]["type"] == "survived"
    attempt = next(e for e in events if e["type"] == "attempt")
    assert attempt["heard"] == "कुछ और ही"


def test_chance_based_whisper_failures_need_three_agreeing_takes(monkeypatch):
    takes = iter([1.5, 1.5, 0.0, 0.0, 0.0])
    monkeypatch.setattr(duel, "measure", lambda wav: {"loudness_db": -35, "longest_voiced": next(takes)})
    events = play(FakeClient(replies=[]), skill="whisper", max_level=1)
    assert events[-1]["type"] == "survived"
    assert events[-2] == {"type": "level_passed", "level": 1, "flaky": True}
