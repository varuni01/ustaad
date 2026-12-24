import subprocess

import pytest

from scripts.check_public import find_leaks, load_terms


def git(root, *args):
    base = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*base, *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "ok.txt").write_text("fine", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "first")
    return tmp_path


def test_clean_repo_passes(repo):
    assert find_leaks(repo, ["secretname"]) == []


def test_finds_term_in_staged_file_ignoring_case(repo):
    (repo / "duel.json").write_text('{"m": "SecretName"}', encoding="utf-8")
    git(repo, "add", ".")
    assert find_leaks(repo, ["secretname"]) == ["file: duel.json"]


def test_finds_term_in_commit_message(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "add secretname")
    assert find_leaks(repo, ["secretname"]) == ["git history"]


def test_finds_term_deleted_from_files_but_still_in_history(repo):
    (repo / "ok.txt").write_text("secretname", encoding="utf-8")
    git(repo, "commit", "-qam", "a")
    (repo / "ok.txt").write_text("fine", encoding="utf-8")
    git(repo, "commit", "-qam", "b")
    assert find_leaks(repo, ["secretname"]) == ["git history"]


def test_missing_or_empty_term_list_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        load_terms(tmp_path / "missing.txt")
    (tmp_path / "empty.txt").write_text("\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_terms(tmp_path / "empty.txt")
