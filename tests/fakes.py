import io
import json
import random
import re
import wave

from ustaad.checker import strip_tags


def perfect(text, call):
    return text


def drops_last_digit(text, call):
    return re.sub(r"(\d{4,})\d", r"\1", text)


def fails_first_try_only(text, call):
    return drops_last_digit(text, call) if call == 1 else text


def fails_at_random(seed, rate=0.15):
    rng = random.Random(seed)
    return lambda text, call: drops_last_digit(text, call) if rng.random() < rate else text


class FakeClient:
    """A voice whose bugs we know. The audio simply carries the words it 'said'."""

    model_label = "latest"

    def __init__(self, voice=perfect, replies=None, speak_error=None):
        self.voice = voice
        self.replies = replies
        self.speak_error = speak_error
        self.speak_calls = 0
        self.think_calls = 0
        self.spent_rs = 0.0
        self.last_speech_info = {"request_id": "r", "warnings": []}

    def speak(self, text, lang, speaker):
        self.speak_calls += 1
        if self.speak_error:
            raise self.speak_error
        heard = " ".join(strip_tags(self.voice(text, self.speak_calls)).split())
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(heard.encode("utf-16-le"))
        return buf.getvalue()

    def listen(self, wav, lang):
        with wave.open(io.BytesIO(wav)) as w:
            return w.readframes(w.getnframes()).decode("utf-16-le")

    def think(self, system, user):
        self.think_calls += 1
        if self.replies is not None:
            return self.replies.pop(0) if self.replies else "not json"
        number = 98409 + self.think_calls
        return json.dumps(
            {"text": f"कल मेरा नया number {number} note करो", "twin": "कल मेरा नया number note करो"}
        )
