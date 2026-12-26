import base64
import io
import wave
from types import SimpleNamespace

import pytest
from sarvamai.core.api_error import ApiError

from ustaad.sarvam_client import BudgetExceeded, SarvamClient, ServiceError

FLASH = "bulbul:v4-flash"


def make_wav(seconds=1.0, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(seconds * rate))
    return buf.getvalue()


class StubSDK:
    """Stands in for the network. `errors` are raised before any success."""

    def __init__(self, errors=()):
        self.errors = list(errors)
        self.calls = []
        self.text_to_speech = SimpleNamespace(convert=self._speak)
        self.speech_to_text = SimpleNamespace(transcribe=self._listen)
        self.chat = SimpleNamespace(completions_v2=self._think)
        self.text = SimpleNamespace(translate=self._translate)

    def _record(self, kwargs):
        self.calls.append(kwargs)
        if self.errors:
            raise self.errors.pop(0)

    def _speak(self, **kwargs):
        self._record(kwargs)
        audio = base64.b64encode(make_wav()).decode()
        return SimpleNamespace(audios=[audio], request_id="r1", warnings=["tag changed"])

    def _listen(self, **kwargs):
        self._record(kwargs)
        return SimpleNamespace(transcript="नमस्ते")

    def _translate(self, **kwargs):
        self._record(kwargs)
        return SimpleNamespace(translated_text="ਸਤ ਸ੍ਰੀ ਅਕਾਲ")

    def _think(self, **kwargs):
        self._record(kwargs)
        message = SimpleNamespace(content='{"text": "x"}')
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=1000)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def make_client(sdk, budget=100.0, model=FLASH, **kwargs):
    return SarvamClient(model, budget, sdk=sdk, sleep=lambda s: None, **kwargs)


def test_speak_returns_decoded_audio_and_keeps_warnings():
    client = make_client(StubSDK())
    assert client.speak("नमस्ते", "hi-IN", "simran_enhi_companion") == make_wav()
    assert client.last_speech_info == {"request_id": "r1", "warnings": ["tag changed"]}


def test_listen_does_not_hint_the_answer():
    sdk = StubSDK()
    assert make_client(sdk).listen(make_wav(), "hi-IN") == "नमस्ते"
    assert sdk.calls[0]["mode"] == "codemix"
    assert sdk.calls[0]["language_code"] == "hi-IN"
    assert "keyterms" not in sdk.calls[0]


def test_costs_are_counted_per_service():
    client = make_client(StubSDK())
    client.speak("a" * 1000, "hi-IN", "s")
    assert client.spent_rs == pytest.approx(2.0)
    client.listen(make_wav(60), "hi-IN")
    assert client.spent_rs == pytest.approx(2.49)
    client.think("system", "user")
    assert client.spent_rs == pytest.approx(2.525)


def test_budget_stops_the_call_before_it_is_made():
    sdk = StubSDK()
    with pytest.raises(BudgetExceeded):
        make_client(sdk, budget=1.0).speak("a" * 1000, "hi-IN", "s")
    assert sdk.calls == []


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_busy_errors_are_retried_twice(status):
    sdk = StubSDK([ApiError(status_code=status), ApiError(status_code=status)])
    make_client(sdk).speak("hi", "hi-IN", "s")
    assert len(sdk.calls) == 3


@pytest.mark.parametrize("status", [400, 402, 403, 422])
def test_permanent_errors_are_not_retried(status):
    sdk = StubSDK([ApiError(status_code=status)])
    with pytest.raises(ServiceError):
        make_client(sdk).speak("hi", "hi-IN", "s")
    assert len(sdk.calls) == 1


def test_error_does_not_leak_the_response_body():
    sdk = StubSDK([ApiError(status_code=400, body="secret-model rejected")])
    with pytest.raises(ServiceError) as caught:
        make_client(sdk).speak("hi", "hi-IN", "s")
    assert "secret-model" not in str(caught.value)
    assert "400" in str(caught.value)


def test_failed_calls_are_not_charged():
    client = make_client(StubSDK([ApiError(status_code=400)]))
    with pytest.raises(ServiceError):
        client.speak("a" * 1000, "hi-IN", "s")
    assert client.spent_rs == 0


def test_unknown_model_needs_a_price():
    with pytest.raises(ValueError):
        make_client(StubSDK(), model="new-model")
    client = make_client(StubSDK(), model="new-model", tts_price=5.0)
    client.speak("a" * 1000, "hi-IN", "s")
    assert client.spent_rs == pytest.approx(5.0)


def test_public_label_hides_unreleased_models():
    assert make_client(StubSDK()).model_label == "flash"
    assert make_client(StubSDK(), model="new-model", tts_price=5.0).model_label == "latest"


def test_translates_into_everyday_speech_and_counts_the_cost():
    sdk = StubSDK()
    client = make_client(sdk)
    assert client.translate("न" * 500, "hi-IN", "pa-IN") == "ਸਤ ਸ੍ਰੀ ਅਕਾਲ"
    assert sdk.calls[0]["mode"] == "modern-colloquial"
    assert sdk.calls[0]["target_language_code"] == "pa-IN"
    assert client.spent_rs == pytest.approx(1.0)
