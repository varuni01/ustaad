import numpy as np
import pytest

from tests.test_checker import noise, to_wav, tone
from ustaad.endurance import curve, endurance

RATE = 16000


def high(seconds):
    return 0.3 * np.sin(2 * np.pi * 300 * np.arange(int(seconds * RATE)) / RATE)


PLAIN = to_wav(tone(10))


def test_whisper_held_to_the_end():
    result = endurance("whisper", to_wav(noise(10)), PLAIN, words=20)
    assert result.lasted_words == 20
    assert result.share == pytest.approx(1.0)


def test_whisper_lost_halfway():
    result = endurance("whisper", to_wav(np.concatenate([noise(5), tone(5)])), PLAIN, words=20)
    assert result.lasted_words == pytest.approx(10, abs=1)
    assert result.share == pytest.approx(0.5, abs=0.07)


def test_brief_flicker_is_not_the_breaking_point():
    wav = to_wav(np.concatenate([noise(4), tone(0.6), noise(5.4)]))
    assert endurance("whisper", wav, PLAIN, words=20).lasted_words == 20


def test_shout_is_judged_by_pitch_against_the_same_words_untagged():
    wav = to_wav(np.concatenate([high(5), tone(5)]))
    assert endurance("shout", wav, PLAIN, words=20).lasted_words == pytest.approx(10, abs=1)
    assert endurance("shout", PLAIN, PLAIN, words=20).lasted_words == 0


def test_pauses_are_not_counted_either_way():
    wav = to_wav(np.concatenate([noise(3), np.zeros(RATE * 3), noise(4)]))
    result = endurance("whisper", wav, PLAIN, words=20)
    assert result.share == pytest.approx(1.0)
    assert None in result.timeline


def test_styles_we_cannot_measure_are_refused():
    with pytest.raises(ValueError):
        endurance("sad", PLAIN, PLAIN, words=5)


def test_curve_averages_clips_by_position():
    held, lost = [True] * 10, [True] * 5 + [False] * 5
    assert curve([held, lost], parts=2) == [1.0, 0.5]
    assert curve([[None, None, True, True]], parts=2) == [None, 1.0]
