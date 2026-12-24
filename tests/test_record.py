import numpy as np

from scripts.record import PLAN, file_name, is_silent, missing, page


def test_page_shows_every_line_with_its_number_and_voice():
    html = page()
    assert 'charset="utf-8"' in html
    for number, (style, text) in enumerate(PLAN, 1):
        assert text in html
        assert f'id="line-{number}" class="{style}"' in html


def test_only_asks_for_lines_without_a_recording(tmp_path):
    for number in range(1, len(PLAN) + 1):
        if number not in (5, 17):
            (tmp_path / file_name(number)).write_bytes(b"x")
    assert missing(tmp_path) == [5, 17]


def test_notices_when_the_microphone_recorded_nothing():
    assert is_silent(np.zeros((16000, 1), dtype="int16"))
    quiet_whisper = (np.random.default_rng(1).standard_normal((16000, 1)) * 300).astype("int16")
    assert not is_silent(quiet_whisper)
