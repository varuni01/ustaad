"""The server: a passcode lock and the locked results. It never calls Sarvam.

The page itself is static (public/) and says nothing about results. Results and
recordings live in site_data/ and are only handed out after the passcode.
Run on your own computer with:  python -m uvicorn app:app
"""

import hashlib
import hmac
import os
import re
import time
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

DATA = Path(__file__).parent / "site_data"
COOKIE = "ustaad_key"
UNLOCK_TRIES_PER_MINUTE = 20
UNAVAILABLE = "The lock is not working right now. Try again shortly."

app = FastAPI()


class MemoryStore:
    """Counts unlock tries on one computer. Online, Redis does it: instances share no memory."""

    def __init__(self):
        self.values = {}

    def incr(self, key):
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def expire(self, key, seconds):
        pass  # one computer, one short run: nothing to clean up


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
        raise HTTPException(503, UNAVAILABLE)  # guesses cannot be counted, so stay locked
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
        raise HTTPException(503, UNAVAILABLE) from None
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


if not os.environ.get("VERCEL"):
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "public", html=True))
