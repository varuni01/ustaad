import json

import pytest

from tests.fakes import FakeClient
from ustaad.challenger import FALLBACKS, SKILLS, next_challenge, problem_with
from ustaad.sarvam_client import ServiceError


def test_uses_a_valid_reply():
    challenge = next_challenge(FakeClient(), "numbers", 3, "hi-IN", [])
    assert challenge.text == "कल मेरा नया number 98410 note करो"
    assert challenge.twin == "कल मेरा नया number note करो"
    assert (challenge.skill, challenge.level) == ("numbers", 3)


def test_retries_once_then_uses_a_built_in_line():
    client = FakeClient(replies=["not json", '{"text": 5}'])
    challenge = next_challenge(client, "numbers", 1, "hi-IN", [])
    assert client.think_calls == 2
    assert challenge.text in [text for text, _ in FALLBACKS["numbers"]]


def test_no_built_in_line_for_other_languages():
    with pytest.raises(ServiceError):
        next_challenge(FakeClient(replies=[]), "numbers", 1, "pa-IN", [])


def test_repeating_an_old_line_is_rejected():
    old = "मेरा PIN 98409 है"
    reply = json.dumps({"text": old, "twin": "मेरा PIN है"})
    challenge = next_challenge(FakeClient(replies=[reply, reply]), "numbers", 2, "hi-IN", [old])
    assert challenge.text != old


def test_twin_of_a_tagged_line_is_the_same_words_untagged():
    reply = json.dumps({"text": "<whisper>वो सो रहा है", "twin": "something else"})
    challenge = next_challenge(FakeClient(replies=[reply]), "whisper", 1, "hi-IN", [])
    assert challenge.twin == "वो सो रहा है"


@pytest.mark.parametrize("skill", SKILLS)
def test_every_built_in_line_follows_the_rules(skill):
    assert len(FALLBACKS[skill]) == 3
    for text, twin in FALLBACKS[skill]:
        assert problem_with(text, twin, skill) is None, text


@pytest.mark.parametrize(
    "skill, text",
    [
        ("numbers", "कोई number नहीं"),
        ("numbers", "₹500 दे दो"),
        ("numbers", "10:30 बजे आना"),
        ("numbers", "3/11 को आना"),
        ("numbers", "9" * 251),
        ("numbers", "<happy>मेरा PIN 98409 है"),
        ("code_mix", "सिर्फ हिंदी"),
        ("whisper", "बिना tag के"),
        ("whisper", "<whisper>पहला वाक्य। दूसरा वाक्य।"),
        ("whisper", "<whisper>"),
        ("sound_tags", "रुको [YAWN] मैं आया"),
        ("sound_tags", "रुको [LAUGH] मैं [SIGH] आया [LAUGH] हूँ"),
        ("sound_tags", "रुको [LAUGH] मैं आया [/LAUGH]"),
        ("emotion_flip", "<happy>वाह! क्या बात है।"),
        ("emotion_flip", "<happy>वाह <sad>क्या बात है।"),
    ],
)
def test_lines_that_break_the_rules_are_rejected(skill, text):
    assert problem_with(text, "ठीक है", skill)


@pytest.mark.parametrize("skill", SKILLS)
def test_every_level_asks_for_something_harder(skill):
    asked = []

    class Listener(FakeClient):
        def think(self, system, user):
            asked.append(user.split("Topic:")[0])
            return "not json"

    for level in range(1, 11):
        next_challenge(Listener(), skill, level, "hi-IN", [])
    targets = [a.split("Target: ")[1] for a in asked[::2]]
    assert len(set(targets)) == 10
