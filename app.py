"""The server: a passcode lock, the locked results, and the live test.

The page itself is static (public/) and says nothing about results. Results and
recordings live in site_data/ and are only handed out after the passcode.
Run on your own computer with:  python -m uvicorn app:app
"""

import base64
import hashlib
import hmac
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from ustaad.endurance import endurance
from ustaad.live_limits import MemoryStore, acquire, release
from ustaad.sarvam_client import BudgetExceeded, SarvamClient, ServiceError

load_dotenv()

VOICE = "roopa_hi_narration"
DATA = Path(__file__).parent / "site_data"
COOKIE = "ustaad_key"
UNLOCK_TRIES_PER_MINUTE = 20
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


def _key():
    """What the cookie holds: proof of the passcode, never the passcode itself."""
    code = os.environ.get("SITE_PASSCODE", "")
    return hmac.new(code.encode(), b"ustaad", hashlib.sha256).hexdigest() if code else ""


def unlocked(ustaad_key: str = Cookie(default="")):
    key = _key()
    if not key or not hmac.compare_digest(ustaad_key.encode(), key.encode()):
        raise HTTPException(401, "Locked")


class Passcode(BaseModel):
    passcode: str


@app.post("/api/unlock")
def unlock(body: Passcode, response: Response, store=Depends(get_store)):
    try:
        minute = f"ustaad:unlock:{int(time.time() // 60)}"
        tries = store.incr(minute)
        store.expire(minute, 120)
    except Exception:
        raise HTTPException(503, "The lock is not working right now. Try again shortly.") from None
    if tries > UNLOCK_TRIES_PER_MINUTE:
        raise HTTPException(429, "Too many tries. Wait a minute.")
    code = os.environ.get("SITE_PASSCODE", "")
    if not code or not hmac.compare_digest(body.passcode.strip().encode(), code.encode()):
        raise HTTPException(401, "That passcode is not right.")
    response.set_cookie(
        COOKIE, _key(), max_age=30 * 24 * 3600, httponly=True, samesite="strict", secure=bool(os.environ.get("VERCEL"))
    )
    return {"ok": True}


@app.get("/api/data", dependencies=[Depends(unlocked)])
def results():
    return FileResponse(DATA / "endurance.json", media_type="application/json")


@app.get("/api/audio/{name}", dependencies=[Depends(unlocked)])
def recording(name: str):
    if not re.fullmatch(r"[\w-]+\.wav", name) or not (DATA / "audio" / name).is_file():
        raise HTTPException(404, "No such recording")
    return FileResponse(DATA / "audio" / name, media_type="audio/wav")


@app.post("/api/live", dependencies=[Depends(unlocked)])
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
