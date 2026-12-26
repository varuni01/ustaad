import json

import pytest

from scripts.build_listening_test import build
from scripts.score_listening import read_code, score

WORDS = {"secret": "एक दो", "argument": "एक दो", "emergency": "एक दो"}


@pytest.fixture
def built(tmp_path):
    from tests.test_checker import noise, to_wav, tone

    clips = tmp_path / "clips"
    clips.mkdir()
    for voice in ("a", "b", "c"):
        for passage in WORDS:
            for style in ("whisper", "shout", "plain"):
                sound = noise(4) if style == "whisper" else tone(4)
                (clips / f"{voice}-{passage}-{style}-0.wav").write_bytes(to_wav(sound))
    key = build(clips, tmp_path / "site", tmp_path / "key.json", WORDS)
    return tmp_path, key


def test_mixes_styles_and_gives_nothing_away(built):
    folder, key = built
    assert sorted(c["style"] for c in key) == ["plain"] * 2 + ["shout"] * 2 + ["whisper"] * 4
    assert {c["voice"] for c in key if c["style"] == "whisper"} == {"a", "b", "c"}
    names = sorted(p.name for p in (folder / "site").iterdir())
    assert names == [f"{n}.wav" for n in range(1, 9)]
    assert json.loads((folder / "key.json").read_text(encoding="utf-8")) == key


def test_same_choice_every_time_so_clips_cannot_be_hand_picked(built, tmp_path):
    folder, key = built
    again = build(folder / "clips", tmp_path / "again", tmp_path / "k2.json", WORDS)
    assert again == key


def test_reads_a_code_and_rejects_a_damaged_one():
    code = "U1 " + " ".join(f"{n}:wn7.2" if n == 1 else f"{n}:ss-" for n in range(1, 9))
    answers = read_code(code)
    assert answers[1] == {"start": "w", "end": "n", "changed_at": 7.2}
    assert answers[2] == {"start": "s", "end": "s", "changed_at": None}
    for bad in ("", "U1 1:wn7.2", code.replace("U1", "X"), code.replace("1:wn", "1:qq")):
        with pytest.raises(ValueError):
            read_code(bad)


def test_scores_what_listeners_heard():
    key = [
        {"clip": 1, "style": "whisper", "broke_at": 7.0},
        {"clip": 2, "style": "shout", "broke_at": None},
        {"clip": 3, "style": "plain", "broke_at": None},
    ]
    people = [
        {1: dict(start="w", end="n", changed_at=8.0), 2: dict(start="s", end="s", changed_at=None), 3: dict(start="n", end="n", changed_at=None)},
        {1: dict(start="w", end="w", changed_at=None), 2: dict(start="s", end="n", changed_at=9.0), 3: dict(start="n", end="n", changed_at=None)},
    ]
    result = score(people, key)
    assert result["whisper"] == {"answers": 2, "started_in_style": 2, "ended_in_style": 1, "heard_a_change": 1}
    assert result["shout"]["ended_in_style"] == 1
    assert result["plain"] == {"answers": 2, "started_in_style": 2, "ended_in_style": 2, "heard_a_change": 0}
    assert result["seconds_after_measured_break"] == [1.0]
