import json

import pytest
from fastapi.testclient import TestClient

import app as site

CODE = "tanpura-riyaz-test"


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "a-b-whisper-0.wav").write_bytes(b"RIFFxxxx")
    (tmp_path / "endurance.json").write_text(json.dumps({"clips": [], "secret": "finding"}), encoding="utf-8")
    monkeypatch.setattr(site, "DATA", tmp_path)
    monkeypatch.setenv("SITE_PASSCODE", CODE)
    store = site.MemoryStore()
    site.app.dependency_overrides = {site.get_store: lambda: store}
    yield TestClient(site.app)
    site.app.dependency_overrides = {}


def unlock(client, code=CODE):
    return client.post("/api/unlock", json={"passcode": code})


@pytest.mark.parametrize("path", ["/api/data", "/api/audio/a-b-whisper-0.wav"])
def test_results_are_locked(client, path):
    assert client.get(path).status_code == 401


def test_stays_locked_when_guesses_cannot_be_counted(client):
    class Broken:
        def incr(self, key):
            raise ConnectionError

    site.app.dependency_overrides[site.get_store] = lambda: Broken()
    assert unlock(client).status_code == 503
    assert client.get("/api/data").status_code == 401


def test_right_passcode_opens_everything(client):
    assert unlock(client).status_code == 200
    assert client.get("/api/data").json()["secret"] == "finding"
    assert client.get("/api/audio/a-b-whisper-0.wav").content == b"RIFFxxxx"


def test_wrong_passcode_stays_locked(client):
    assert unlock(client, "guess").status_code == 401
    assert client.get("/api/data").status_code == 401


def test_cookie_cannot_be_read_by_scripts_and_does_not_hold_the_passcode(client):
    header = unlock(client).headers["set-cookie"]
    assert "HttpOnly" in header and "samesite=strict" in header.lower()
    assert CODE not in header


def test_forged_cookie_is_rejected(client):
    client.cookies.set("ustaad_key", CODE)
    assert client.get("/api/data").status_code == 401


def test_changing_the_passcode_locks_old_visitors_out(client, monkeypatch):
    unlock(client)
    monkeypatch.setenv("SITE_PASSCODE", "a-new-passcode")
    assert client.get("/api/data").status_code == 401


def test_with_no_passcode_set_nothing_opens(client, monkeypatch):
    monkeypatch.setenv("SITE_PASSCODE", "")
    assert unlock(client, "").status_code in (401, 422)
    assert client.get("/api/data").status_code == 401


def test_guessing_is_slowed_down(client):
    codes = [unlock(client, f"guess-{n}").status_code for n in range(25)]
    assert codes[-1] == 429


@pytest.mark.parametrize("name", ["../endurance.json", "..%2Fendurance.json", "nothing.wav", "endurance.json"])
def test_only_recordings_can_be_fetched(client, name):
    unlock(client)
    assert client.get(f"/api/audio/{name}").status_code == 404
