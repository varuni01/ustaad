"""Cut a failing line down to the smallest text that still fails (delta debugging)."""

import re

from ustaad.checker import TAG, strip_tags

UNIT = re.compile(rf"{TAG.pattern}|(?:(?!{TAG.pattern})\S)+", re.IGNORECASE)


def _join(units):
    text = " ".join(units)
    return re.sub(r"(<[a-z]+>) ", r"\1", re.sub(r" (</[a-z]+>)", r"\1", text, flags=re.I), flags=re.I)


def shrink_steps(text, max_checks=20):
    """Yield each text to try; send back True if it still fails. Returns the smallest."""
    units = UNIT.findall(text)
    smallest, tried, chunks = text, set(), 2
    while len(units) > 1:
        size = -(-len(units) // chunks)
        for start in range(0, len(units), size):
            shorter = units[:start] + units[start + size :]
            candidate = _join(shorter)
            if not strip_tags(candidate).strip() or candidate in tried:
                continue
            if len(tried) == max_checks:
                return smallest
            tried.add(candidate)
            if (yield candidate):
                units, smallest, chunks = shorter, candidate, max(chunks - 1, 2)
                break
        else:
            if size == 1:
                break
            chunks = min(chunks * 2, len(units))
    return smallest


def shrink(text, still_fails, max_checks=20):
    steps = shrink_steps(text, max_checks)
    try:
        candidate = next(steps)
        while True:
            candidate = steps.send(still_fails(candidate))
    except StopIteration as done:
        return done.value
