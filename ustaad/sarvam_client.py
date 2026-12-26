"""Every call to Sarvam goes through here, so cost and errors are handled once."""

import base64
import io
import os
import time
import wave

import httpx
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

FLASH_MODEL = "bulbul:v4-flash"
STT_MODEL = "saaras:v4"
CHAT_MODEL = "sarvam-105b"
TRANSLATE_MODEL = "mayura:v1"

TTS_RS_PER_1K_CHARS = {FLASH_MODEL: 2.0}
STT_RS_PER_MINUTE = 0.49
TRANSLATE_RS_PER_1K_CHARS = 2.0
CHAT_RS_PER_INPUT_TOKEN = 10 / 1_000_000
CHAT_RS_PER_OUTPUT_TOKEN = 25 / 1_000_000
CHAT_MAX_TOKENS = 2048

RETRY_STATUSES = {429, 502, 503, 504}
RETRY_DELAYS = (2, 5)
# Our own retries replace the SDK's, so a call is never repeated unexpectedly.
NO_SDK_RETRY = {"max_retries": 0}


class ServiceError(Exception):
    """A Sarvam call failed. This says nothing about how well the voice performs."""


class BudgetExceeded(Exception):
    """The next call could cost more than the remaining budget."""


class SarvamClient:
    def __init__(self, tts_model, budget_rs, tts_price=None, sdk=None, sleep=time.sleep):
        price = TTS_RS_PER_1K_CHARS.get(tts_model, tts_price)
        if price is None:
            raise ValueError("Set SARVAM_TTS_PRICE: this model has no known price")
        self.tts_model = tts_model
        self.model_label = "flash" if tts_model == FLASH_MODEL else "latest"
        self.budget_rs = budget_rs
        self.spent_rs = 0.0
        self.last_speech_info = {}
        self._tts_price = price
        self._sleep = sleep
        self._sdk = sdk or SarvamAI(
            api_subscription_key=os.environ["SARVAM_API_KEY"], timeout=90
        )

    @classmethod
    def from_env(cls, budget_rs, tts_model=None):
        price = os.environ.get("SARVAM_TTS_PRICE")
        return cls(
            tts_model or os.environ.get("SARVAM_TTS_MODEL") or FLASH_MODEL,
            budget_rs,
            tts_price=float(price) if price else None,
        )

    def speak(self, text, lang, speaker):
        cost = len(text) / 1000 * self._tts_price
        response = self._call(
            "speech",
            cost,
            self._sdk.text_to_speech.convert,
            text=text,
            language_code=lang,
            speaker=speaker,
            model=self.tts_model,
            speech_sample_rate=16000,
            output_audio_codec="wav",
        )
        self.spent_rs += cost
        self.last_speech_info = {
            "request_id": response.request_id,
            "warnings": response.warnings or [],
        }
        return base64.b64decode(response.audios[0])

    def listen(self, wav, lang):
        with wave.open(io.BytesIO(wav)) as audio:
            seconds = audio.getnframes() / audio.getframerate()
        cost = seconds / 60 * STT_RS_PER_MINUTE
        response = self._call(
            "transcription",
            cost,
            self._sdk.speech_to_text.transcribe,
            file=("speech.wav", wav, "audio/wav"),
            model=STT_MODEL,
            mode="codemix",
            language_code=lang,
        )
        self.spent_rs += cost
        return response.transcript

    def translate(self, text, source, target):
        cost = len(text) / 1000 * TRANSLATE_RS_PER_1K_CHARS
        response = self._call(
            "translation",
            cost,
            self._sdk.text.translate,
            input=text,
            source_language_code=source,
            target_language_code=target,
            model=TRANSLATE_MODEL,
            mode="modern-colloquial",  # the way people speak, not write
        )
        self.spent_rs += cost
        return response.translated_text

    def think(self, system, user):
        # A token is at least one byte, so this never underestimates the cost.
        input_bytes = len((system + user).encode("utf-8"))
        worst_case = (
            input_bytes * CHAT_RS_PER_INPUT_TOKEN
            + CHAT_MAX_TOKENS * CHAT_RS_PER_OUTPUT_TOKEN
        )
        response = self._call(
            "chat",
            worst_case,
            self._sdk.chat.completions_v2,
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            reasoning_effort="low",
            max_tokens=CHAT_MAX_TOKENS,
        )
        usage = response.usage
        self.spent_rs += (
            usage.prompt_tokens * CHAT_RS_PER_INPUT_TOKEN
            + usage.completion_tokens * CHAT_RS_PER_OUTPUT_TOKEN
        )
        return response.choices[0].message.content or ""

    def _call(self, service, cost, function, **kwargs):
        if self.spent_rs + cost > self.budget_rs:
            raise BudgetExceeded(f"Budget of Rs {self.budget_rs:g} reached")
        for delay in (*RETRY_DELAYS, None):
            try:
                return function(**kwargs, request_options=NO_SDK_RETRY)
            except ApiError as error:
                if error.status_code in RETRY_STATUSES and delay is not None:
                    self._sleep(delay)
                    continue
                # The body can name the model, so only the status is passed on.
                raise ServiceError(f"{service} failed (HTTP {error.status_code})") from None
            except httpx.HTTPError as error:
                raise ServiceError(f"{service} failed ({type(error).__name__})") from None
