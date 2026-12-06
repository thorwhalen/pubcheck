"""Tests for ``pubcheck.diff`` and ``public-text-guard diff``: a temporary git repo, no network."""

import subprocess
import sys

import pytest

from pubcheck import diff as df
from pubcheck.__main__ import main

TOKEN = "ghp_" + "A1" * 18


def _git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo with one commit on ``main`` and a ``topic`` branch checked out."""
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setenv("PUBCHECK_STATE_DIR", str(tmp_path / "state"))
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "keep.txt").write_text("old line\n")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "checkout", "-q", "-b", "topic")
    return root


def commit(root, files):
    for name, text in files.items():
        (root / name).write_text(text)
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "change")


class Fake:
    """A stand-in for ``check`` that flags a text containing ``BAD``."""

    def __init__(self):
        self.calls = []

    def __call__(self, text, **kw):
        self.calls.append((text, kw))
        bad = "BAD" in text
        return type(
            "V",
            (),
            {
                "exit_code": 1 if bad else 0,
                "decision": "flag" if bad else "pass",
                "categories": ["credential"] if bad else [],
            },
        )()


def test_added_lines_takes_only_added_lines_by_file(repo):
    commit(repo, {"keep.txt": "old line\nnew line\n", "a.py": "x = 1\n+y\n"})
    assert df.added_lines("main", repo_dir=repo) == {
        "keep.txt": ["new line"],
        "a.py": ["x = 1", "+y"],
    }


def test_added_line_that_looks_like_a_header_is_still_content(repo):
    commit(repo, {"a.txt": "++ b/fake\n-- a/fake\n"})
    assert df.added_lines("main", repo_dir=repo) == {"a.txt": ["++ b/fake", "-- a/fake"]}


def test_binary_file_does_not_pass(repo):
    (repo / "b.bin").write_bytes(b"\x00\x01\x02")
    commit(repo, {})
    found = df.check_diff("main", repo_dir=repo, check=Fake())
    assert [(f.where, f.decision) for f in found] == [("b.bin", "unavailable")]
    assert df.exit_code(found) == 2


def test_check_diff_names_where_and_categories(repo):
    commit(repo, {"ok.txt": "fine\n", "bad.txt": "BAD\n"})
    body = repo.parent / "body.md"
    body.write_text("a body\nwith BAD in it\n")
    found = df.check_diff("main", repo_dir=repo, body=body, check=Fake())
    assert [df.format_finding(f) for f in found] == [
        "(PR body): flag credential",
        "bad.txt: flag credential",
    ]
    assert df.exit_code(found) == 1


def test_clean_change_has_no_findings(repo):
    commit(repo, {"ok.txt": "fine\n"})
    assert df.check_diff("main", repo_dir=repo, check=Fake()) == []


def test_text_is_chunked_and_each_chunk_checked(repo):
    commit(repo, {"big.txt": "\n".join(["line"] * 10) + "\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake, chunk_size=20)
    assert len(fake.calls) > 1
    assert all(len(text) <= 20 for text, _ in fake.calls)


def test_python_decorator_lines_are_not_mentions(repo):
    commit(repo, {"m.py": "@property\ndef f(): ...\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    assert "@property" not in fake.calls[0][0]


def test_attended_flag_reaches_check(repo):
    commit(repo, {"ok.txt": "fine\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    df.check_diff("main", repo_dir=repo, check=fake, attended=True)
    assert [kw["unattended"] for _, kw in fake.calls] == [True, False]


def test_cli_reports_a_real_finding_and_never_the_text(repo, capsys):
    commit(repo, {"cfg.txt": f"token = {TOKEN}\n"})
    code = main(["diff", "main", "--repo-dir", str(repo), "--attended"])
    out = capsys.readouterr()
    assert code == 1
    assert out.out.strip() == "cfg.txt: flag credential"
    assert TOKEN not in out.out + out.err


def test_cli_passes_a_clean_change(repo, capsys):
    commit(repo, {"ok.txt": "Fixed the parser.\n"})
    assert main(["diff", "main", "--repo-dir", str(repo), "--attended"]) == 0
    assert capsys.readouterr().out == ""


def test_cli_unreadable_diff_is_unavailable(repo, capsys):
    assert main(["diff", "no-such-ref", "--repo-dir", str(repo)]) == 2
    assert "unavailable" in capsys.readouterr().out
