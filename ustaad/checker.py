"""Compare what was written with what was heard, and measure how it sounded."""

import io
import re
import unicodedata
import wave
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np

EMOTION_TAGS = ("happy", "sad", "angry", "fear", "confused", "whisper", "shout")
SOUND_TAGS = ("laugh", "cry", "sigh", "cough")
TAG = re.compile(r"</?[a-z]+>|\[/?[a-z]+\]", re.IGNORECASE)

SAME_WORD = 0.6  # spelling variation, e.g. है / हैं
SAME_PHRASE = 0.8  # spacing variation, e.g. कर दो / करदो

NUKTAS = "\u093c\u0a3c"
NUMBER_WORDS = {
    word: str(value)
    for value, words in enumerate(
        [
            "zero शून्य जीरो ਜ਼ੀਰੋ ਸਿਫਰ",
            "one एक ਇੱਕ ਇਕ",
            "two दो दोन ਦੋ",
            "three तीन ਤਿੰਨ",
            "four चार ਚਾਰ",
            "five पांच पाँच पाच ਪੰਜ",
            "six छह छः सहा ਛੇ",
            "seven सात ਸੱਤ",
            "eight आठ ਅੱਠ",
            "nine नौ नऊ ਨੌਂ",
            "ten दस दहा ਦਸ",
        ]
    )
    for word in words.split()
}

# Provisional: to be replaced by values from real normal/whispered/shouted recordings.
WHISPER_MAX_VOICED_SHARE = 0.6  # of the plain version's voiced ratio
SHOUT_MIN_GAIN_DB = 3.0  # louder than the plain version

FRAME_SECONDS = 0.03
SILENCE_BELOW_LOUDEST = 0.05
VOICED_CORRELATION = 0.5
PITCH_RANGE_HZ = (70, 400)


@dataclass(frozen=True)
class Verdict:
    passed: bool
    kind: str | None = None  # digits, missing, extra, tag_spoken or cue_missing
    detail: str = ""


def strip_tags(text):
    return TAG.sub(" ", text)


def normalise(text):
    """Split into words, ignoring case, punctuation, nuktas and digit style."""
    out = []
    for char in unicodedata.normalize("NFC", text).lower():
        category = unicodedata.category(char)
        if char in NUKTAS or char in "'’" or category == "Cf":
            continue
        if category == "Nd":
            out.append(str(unicodedata.digit(char)))
        elif category[0] in "PS" and char != ",":
            out.append(" ")
        else:
            out.append(char)
    joined = re.sub(r"(?<=\d),(?=\d)", "", "".join(out))
    return joined.replace(",", " ").split()


NUMBER_WORDS = {normalise(word)[0]: digit for word, digit in NUMBER_WORDS.items()}


def _split_digits(words):
    digits, rest = "", []
    for word in words:
        digits += "".join(re.findall(r"\d", word))
        letters = re.sub(r"\d", "", word)
        if letters:
            rest.append(letters)
    return digits, rest


def _similar(a, b):
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _unmatched(expected, heard):
    """Align the words in order; return (missing, extra) pairs for each gap."""
    rows, cols = len(expected), len(heard)
    same = [[_similar(e, h) >= SAME_WORD for h in heard] for e in expected]
    best = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in reversed(range(rows)):
        for j in reversed(range(cols)):
            best[i][j] = max(
                best[i + 1][j], best[i][j + 1], same[i][j] + best[i + 1][j + 1]
            )
    gaps, missing, extra, i, j = [], [], [], 0, 0
    while i < rows and j < cols:
        if same[i][j] and best[i][j] == 1 + best[i + 1][j + 1]:
            gaps.append((missing, extra))
            missing, extra = [], []
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            missing.append(expected[i])
            i += 1
        else:
            extra.append(heard[j])
            j += 1
    gaps.append((missing + expected[i:], extra + heard[j:]))
    return [gap for gap in gaps if gap[0] or gap[1]]


def _is_spacing_only(expected, heard):
    a, b = "".join(expected), "".join(heard)
    return bool(a and b) and _similar(a, b) >= SAME_PHRASE


