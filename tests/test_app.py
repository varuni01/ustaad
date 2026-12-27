import json

import pytest
from fastapi.testclient import TestClient

import app as site
from tests.test_checker import noise, to_wav, tone
from ustaad.live_limits import LOCK_SECONDS, MemoryStore, acquire, release
from ustaad.sarvam_client import ServiceError

LINE = "दरवाज़े के पीछे कोई खड़ा है"


class Voice:
    """Whispers for the first half of a tagged line, then talks normally."""

    model_label = "latest"

    def __init__(self, error=None):
        self.texts, self.error = [], error
        self.heard, self.listen_error = LINE, None
        self.replies, self.prompts = [], []

    def speak(self, text, lang, speaker):
        self.texts.append(text)
        if self.error:
            raise self.error
        if text.startswith("<"):
            return to_wav(__import__("numpy").concatenate([noise(3), tone(3)]))
        return to_wav(tone(6))

    def listen(self, wav, lang):
        if self.listen_error:
            raise self.listen_error
        return self.heard

    def think(self, system, user):
        self.prompts.append(user)
        if self.error:
            raise self.error
        return self.replies.pop(0)


@pytest.fixture
def setup():
    voice, store = Voice(), MemoryStore()
    site.app.dependency_overrides = {
        site.get_voice: lambda: voice,
        site.get_store: lambda: store,
    }
    yield TestClient(site.app), voice, store
    site.app.dependency_overrides = {}


def ask(client, **changes):
    return client.post("/api/live", json={"text": LINE, "style": "whisper", **changes})


def test_returns_both_clips_and_how_long_the_style_lasted(setup):
    client, voice, _ = setup
    body = ask(client).json()
    assert sorted(voice.texts) == sorted([LINE, "<whisper>" + LINE])
    assert body["words"] == 6 and 1 <= body["lasted_words"] <= 4
    assert body["styled"] and body["plain"] and True in body["timeline"]


@pytest.mark.parametrize(
    "changes",
    [
        {"text": "   "},
        {"text": "एक"},
        {"text": "क " * 250},
        {"text": "<whisper>मेरी बात सुनो"},
        {"text": "रुको [LAUGH] ज़रा"},
        {"style": "angry"},
    ],
)
def test_bad_input_never_reaches_the_voice(setup, changes):
    client, voice, _ = setup
    assert ask(client, **changes).status_code == 422
    assert voice.texts == []


def test_daily_limit_stops_paid_calls(setup, monkeypatch):
    client, voice, _ = setup
    monkeypatch.setenv("LIVE_DAILY_CAP", "1")
    assert ask(client).status_code == 200
    assert ask(client).status_code == 429
    assert len(voice.texts) == 2


def test_only_one_live_test_at_a_time(setup):
    client, voice, store = setup
    assert acquire(store, 10) == "ok"
    assert ask(client).status_code == 429
    assert voice.texts == []
    release(store)
    assert ask(client).status_code == 200


def test_lock_is_released_after_a_failure_and_expires_by_itself(setup):
    client, voice, store = setup
    voice.error = ServiceError("speech failed (HTTP 422)")
    reply = ask(client)
    assert reply.status_code == 503 and "422" not in reply.text
    assert acquire(store, 10) == "ok"
    assert store.expiry["ustaad:live:lock"] == LOCK_SECONDS


def test_no_paid_call_when_the_counter_is_unreachable(setup):
    client, voice, _ = setup

    class Broken:
        def set(self, *args, **kwargs):
            raise ConnectionError

    site.app.dependency_overrides[site.get_store] = lambda: Broken()
    assert ask(client).status_code == 503
    assert voice.texts == []


def test_saaras_reports_whether_every_word_was_heard(setup):
    client, voice, _ = setup
    assert ask(client).json()["words_heard"] is True
    voice.heard = "दरवाज़े के पीछे खड़ा है"
    body = ask(client).json()
    assert body["words_heard"] is False and body["heard"] == voice.heard


def test_result_survives_when_saaras_fails(setup):
    client, voice, _ = setup
    voice.listen_error = ServiceError("transcription failed (HTTP 400)")
    reply = ask(client)
    assert reply.status_code == 200
    assert reply.json()["words_heard"] is None and reply.json()["lasted_words"] >= 1


LONG_LINE = " ".join(["दरवाज़े"] * 45)


def written(line):
    return json.dumps({"line": line}, ensure_ascii=False)


def test_105b_writes_a_long_line_for_the_chosen_style(setup):
    client, voice, _ = setup
    voice.replies = [written(LONG_LINE)]
    reply = client.post("/api/line", json={"style": "whisper"})
    assert reply.json() == {"text": LONG_LINE}
    assert "whisper" in voice.prompts[0] and voice.texts == []


@pytest.mark.parametrize(
    "bad",
    ["not json", "[]", written("छोटी सी बात"), written("<whisper>" + LONG_LINE), written("door " * 45), written(LONG_LINE * 3)],
)
def test_an_unusable_line_is_asked_for_again(setup, bad):
    client, voice, _ = setup
    voice.replies = [bad, written(LONG_LINE)]
    assert client.post("/api/line", json={"style": "shout"}).json() == {"text": LONG_LINE}
    voice.replies = [bad] * 3
    reply = client.post("/api/line", json={"style": "shout"})
    assert reply.status_code == 503 and "write your own" in reply.text


def test_a_short_line_is_sent_back_with_its_length(setup):
    client, voice, _ = setup
    voice.replies = [written("छोटी सी बात"), written(LONG_LINE)]
    client.post("/api/line", json={"style": "whisper"})
    assert "3 words" in voice.prompts[1] and "छोटी सी बात" in voice.prompts[1]


def test_written_lines_have_their_own_daily_limit(setup, monkeypatch):
    client, voice, _ = setup
    monkeypatch.setenv("LIVE_DAILY_CAP", "1")
    voice.replies = [written(LONG_LINE)] * 2
    assert client.post("/api/line", json={"style": "shout"}).status_code == 200
    assert client.post("/api/line", json={"style": "shout"}).status_code == 429
    assert len(voice.prompts) == 1
    assert ask(client).status_code == 200


def test_default_limit_is_30_a_day(setup, monkeypatch):
    monkeypatch.delenv("LIVE_DAILY_CAP", raising=False)
    client, _, _ = setup
    assert [ask(client).status_code for _ in range(31)] == [200] * 30 + [429]


def test_api_docs_are_not_public(setup):
    client, _, _ = setup
    assert [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
