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

# Hindi numbers are irregular up to 99, so each one is listed.
HINDI_TO_99 = """शून्य|एक|दो|तीन|चार|पांच पाँच|छह छः छे|सात|आठ|नौ
दस|ग्यारह|बारह|तेरह|चौदह|पंद्रह पन्द्रह|सोलह|सत्रह|अठारह|उन्नीस
बीस|इक्कीस|बाईस बाइस|तेईस तेइस|चौबीस|पच्चीस|छब्बीस|सत्ताईस सत्ताइस|अट्ठाईस अट्ठाइस अठाईस|उनतीस उन्तीस
तीस|इकतीस इकत्तीस|बत्तीस|तैंतीस|चौंतीस|पैंतीस|छत्तीस|सैंतीस|अड़तीस|उनतालीस उन्तालीस
चालीस|इकतालीस|बयालीस|तैंतालीस|चौवालीस चवालीस|पैंतालीस|छियालीस|सैंतालीस|अड़तालीस|उनचास
पचास|इक्यावन|बावन|तिरपन तिरेपन|चौवन|पचपन|छप्पन|सत्तावन|अट्ठावन अठावन|उनसठ
साठ|इकसठ|बासठ|तिरसठ तिरेसठ|चौंसठ|पैंसठ|छियासठ|सड़सठ|अड़सठ|उनहत्तर
सत्तर|इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|पचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उनासी
अस्सी|इक्यासी|बयासी|तिरासी|चौरासी|पचासी|छियासी|सत्तासी|अट्ठासी अठासी|नवासी
नब्बे|इक्यानवे|बानवे|तिरानवे|चौरानवे|पचानवे पंचानवे|छियानवे|सत्तानवे|अट्ठानवे अठानवे|निन्यानवे"""
MULTIPLIERS = {"सौ": 100, "हजार": 1000, "लाख": 100_000, "करोड": 10_000_000}
FRACTIONS = {"डेढ": 1.5, "ढाई": 2.5}

RUPEES = "रुपये"
SAME_MEANING = {
    **dict.fromkeys(["रुपए", "रुपया", "रुपयों", "rupees", "rupee", "rs", "ਰੁਪਏ"], RUPEES),
    "यह": "ये",
    "वह": "वो",
}
# Consonant sounds only: enough to match फोन with phone without a full transliterator.
SOUNDS = dict(
    zip(
        "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
        "k k g g n c c j j n t t d d n t t d d n p f b b m y r l v s s s h l".split(),
    )
)
SAME_SOUND = 0.8

# Provisional, until checked against real whispered and shouted recordings.
WHISPER_MAX_NORMAL_VOICE = 0.6  # seconds in a row that may sound like a normal voice
RAISED_PITCH = 3.0  # semitones above the plain version

FRAME_SECONDS = 0.03
SILENCE_BELOW_LOUDEST = 0.05
VOICED_CORRELATION = 0.5
PITCH_RANGE_HZ = (70, 400)
# Normal speech has short unvoiced sounds, so judge voicing over 0.3 s at a time.
WINDOW_FRAMES = 10
NORMAL_VOICE_SHARE = 0.7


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
HINDI_VALUES = {
    normalise(spelling)[0]: value
    for value, spellings in enumerate(HINDI_TO_99.replace("\n", "|").split("|"))
    for spelling in spellings.split()
}


def _spoken_numbers_to_digits(words):
    """Turn चार हजार पांच सौ into 4500, and चार पांच छह into 4 5 6."""
    out, total, pending, active = [], 0, None, False

    def finish():
        nonlocal total, pending, active
        if active:
            out.append(str(int(total + (pending or 0))))
        total, pending, active = 0, None, False

    for word in words:
        if word in HINDI_VALUES or word in FRACTIONS:
            if pending is not None:
                finish()
            pending, active = HINDI_VALUES.get(word, FRACTIONS.get(word)), True
        elif word in MULTIPLIERS:
            total += (1 if pending is None else pending) * MULTIPLIERS[word]
            pending, active = None, True
        else:
            finish()
            out.append(NUMBER_WORDS.get(word, word))
    finish()
    return out


def _canonical(text):
    text = re.sub(r"₹\s*(\d[\d,]*)", rf"\1 {RUPEES}", text)
    text = re.sub(r"(?<=\d):00(?!\d)", "", text)
    words = (re.sub("[िी](?:ये|ए)$", "िए", word) for word in normalise(text))  # दीये, दिए
    return [SAME_MEANING.get(word, word) for word in words]


def _sound(word):
    """Rough consonant outline of a word in Latin, Devanagari or Gurmukhi."""
    if word.isascii():
        for old, new in (("sch", "sk"), ("ph", "f"), ("sh", "s"), ("ch", "C"), ("ck", "k"), ("x", "ks")):
            word = word.replace(old, new)
        word = re.sub("c(?=[eiy])", "s", word)  # police, office
        word = word.translate(str.maketrans("cqwz", "kkvj")).replace("C", "c")
        outline = re.sub(r"[aeiouy]|(?<=[bdgkpt])h", "", word)
    else:
        # Gurmukhi letters sit at a fixed distance from their Devanagari twins.
        letters = (chr(ord(c) - 0x100) if "\u0a00" <= c <= "\u0a7f" else c for c in word)
        outline = "".join(SOUNDS.get(c, "n" if c in "ंँ" else "") for c in letters)
    return re.sub(r"(.)\1+", r"\1", outline)


