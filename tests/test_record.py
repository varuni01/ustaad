import json

from scripts.record import PLAN, page, recorded


def test_page_shows_every_line_with_its_number_and_voice():
    html = page()
    assert len(PLAN) == 16
    assert 'charset="utf-8"' in html
    for number, (style, text) in enumerate(PLAN, 1):
        assert text in html
        assert f'id="line-{number}" class="{style}"' in html


def test_resumes_after_the_lines_already_kept(tmp_path):
    assert recorded(tmp_path) == []
    lines = [{"file": "01-normal.wav"}, {"file": "02-normal.wav"}]
    (tmp_path / "lines.json").write_text(json.dumps(lines), encoding="utf-8")
    (tmp_path / "01-normal.wav").write_bytes(b"x")
    assert recorded(tmp_path) == lines[:1]
