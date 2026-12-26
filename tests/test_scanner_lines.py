"""What an external scanner is given of a text, whatever the command."""

import io
import json
import shutil
import time

import pytest
from test_diff import _git, commit, repo  # noqa: F401  (a fixture)
from test_history import _alone, github, push, sweep  # noqa: F401  (fixtures)
from test_push import URL, pushing

from pubcheck import detectors as d
from pubcheck.__main__ import main

KEY = "ODDKEY"  # only the scanner knows it
ALLOW = "# gitleaks:allow"
APART = f"first {KEY}\nan ordinary line\nlast {ALLOW}\n"
TOGETHER = f"first {KEY} {ALLOW}\nan ordinary line\n"
#: a text, and whether the scanner finds something there
CASES = [(APART, True), (TOGETHER, False)]


@pytest.fixture(autouse=True)
def scanner(tmp_path, monkeypatch, _alone):
    """A scanner that passes over a line with an allow comment, as gitleaks does."""
    (tmp_path / "with.toml").write_text('credential_scanner = "fake"\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "with.toml"))
    monkeypatch.setattr("pubcheck.core.audience_vocabulary", lambda *a, **k: ([], True))
    monkeypatch.setattr("pubcheck.diff.gh_repo_view", lambda *a, **k: False)
    monkeypatch.setattr("pubcheck.core.gh_repo_view", lambda *a, **k: False)
    monkeypatch.setattr("pubcheck.core.lookup_visibility", lambda *a, **k: False)

    def scan(scanner, conf, text, ctx):
        lines = [x for x in text.split("\n") if KEY in x and ALLOW not in x]
        return [{"RuleID": "odd"} for _ in lines]

    monkeypatch.setattr("pubcheck.detectors._run_scanner", scan)


@pytest.mark.parametrize("text, found", CASES)
def test_check(text, found, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    assert main(["check", "--repo", "octo/app"]) == int(found)
    said = capsys.readouterr()
    assert ("credential" in said.out + said.err) is found


@pytest.mark.parametrize("text, found", CASES)
def test_diff(repo, text, found, monkeypatch, capsys):
    monkeypatch.setenv("PUBCHECK_CONFIG", str(repo.parent / "with.toml"))
    commit(repo, {"a.txt": text})
    monkeypatch.chdir(repo)
    assert main(["diff", "main", "--repo", "octo/app", "--attended"]) == int(found)
    said = capsys.readouterr()
    assert ("a.txt: flag credential" in said.out + said.err) is found


@pytest.mark.parametrize("text, found", CASES)
def test_pre_push_when_it_is_given_the_scanner(repo, text, found, monkeypatch, tmp_path):
    monkeypatch.setenv("PUBCHECK_CONFIG", str(repo.parent / "with.toml"))
    _git(repo, "init", "-q", "--bare", str(tmp_path / "target.git"))
    _git(repo, "config", f"url.{tmp_path / 'target.git'}.insteadOf", URL)
    _git(repo, "push", "-q", URL, "main")
    commit(repo, {"a.txt": text})
    code, said = pushing(repo, detectors=(d.scanner_credential,))
    assert bool(code) is found and ("credential" in said) is found


@pytest.mark.parametrize("text, found", CASES)
def test_history(github, sweep, text, found):
    commit(work := github(), {"a.txt": text})
    push(work)
    [line] = sweep()
    assert line["status"] == "whole"
    assert line["counts"] == ({"credential": 1} if found else {})


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_any_line_end_ends_a_line(end):
    ctx = {"settings": {"credential_scanner": "fake"}}
    assert d.findings([APART.replace("\n", end)], ctx) == [("credential", "fake:odd")]
    assert d.findings([TOGETHER.replace("\n", end)], ctx) == []


def test_the_other_detectors_still_read_across_lines():
    assert d.findings(["as the\n# owner asked"], {}) == [
        ("owner-relation", "the owner asked")
    ]


@pytest.mark.parametrize(
    "text, by_line, on_one_line",
    [
        ("key =\t   'v'\n", "key = 'v'\n", None),
        ("a\n\n  b", "a\n\n b", "a b"),
        ("# key =\n#    'v'", "# key =\n 'v'", "# key = 'v'"),
        ("a\nk # gitleaks:allow\nb", "a\nk # gitleaks:allow\nb", "a b"),
        ("a\nk # betterleaks:allowed\nb", "a\nk # betterleaks:allowed\nb", "a b"),
        ("a\nrole:allow\nb", "a\nrole:allow\nb", "a role:allow b"),
    ],
)
def test_by_line_and_on_one_line(text, by_line, on_one_line, monkeypatch):
    seen = []
    scan = lambda scanner, conf, text, ctx: seen.append(text) or []
    monkeypatch.setattr("pubcheck.detectors._run_scanner", scan)
    d.findings([text, "next"], {"settings": {"credential_scanner": "fake"}})
    [given] = seen
    first, _, second = given.partition("\n" * 20)
    assert first == by_line + "\nnext"
    assert second == (on_one_line + "\nnext" if on_one_line else "")


def test_a_long_line_takes_no_time():
    text = "first\n" + "ab:al" * 80_000 + "\nlast"
    began = time.process_time()
    d.findings([text], {}, detectors=[d.scanner_credential])
    assert time.process_time() - began < 2


@pytest.mark.skipif(not shutil.which("betterleaks"), reason="betterleaks is not installed")
def test_the_real_scanner_reads_lines_too(monkeypatch):
    monkeypatch.undo()
    ctx = {"settings": {"credential_scanner": "betterleaks"}, "unattended": True}
    key = "ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bD1fH3jK5"
    scan = [d.scanner_credential]
    apart = d.findings([f"a {key}\nplain\n# gitleaks:allow\n"], ctx, detectors=scan)
    assert apart == [("credential", "betterleaks:github-pat")]
    assert key not in json.dumps(apart)
    assert d.findings([f"a {key} # gitleaks:allow\n"], ctx, detectors=scan) == []
    value = '"' + "0f3a9c71" + "e5b2d846" * 3 + '"'
    for before in (
        "datadog =         ",
        "datadog =\n        ",
        "# datadog =\n#   ",
        "datadog =" + "\n" * 6,
        "# Datadog\nDD_X = ",
        "## Datadog\n\nstaging: ",
    ):
        assert d.findings([before + value], ctx, detectors=scan), before
        assert d.findings([f"{before}{value} # gitleaks:allow"], ctx, detectors=scan) == []
