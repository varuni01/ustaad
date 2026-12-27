"""Protect the credits: for each kind of request, a daily cap and one at a time.

The store is Upstash Redis online, because Vercel instances share no memory.
"""

from datetime import datetime, timezone

LOCK_SECONDS = 180  # longer than any live test, so a crashed run cannot block forever


class MemoryStore:
    """For running on one computer and for tests."""

    def __init__(self):
        self.values, self.expiry = {}, {}

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return None
        self.values[key], self.expiry[key] = value, ex
        return True

    def incr(self, key):
        self.values[key] = int(self.values.get(key, 0)) + 1
        return self.values[key]

    def expire(self, key, seconds):
        self.expiry[key] = seconds

    def delete(self, key):
        self.values.pop(key, None)


def _lock(kind):
    return f"ustaad:{kind}:lock"


def acquire(store, daily_cap, kind="live"):
    """Return "ok", "busy" or "capped"."""
    if not store.set(_lock(kind), "1", nx=True, ex=LOCK_SECONDS):
        return "busy"
    day = f"ustaad:{kind}:{datetime.now(timezone.utc):%Y-%m-%d}"
    used = store.incr(day)
    store.expire(day, 2 * 24 * 3600)
    if used > daily_cap:
        release(store, kind)
        return "capped"
    return "ok"


def release(store, kind="live"):
    store.delete(_lock(kind))
