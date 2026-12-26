"""The one server function: test a visitor's line live.

Pages and recordings are static files in public/. On Vercel they are served directly;
on your own computer this app serves them too:  python -m uvicorn app:app
"""

import base64
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from ustaad.endurance import endurance
from ustaad.live_limits import MemoryStore, acquire, release
from ustaad.sarvam_client import BudgetExceeded, SarvamClient, ServiceError

load_dotenv()

VOICE = "roopa_hi_narration"
MAX_CHARS = 400  # the model takes 500, tag included
BUDGET_PER_TEST_RS = 5
DEFAULT_DAILY_CAP = 60
UNAVAILABLE = "Live practice is not available right now. The recordings above still play."

app = FastAPI()


class Line(BaseModel):
    text: str
    style: Literal["whisper", "shout"]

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


@app.post("/api/live")
def live(line: Line, voice=Depends(get_voice), store=Depends(get_store)):
    cap = int(os.environ.get("LIVE_DAILY_CAP", DEFAULT_DAILY_CAP))
    try:
        state = acquire(store, cap)
    except Exception:
        raise HTTPException(503, UNAVAILABLE) from None
    if state == "busy":
        raise HTTPException(429, "Ustaad is listening to someone else. Try again in a moment.")
    if state == "capped":
        raise HTTPException(429, "Today's live tests are used up. The recordings above still play.")
    try:
        plain = voice.speak(line.text, "hi-IN", VOICE)
        styled = voice.speak(f"<{line.style}>{line.text}", "hi-IN", VOICE)
    except (ServiceError, BudgetExceeded):
        raise HTTPException(503, UNAVAILABLE) from None
    finally:
        release(store)
    words = len(line.text.split())
    result = endurance(line.style, styled, plain, words)
    return {
        "style": line.style,
        "words": words,
        "lasted_words": result.lasted_words,
        "timeline": result.timeline,
        "styled": base64.b64encode(styled).decode(),
        "plain": base64.b64encode(plain).decode(),
    }


if not os.environ.get("VERCEL"):
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "public", html=True))
