"""The live part: 105B writes a line, the voice performs it, Saaras checks the words.

Pages and recordings are static files in public/. On Vercel they are served directly;
on your own computer this app serves them too:  python -m uvicorn app:app
"""

import base64
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from ustaad.checker import check_words
from ustaad.endurance import endurance
from ustaad.line_writer import MAX_CHARS, write_line
from ustaad.live_limits import MemoryStore, acquire, release
from ustaad.sarvam_client import BudgetExceeded, SarvamClient, ServiceError

load_dotenv()

VOICE = "roopa_hi_narration"
BUDGET_PER_TEST_RS = 5
DEFAULT_DAILY_CAP = 30
UNAVAILABLE = "Live practice is not available right now. The recordings above still play."
NO_LINE = "Sarvam 105B could not write a line this time. Try again, or write your own."

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class LineRequest(BaseModel):
    style: Literal["whisper", "shout"]


class Line(LineRequest):
    text: str

    @field_validator("text")
    @classmethod
    def plain_words(cls, value):
        value = " ".join(value.split())
        if re.search(r"[<>\[\]]", value):
            raise ValueError("Leave out tags and brackets")
        if len(value.split()) < 2 or len(value) > MAX_CHARS:
            raise ValueError(f"Write at least two words, at most {MAX_CHARS} characters")
        return value


def get_voice():
    return SarvamClient.from_env(BUDGET_PER_TEST_RS)


@lru_cache
def _memory_store():
    return MemoryStore()


def get_store():
    if os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL"):
        from upstash_redis import Redis

        return Redis(
            url=os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ["KV_REST_API_URL"],
            token=os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ["KV_REST_API_TOKEN"],
        )
    if os.environ.get("VERCEL"):
        raise HTTPException(503, UNAVAILABLE)  # no shared counter means no paid calls
    return _memory_store()


@contextmanager
def limited(store, kind):
    """Run one paid request, or refuse it before anything is spent."""
    cap = int(os.environ.get("LIVE_DAILY_CAP", DEFAULT_DAILY_CAP))
    try:
        state = acquire(store, cap, kind)
    except Exception:
        raise HTTPException(503, UNAVAILABLE) from None
    if state == "busy":
        raise HTTPException(429, "Ustaad is busy with someone else. Try again in a moment.")
    if state == "capped":
        raise HTTPException(429, "Today's live tests are used up. The recordings above still play.")
    try:
        yield
    except (ServiceError, BudgetExceeded):
        raise HTTPException(503, UNAVAILABLE) from None
    finally:
        release(store, kind)


def hear(voice, wav, text):
    """What Saaras heard. The style result stands even if this check fails."""
    try:
        heard = voice.listen(wav, "hi-IN")
    except (ServiceError, BudgetExceeded):
        return {"heard": None, "words_heard": None}
    return {"heard": heard, "words_heard": check_words(text, heard).passed}


@app.post("/api/line")
def line(request: LineRequest, client=Depends(get_voice), store=Depends(get_store)):
    with limited(store, "line"):
        try:
            return {"text": write_line(client, request.style)}
        except (ServiceError, BudgetExceeded):
            raise HTTPException(503, NO_LINE) from None


@app.post("/api/live")
def live(line: Line, voice=Depends(get_voice), store=Depends(get_store)):
    with limited(store, "live"):
        texts = (line.text, f"<{line.style}>{line.text}")
        with ThreadPoolExecutor(2) as pool:
            plain, styled = pool.map(lambda text: voice.speak(text, "hi-IN", VOICE), texts)
        heard = hear(voice, styled, line.text)
    words = len(line.text.split())
    result = endurance(line.style, styled, plain, words)
    return {
        "style": line.style,
        "words": words,
        "lasted_words": result.lasted_words,
        "timeline": result.timeline,
        "styled": base64.b64encode(styled).decode(),
        "plain": base64.b64encode(plain).decode(),
        **heard,
    }


if not os.environ.get("VERCEL"):
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "public", html=True))