def _same_word(a, b):
    if a.isascii() != b.isascii():
        a, b = _sound(a), _sound(b)
        return bool(a and b) and _similar(a, b) >= SAME_SOUND
    return _similar(a, b) >= SAME_WORD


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
    same = [[_same_word(e, h) for h in heard] for e in expected]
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
    want, got = _canonical(strip_tags(expected)), _canonical(heard)

    spoken = sorted(tag for tag in tags if tag in got and tag not in want)
    if spoken:
        return Verdict(False, "tag_spoken", f"heard tag: {', '.join(spoken)}")

    want_digits, want_words = _split_digits(want)
    got_digits, got_words = _split_digits(got)
    if want_digits != got_digits:
        # The recogniser may write "दो" as "2", so compare in digits before failing.
        want_digits, want_words = _split_digits(_spoken_numbers_to_digits(want))
        got_digits, got_words = _split_digits(_spoken_numbers_to_digits(got))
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


def analyse(wav):
    """Per 30 ms frame: is there speech, is it voiced, and at what pitch (semitones)?"""
    samples, rate = _read_wav(wav)
    size = int(rate * FRAME_SECONDS)
    frames = samples[: len(samples) // size * size].reshape(-1, size)
    levels = np.sqrt((frames**2).mean(axis=1))
    active = levels > levels.max(initial=0) * SILENCE_BELOW_LOUDEST
    centred = frames - frames.mean(axis=1, keepdims=True)
    power = (centred**2).sum(axis=1) + 1e-12
    lags = range(int(rate / PITCH_RANGE_HZ[1]), int(rate / PITCH_RANGE_HZ[0]) + 1)
    # Longer lags overlap less, so scale each one up to compare them fairly.
    match = np.stack(
        [(centred[:, :-lag] * centred[:, lag:]).sum(axis=1) * size / (size - lag) for lag in lags], axis=1
    ) / power[:, None]
    voiced = active & (match.max(axis=1) > VOICED_CORRELATION)
    # Multiples of the true period match almost as well, so take the first strong peak.
    falling = np.column_stack([match[:, :-1] >= match[:, 1:], np.ones(len(match), bool)])
    first = (falling & (match >= 0.95 * match.max(axis=1, keepdims=True))).argmax(axis=1)
    pitch = np.where(voiced, 12 * np.log2(rate / (first + lags[0])), np.nan)
    return levels, active, voiced, pitch


def _longest_voiced(voiced):
    if len(voiced) < WINDOW_FRAMES:
        return 0.0
    share = np.convolve(voiced, np.ones(WINDOW_FRAMES) / WINDOW_FRAMES, mode="valid")
    longest = run = 0
    for normal in share >= NORMAL_VOICE_SHARE - 1e-9:
        run = run + 1 if normal else 0
        longest = max(longest, run)
    return (longest + WINDOW_FRAMES - 1) * FRAME_SECONDS if longest else 0.0


def measure(wav):
    levels, active, voiced, pitch = analyse(wav)
    samples, rate = _read_wav(wav)
    result = {
        "duration": len(samples) / rate,
        "loudness_db": -100.0,
        "pitch": None,
        "voiced_ratio": 0.0,
        "longest_voiced": 0.0,
        "longest_pause": 0.0,
    }
    where = np.flatnonzero(active)
    if len(where) == 0:
        return result
    result["loudness_db"] = float(20 * np.log10(np.sqrt((levels[where] ** 2).mean())))
    if voiced.sum() >= 5:
        result["pitch"] = float(np.nanmedian(pitch))
    result["voiced_ratio"] = float(voiced[where].mean())
    result["longest_voiced"] = _longest_voiced(voiced.astype(float))
    result["longest_pause"] = float((np.diff(where, prepend=where[0] - 1).max() - 1) * FRAME_SECONDS)
    return result


def check_cue(skill, tagged, plain):
    """Did the tag change the sound? `plain` is the same line untagged, for shouting."""
    if skill == "whisper":
        stretch = tagged["longest_voiced"]
        passed = stretch < WHISPER_MAX_NORMAL_VOICE
        detail = f"normal voice for up to {stretch:.1f} s in a row"
    elif skill == "shout":
        if tagged["pitch"] is None or plain["pitch"] is None:
            return Verdict(False, "cue_missing", "no clear pitch to compare")
        raised = tagged["pitch"] - plain["pitch"]
        passed = raised >= RAISED_PITCH
        detail = f"pitch {raised:+.1f} semitones vs plain"
    else:
        raise ValueError(f"No automatic check for {skill}")
    return Verdict(passed, None if passed else "cue_missing", detail)
