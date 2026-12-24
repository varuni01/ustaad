"""The duel: raise the level until the voice fails, then shrink the failure."""

from ustaad.challenger import SINGLE_SENTENCE_SKILLS, next_challenge
from ustaad.checker import TAG, check_cue, check_words, measure, strip_tags
from ustaad.sarvam_client import BudgetExceeded, ServiceError
from ustaad.shrinker import shrink_steps

CONFIRM_TRIES = 5
CONFIRM_FAILS = 4
# Takes that must agree. Whispering fails by chance from take to take, so it needs more.
AGREEING = 2
AGREEING_WHISPER = 3


class _LimitReached(Exception):
    pass


class _Stage:
    """Performs lines and judges them, within a limit on paid speech calls."""

    def __init__(self, client, skill, lang, speaker, max_calls=None, should_stop=lambda: False):
        self.client, self.skill, self.lang, self.speaker = client, skill, lang, speaker
        self.max_calls, self.should_stop = max_calls, should_stop
        self.calls = 0
        self.plain_sounds = {}

    def _speak(self, text):
        if self.should_stop() or (self.max_calls is not None and self.calls >= self.max_calls):
            raise _LimitReached
        self.calls += 1
        return self.client.speak(text, self.lang, self.speaker)

    def _check_cue(self, text, sound):
        if self.skill == "whisper":
            return check_cue(self.skill, sound, None)
        plain = " ".join(strip_tags(text).split())
        if plain not in self.plain_sounds:
            self.plain_sounds[plain] = measure(self._speak(plain))
        return check_cue(self.skill, sound, self.plain_sounds[plain])

    def attempt(self, text, purpose):
        wav = self._speak(text)
        info = dict(self.client.last_speech_info)
        heard = self.client.listen(wav, self.lang)
        sound = measure(wav)
        verdict = check_words(text, heard)
        if self.skill == "whisper" and TAG.search(text) and verdict.kind != "tag_spoken":
            # Saaras misheard 2 of 3 real human whispers, so only the sound is judged.
            verdict = self._check_cue(text, sound)
        elif verdict.passed and self.skill in SINGLE_SENTENCE_SKILLS and TAG.search(text):
            verdict = self._check_cue(text, sound)
        return {
            "type": "attempt",
            "purpose": purpose,
            "model_label": self.client.model_label,
            "text": text,
            "heard": heard,
            "passed": verdict.passed,
            "kind": verdict.kind,
            "detail": verdict.detail,
            "sound": sound,
            "audio": wav,
            **info,
        }

    def majority(self, text, purpose, kind=None, first=None):
        """Yield attempts until enough agree. Returns the failure kind, or None."""
        needed = AGREEING_WHISPER if self.skill == "whisper" else AGREEING
        kinds = [first["kind"]] if first else []
        while len(kinds) < 2 * needed - 1:
            event = self.attempt(text, purpose)
            yield event
            kinds.append(event["kind"])
            for value in set(kinds) - {None}:
                if kinds.count(value) == needed and kind in (None, value):
                    return value
            if kinds.count(None) == needed:
                return None
        return None


def _shrink(stage, text, kind, found):
    """Update found['text'] as smaller failures are proven, so a limit loses nothing."""
    steps = shrink_steps(text)
    candidate = next(steps, None)
    while candidate is not None:
        still_fails = (yield from stage.majority(candidate, "shrink", kind)) is not None
        yield {"type": "shrink", "text": candidate, "still_fails": still_fails}
        if still_fails:
            found["text"] = candidate
        try:
            candidate = steps.send(still_fails)
        except StopIteration:
            return


def run_duel(client, skill, lang, speaker, max_level=10, max_calls=60, should_stop=lambda: False):
    stage = _Stage(client, skill, lang, speaker, max_calls, should_stop)
    history, passed_level, found = [], 0, None
    try:
        for level in range(1, max_level + 1):
            challenge = next_challenge(client, skill, level, lang, history)
            yield {"type": "challenge", "level": level, "skill": skill, "text": challenge.text, "twin": challenge.twin}
            first = stage.attempt(challenge.text, "perform")
            yield first
            kind = None
            if not first["passed"]:
                kind = yield from stage.majority(challenge.text, "repeat", first=first)
            if kind is None:
                passed_level = level
                history.append(challenge.text)
                yield {"type": "level_passed", "level": level, "flaky": not first["passed"]}
                continue
            twin = stage.attempt(challenge.twin, "twin")
            yield twin
            if not twin["passed"]:
                # The easy version fails too, so the difficult part is not to blame.
                yield {"type": "set_aside", "level": level, "kind": kind, "text": challenge.text}
                continue
            found = {
                "type": "candidate",
                "skill": skill,
                "level": level,
                "kind": kind,
                "text": challenge.text,
                "original": challenge.text,
                "twin": challenge.twin,
                "model_label": client.model_label,
                "fully_shrunk": False,
            }
            yield {"type": "failure", "level": level, "kind": kind, "text": challenge.text}
            yield from _shrink(stage, challenge.text, kind, found)
            found["fully_shrunk"] = True
            yield found
            return
        yield {"type": "survived", "skill": skill, "level": passed_level, "stopped_by": None}
    except _LimitReached:
        yield found or {"type": "survived", "skill": skill, "level": passed_level, "stopped_by": "limit"}
    except (ServiceError, BudgetExceeded) as error:
        yield {"type": "error", "level_passed": passed_level, "message": str(error), "unfinished": found}


def confirm(client, text, twin, kind, skill, lang, speaker):
    """Checks 1 and 2 of 4: does it fail again, and does the easy twin pass?"""
    stage = _Stage(client, skill, lang, speaker)
    attempts = [stage.attempt(text, "confirm") for _ in range(CONFIRM_TRIES)]
    fails = sum(attempt["kind"] == kind for attempt in attempts)
    twin_attempt = stage.attempt(twin, "twin")
    return {
        "fails": fails,
        "tries": CONFIRM_TRIES,
        "twin_passed": twin_attempt["passed"],
        "repeatable": fails >= CONFIRM_FAILS and twin_attempt["passed"],
        "attempts": [*attempts, twin_attempt],
    }
