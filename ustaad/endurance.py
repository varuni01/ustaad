"""How long does a voice stay in the style it was asked for?"""

from dataclasses import dataclass

import numpy as np

from ustaad.checker import RAISED_PITCH, analyse

WINDOW_FRAMES = 20  # 0.6 s
MIN_SPEECH_FRAMES = 6  # fewer than this in a window counts as a pause
WHISPER_MAX_VOICED = 0.5
LOOK_AHEAD = 5  # windows, 3 s: a shorter lapse is a flicker, not the breaking point


@dataclass(frozen=True)
class Endurance:
    share: float  # of the speech that stayed in style
    lasted_words: int
    timeline: list  # one entry per 0.6 s: True, False or None for a pause


def _timeline(style, wav, plain_wav):
    _, active, voiced, pitch = analyse(wav)
    where = np.flatnonzero(active)
    if len(where) == 0:
        return []
    if style == "shout":
        plain_pitch = analyse(plain_wav)[3]
        needed = np.nanmedian(plain_pitch) + RAISED_PITCH
    timeline = []
    for start in range(where[0], where[-1] + 1, WINDOW_FRAMES):
        window = slice(start, min(start + WINDOW_FRAMES, where[-1] + 1))
        speech = active[window]
        if speech.sum() < MIN_SPEECH_FRAMES:
            timeline.append(None)
        elif style == "whisper":
            timeline.append(bool(voiced[window][speech].mean() < WHISPER_MAX_VOICED))
        else:
            heard = pitch[window][voiced[window]]
            timeline.append(bool(np.median(heard) >= needed) if len(heard) >= 3 else None)
    return timeline


def endurance(style, wav, plain_wav, words):
    """`plain_wav` is the same voice and words without the tag."""
    if style not in ("whisper", "shout"):
        raise ValueError(f"No automatic measure for {style}: people have to judge it")
    timeline = _timeline(style, wav, plain_wav)
    judged = [(i, kept) for i, kept in enumerate(timeline) if kept is not None]
    if not judged:
        return Endurance(0.0, 0, timeline)
    lasted = words
    for n, (i, kept) in enumerate(judged):
        ahead = [k for _, k in judged[n : n + LOOK_AHEAD]]
        # Near the end there is too little left to tell a flicker from a break.
        if not kept and len(ahead) >= 3 and sum(ahead) < len(ahead) / 2:
            lasted = round(i / len(timeline) * words)
            break
    return Endurance(sum(kept for _, kept in judged) / len(judged), lasted, timeline)


def curve(timelines, parts=5):
    """Average share in style at each position, over many clips."""
    rows = []
    for timeline in timelines:
        chunks = np.array_split(np.array(timeline, dtype=object), parts)
        rows.append([[k for k in chunk if k is not None] for chunk in chunks])
    result = []
    for position in zip(*rows):
        shares = [np.mean(kept) for kept in position if kept]
        result.append(float(np.mean(shares)) if shares else None)
    return result
