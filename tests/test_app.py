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

    def speak(self, text, lang, speaker):
        self.texts.append(text)
        if self.error:
            raise self.error
        if text.startswith("<"):
            return to_wav(__import__("numpy").concatenate([noise(3), tone(3)]))
        return to_wav(tone(6))


@pytest.fixture
def setup():
    voice, store = Voice(), MemoryStore()
    site.app.dependency_overrides = {
        site.get_voice: lambda: voice,
        site.get_store: lambda: store,
        site.unlocked: lambda: None,  # the lock has its own tests
    }
    yield TestClient(site.app), voice, store
    site.app.dependency_overrides = {}


def ask(client, **changes):
    return client.post("/api/live", json={"text": LINE, "style": "whisper", **changes})


def test_returns_both_clips_and_how_long_the_style_lasted(setup):
    client, voice, _ = setup
    body = ask(client).json()
    assert voice.texts == [LINE, "<whisper>" + LINE]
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
