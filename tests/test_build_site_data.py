import json

from scripts.build_site_data import build
from tests.test_checker import noise, to_wav, tone


def make(folder, name, samples):
    (folder / name).write_bytes(to_wav(samples))


def test_publishes_curves_clips_and_no_private_details(tmp_path):
    clips, out = tmp_path / "clips", tmp_path / "site"
    clips.mkdir()
    make(clips, "voice_a-secret-plain-0.wav", tone(10))
    make(clips, "voice_a-secret-whisper-0.wav", noise(10))
    make(clips, "voice_a-secret-angry-0.wav", tone(10))
    build(clips, out, {"secret": "एक दो तीन चार"})
    data = json.loads((out / "endurance.json").read_text(encoding="utf-8"))
    assert [c["style"] for c in data["clips"]] == ["whisper"]  # angry is not measurable yet
    clip = data["clips"][0]
    assert clip["words"] == 4 and clip["lasted_words"] == 4
    assert (out / clip["file"]).read_bytes() == (clips / "voice_a-secret-whisper-0.wav").read_bytes()
    assert data["curves"]["whisper"][0] == 1.0
    assert data["curves"]["normal speech"][0] == 0.0
    assert data["passages"] == {"secret": "एक दो तीन चार"}
    assert "bulbul" not in json.dumps(data).lower()
