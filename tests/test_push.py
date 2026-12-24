"""Tests for ``pubcheck.push``: git's ``pre-push`` hook, on a temporary repo, no network."""

import io
import subprocess

import pytest
from test_diff import TOKEN, _git, commit, repo  # noqa: F401  (a fixture)

from pubcheck import push

URL = "https://github.com/octo/app.git"
PROFILE = (
    "Her name is Ada and she is 9 years old. She was born in Ulm and lives with her "
    "brother. Her best friend is Bo. She loves chess."
)
ZERO = "0" * 40


@pytest.fixture(autouse=True)
def _no_registry(monkeypatch):
    """The detectors alone: no acquaint on the machine that runs the tests."""
    monkeypatch.setattr("pubcheck.core.audience_vocabulary", lambda *a, **k: ([], False))


def sha(root, ref="HEAD"):
    return subprocess.run(
        ["git", "rev-parse", ref], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


def pushing(root, *, private=False, remote_sha=ZERO, **kwargs):
    out = io.StringIO()
    code = push.main(
        "origin",
        URL,
        refs=[f"refs/heads/topic {sha(root)} refs/heads/topic {remote_sha}\n"],
        out=out,
        repo_dir=root,
        visibility={"octo/app": private},
        **kwargs,
    )
    return code, out.getvalue()


@pytest.mark.parametrize(
    "text, category", [(PROFILE, "person-profile"), (TOKEN, "credential")]
)
def test_a_finding_stops_the_push_and_is_never_quoted(repo, text, category):
    commit(repo, {"notes.txt": text + "\n"})
    code, said = pushing(repo)
    assert code == 1 and "notes.txt" in said and category in said
    assert text not in said and "Ada" not in said


def test_a_line_removed_by_a_later_commit_is_still_published(repo):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    commit(repo, {"notes.txt": "nothing\n"})
    assert pushing(repo)[0] == 1


def test_a_large_file_is_read_whole(repo):
    filler = "a line of ordinary text\n" * 20_000  # about 480,000 characters
    commit(repo, {"book.ipynb": filler + PROFILE + "\n" + filler})
    code, said = pushing(repo)
    assert code == 1 and said.count("book.ipynb") == 1


def test_a_commit_message_is_read(repo):
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", PROFILE)
    code, said = pushing(repo)
    assert code == 1 and push.MESSAGE in said


def test_what_the_remote_has_is_not_read_again(repo):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    had = sha(repo)
    commit(repo, {"b.txt": "b\n"})
    assert pushing(repo, remote_sha=had) == (0, "")


def test_private_clean_and_deleted_pass_in_silence(repo):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    assert pushing(repo, private=True) == (0, "")
    _git(repo, "reset", "-q", "--hard", "main")
    commit(repo, {"b.txt": "b\n"})
    assert pushing(repo) == (0, "")
    gone = [f"(delete) {ZERO} refs/heads/x {sha(repo)}"]
    report = push.check_push(
        gone, remote="origin", url=URL, repo_dir=repo, visibility={"octo/app": False}
    )
    assert report == push.PushReport()


def test_what_cannot_be_checked_passes_and_says_so(repo, monkeypatch):
    commit(repo, {"b.txt": "b\n" * 100})
    code, said = pushing(repo, max_chars=10)
    assert code == 0 and "too large" in said

    def broken(*args, **kwargs):
        raise ValueError(PROFILE)

    code, said = pushing(repo, check=broken)
    assert code == 0 and "ValueError" in said and "Ada" not in said


def test_the_override_lets_one_push_go(repo, monkeypatch):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    monkeypatch.setenv(push.OVERRIDE_ENV, "1")
    code, said = pushing(repo)
    assert code == 0 and "not checked" in said


def test_the_writers_own_name_is_no_finding(repo, monkeypatch):
    terms = [
        {"term": t, "entity": f"person:{i}"}
        for i, t in enumerate(["Octo", "Tee Vee", "Zed Quux"])
    ]
    monkeypatch.setattr(
        "pubcheck.core.audience_vocabulary", lambda *a, **k: (terms, True)
    )
    _git(repo, "config", "user.name", "Tee Vee")
    commit(repo, {"setup.cfg": "author = Tee Vee, octo\n"})
    assert pushing(repo) == (0, "")
    commit(repo, {"b.txt": "thanks to Zed Quux\n"})
    code, said = pushing(repo)
    assert code == 1 and "registry" in said and "Quux" not in said