def check_words(expected, heard):
    tags = {re.sub(r"[^a-z]", "", tag.lower()) for tag in TAG.findall(expected)}
    want, got = normalise(strip_tags(expected)), normalise(heard)

    spoken = sorted(tag for tag in tags if tag in got and tag not in want)
    if spoken:
        return Verdict(False, "tag_spoken", f"heard tag: {', '.join(spoken)}")

    want_digits, want_words = _split_digits(want)
    got_digits, got_words = _split_digits(got)
    if want_digits != got_digits:
        # The recogniser may write "दो" as "2", so compare in digits before failing.
        want_digits, want_words = _split_digits([NUMBER_WORDS.get(w, w) for w in want])
        got_digits, got_words = _split_digits([NUMBER_WORDS.get(w, w) for w in got])
        if want_digits != got_digits:
            detail = f"expected {want_digits or 'none'}, heard {got_digits or 'none'}"
            return Verdict(False, "digits", detail)

    if "".join(want_words) == "".join(got_words):
        return Verdict(True)
    gaps = [gap for gap in _unmatched(want_words, got_words) if not _is_spacing_only(*gap)]
    missing = [word for gap in gaps for word in gap[0]]
    extra = [word for gap in gaps for word in gap[1]]
    if missing:
        detail = f"missing: {' '.join(missing)}"
        if extra:
            detail += f"; heard instead: {' '.join(extra)}"
        return Verdict(False, "missing", detail)
    if extra:
        return Verdict(False, "extra", f"extra: {' '.join(extra)}")
    return Verdict(True)


def _read_wav(wav):
    with wave.open(io.BytesIO(wav)) as audio:
        if audio.getsampwidth() != 2:
            raise ValueError("Only 16-bit WAV is supported")
        rate, channels = audio.getframerate(), audio.getnchannels()
        raw = audio.readframes(audio.getnframes())
    samples = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
    return samples.reshape(-1, channels).mean(axis=1), rate


def _is_voiced(frame, rate):
    frame = frame - frame.mean()
    power = np.dot(frame, frame)
    if power == 0:
        return False
    size = len(frame)
    lags = range(int(rate / PITCH_RANGE_HZ[1]), int(rate / PITCH_RANGE_HZ[0]) + 1)
    # Longer lags overlap less, so scale each one up to compare them fairly.
    peak = max(np.dot(frame[:-lag], frame[lag:]) * size / (size - lag) for lag in lags)
    return peak / power > VOICED_CORRELATION


def measure(wav):
    samples, rate = _read_wav(wav)
    result = {
        "duration": len(samples) / rate,
        "loudness_db": -100.0,
        "voiced_ratio": 0.0,
        "longest_pause": 0.0,
    }
    size = int(rate * FRAME_SECONDS)
    frames = samples[: len(samples) // size * size].reshape(-1, size)
    if not frames.any():
        return result
    levels = np.sqrt((frames**2).mean(axis=1))
    active = np.flatnonzero(levels > levels.max() * SILENCE_BELOW_LOUDEST)
    speech = frames[active]
    result["loudness_db"] = float(20 * np.log10(np.sqrt((speech**2).mean())))
    result["voiced_ratio"] = float(np.mean([_is_voiced(f, rate) for f in speech]))
    result["longest_pause"] = float((np.diff(active, prepend=active[0] - 1).max() - 1) * FRAME_SECONDS)
    return result


def check_cue(skill, tagged, plain):
    """Did the tag change the sound, compared with the same words untagged?"""
    if skill == "whisper":
        limit = plain["voiced_ratio"] * WHISPER_MAX_VOICED_SHARE
        passed = tagged["voiced_ratio"] <= limit
        detail = f"voicing {tagged['voiced_ratio']:.2f} vs {plain['voiced_ratio']:.2f} plain"
    elif skill == "shout":
        gain = tagged["loudness_db"] - plain["loudness_db"]
        passed = gain >= SHOUT_MIN_GAIN_DB
        detail = f"{gain:+.1f} dB vs plain"
    else:
        raise ValueError(f"No automatic check for {skill}")
    return Verdict(passed, None if passed else "cue_missing", detail)
