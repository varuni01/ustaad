import io
import wave

import numpy as np
import pytest

from ustaad.checker import check_cue, check_words, measure, normalise, strip_tags

RATE = 16000


def to_wav(samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def tone(seconds, level=0.3):
    return level * np.sin(2 * np.pi * 200 * np.arange(int(seconds * RATE)) / RATE)


def noise(seconds, level=0.1):
    return level * np.random.default_rng(1).standard_normal(int(seconds * RATE))


@pytest.mark.parametrize(
    "expected, heard",
    [
        ("मेरा number 98409 है", "मेरा number 98,409 है।"),
        ("मेरा PIN 98409 है", "मेरा pin ९८४०९ है"),
        ("Call 98409 50950", "call 9840950950"),
        ("दो बजे आना", "2 बजे आना"),
        ("काम कर दो", "काम करदो"),
        ("वो गया है", "वो गया हैं"),
        ("Friday को मिलते हैं!", "friday को मिलते हैं"),
        ("<whisper>वो घर गया [SIGH]</whisper>", "वो घर गया"),
    ],
)
def test_harmless_differences_pass(expected, heard):
    verdict = check_words(expected, heard)
    assert verdict.passed, verdict


@pytest.mark.parametrize(
    "expected, heard, kind",
    [
        ("PIN 98409", "PIN 9840", "digits"),
        ("PIN 98409", "PIN 98490", "digits"),
        ("कल सुबह दिल्ली जाना है", "कल दिल्ली जाना है", "missing"),
        ("कल सुबह दिल्ली जाना है", "", "missing"),
        ("वो घर गया", "वो घर घर गया", "extra"),
        ("<whisper>वो घर गया", "whisper वो घर गया", "tag_spoken"),
    ],
)
def test_real_failures_are_named(expected, heard, kind):
    verdict = check_words(expected, heard)
    assert not verdict.passed
    assert verdict.kind == kind


def test_swapped_word_reports_both_sides():
    verdict = check_words("कल दिल्ली जाना है", "कल मुंबई जाना है")
    assert verdict.kind == "missing"
    assert "दिल्ली" in verdict.detail and "मुंबई" in verdict.detail


def test_vowel_signs_stay_in_words():
    assert normalise("ਮੇਰਾ फ़ोन") == ["ਮੇਰਾ", "फोन"]


def test_strip_tags_keeps_words():
    assert strip_tags("<happy>Hi [LAUGH] there</happy>").split() == ["Hi", "there"]


def test_measure_finds_a_pause_inside_speech_only():
    gap = np.zeros(RATE)
    result = measure(to_wav(np.concatenate([gap, tone(1), gap, tone(1), gap, gap])))
    assert result["longest_pause"] == pytest.approx(1.0, abs=0.1)
    assert result["duration"] == pytest.approx(6.0)


def test_noise_is_less_voiced_than_a_tone():
    assert measure(to_wav(tone(1)))["voiced_ratio"] > 0.9
    assert measure(to_wav(noise(1)))["voiced_ratio"] < 0.1


def test_loudness_rises_with_level():
    quiet = measure(to_wav(tone(1, 0.1)))["loudness_db"]
    loud = measure(to_wav(tone(1, 0.2)))["loudness_db"]
    assert loud - quiet == pytest.approx(6.0, abs=0.2)


def test_silence_does_not_crash():
    result = measure(to_wav(np.zeros(RATE)))
    assert result["voiced_ratio"] == 0 and result["longest_pause"] == 0


def test_finds_the_longest_stretch_of_normal_voice():
    dropped = np.concatenate([noise(1), tone(1), noise(1)])
    assert measure(to_wav(dropped))["longest_voiced"] == pytest.approx(1.0, abs=0.2)
    assert measure(to_wav(noise(2)))["longest_voiced"] == 0


def test_whisper_fails_when_it_drops_out_even_if_mostly_whispered():
    assert check_cue("whisper", {"voiced_ratio": 0.3, "longest_voiced": 0.2}, None).passed
    dropped = check_cue("whisper", {"voiced_ratio": 0.3, "longest_voiced": 0.9}, None)
    assert dropped.kind == "cue_missing"
    assert "0.9" in dropped.detail


def test_measures_typical_pitch():
    assert measure(to_wav(tone(1)))["pitch"] == pytest.approx(12 * np.log2(200), abs=0.2)
    assert measure(to_wav(noise(1)))["pitch"] is None


def test_shout_is_heard_in_pitch_not_loudness():
    plain = {"pitch": 90.0, "loudness_db": -20}
    assert check_cue("shout", {"pitch": 97.0, "loudness_db": -20}, plain).passed
    missed = check_cue("shout", {"pitch": 90.5, "loudness_db": -10}, plain)
    assert missed.kind == "cue_missing"
    assert not check_cue("shout", {"pitch": None, "loudness_db": -10}, plain).passed


@pytest.mark.parametrize(
    "expected, heard",
    [
        ("Diwali की रात में", "दिवाली की रात में"),
        ("पर वो फोन नहीं उठा रहा", "पर वो phone नहीं उठा रहा।"),
        ("मालिक को 4500 रुपये हैं", "मालिक को ₹4500 हैं।"),
        ("मालिक को 4500 रुपये देने हैं", "मालिक को चार हज़ार पाँच सौ रुपये देने हैं।"),
        ("मुझे 25000 रुपये दो", "मुझे पच्चीस हजार रुपए दो"),
        ("कुल 102 लोग", "कुल एक सौ दो लोग"),
        ("कुल 150000 लोग", "कुल डेढ़ लाख लोग"),
        ("code 456 है", "code चार पाँच छह है"),
        ("ये बहुत शांत है", "यह बहुत शांत है।"),
        ("स्कूल में teacher", "School में teacher"),
        ("कल सुबह 9 बजे मिलना है", "कल सुबह 9:00 बजे मिलना है"),
        ("दीये जलाए गए", "दिए जलाए गए।"),
    ],
)
def test_other_ways_of_writing_the_same_speech_pass(expected, heard):
    verdict = check_words(expected, heard)
    assert verdict.passed, verdict


@pytest.mark.parametrize(
    "expected, heard, kind",
    [
        ("4500 रुपये देने हैं", "चार हज़ार छह सौ रुपये देने हैं", "digits"),
        ("4500 रुपये देने हैं", "₹450 देने हैं", "digits"),
        ("मेरा phone खो गया", "मेरा पानी खो गया", "missing"),
        ("Diwali की रात", "दुकान की रात", "missing"),
        ("सुबह 9 बजे मिलना है", "सुबह 9:30 बजे मिलना है", "digits"),
    ],
)
def test_tolerance_does_not_hide_real_mistakes(expected, heard, kind):
    assert check_words(expected, heard).kind == kind


@pytest.mark.parametrize("hindi, english", [("पुलिस", "police"), ("ऑफ़िस", "office"), ("साइकिल", "cycle")])
def test_soft_c_sounds_like_s(hindi, english):
    assert check_words(f"मेरा {hindi} है", f"मेरा {english} है").passed
