"""Tests for ``pubcheck.history``: made-up repositories on disk, no network."""

import io
import json
import stat
import subprocess
import tarfile
import zipfile
from functools import partial
from urllib.error import HTTPError

import pytest
from test_diff import TOKEN, _git, commit, repo  # noqa: F401  (a fixture)
from test_push import PROFILE

from pubcheck import history, sdist
from pubcheck.__main__ import main

SENTENCES = PROFILE.replace(". ", ".|").split("|")
HOLD_A_NAME = [
    "zed_quux.txt", "ZedQuux.md", "zedquux.txt", "ZEDQUUX.md", "Zed%20Quux.txt",
    "zed2quux.txt", "quux-zed.txt", f"{TOKEN}.txt",
]  # fmt: skip
ADA = [{"term": "Zed Quux", "entity": "person:zed-quux"}]


@pytest.fixture(autouse=True)
def _alone(monkeypatch, tmp_path):
    """No registry, no GitHub, no settings of the machine that runs the tests."""
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setenv("PUBLIC_TEXT_GUARD_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PRIV_VISIBILITY_CACHE_DIR", str(tmp_path / "visibility"))
    monkeypatch.setattr(history, "vocabulary", lambda **k: ([], True))
    monkeypatch.setattr(history, "lookup_visibility", lambda *a, **k: False)


@pytest.fixture
def github(tmp_path):
    """``github(repo)`` makes a repository "on GitHub" and gives a checkout of it."""

    def make(repo="octo/app"):
        bare, work = tmp_path / "hub" / repo, tmp_path / "work" / repo
        work.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", bare], check=True)
        _git(work, "init", "-q", "-b", "main")
        _git(work, "remote", "add", "origin", str(bare))
        commit(work, {"keep.txt": "ordinary\n"})
        push(work)
        return work

    make.url_of = lambda repo: str(tmp_path / "hub" / repo)
    return make


def entries(line, category="credential"):
    """``{path: {what: entry}}`` of one category."""
    return line["found"].get(category, {})


def push(work, *refs):
    _git(work, "push", "-q", "-f", "origin", *(refs or ["--all"]))


def sha(work, ref="HEAD"):
    asked = ["git", "rev-parse", "--short=8", ref]
    done = subprocess.run(asked, cwd=work, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture
def sweep(github, tmp_path):
    """``sweep(repo...)`` gives the lines, and keeps them in one file."""

    def run(*repos, **options):
        options = {"url_of": github.url_of, "out": tmp_path / "out.jsonl", **options}
        return list(history.sweep_history(repos or ["octo/app"], **options))

    return run


def test_where_since_when_and_whether_it_is_still_there(github, sweep):
    work = github()
    commit(work, {"gone.txt": TOKEN + "\n", "here.txt": TOKEN + "\n"})
    first = sha(work)
    commit(work, {"gone.txt": "clean\n", "here.txt": f"{TOKEN}\n{TOKEN}2\n"})
    push(work)
    [line] = sweep()
    assert line["status"] == "whole" and line["unread"] == []
    assert entries(line) == {
        "gone.txt": {"github_token": {"commits": 1, "first": first, "current": False}},
        "here.txt": {"github_token": {"commits": 2, "first": first, "current": True}},
    }
    assert line["counts"] == {"credential": 2}


def test_the_report_never_holds_the_text(github, sweep, tmp_path, monkeypatch):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, True))
    work = github()
    said = f"see /home/anyone/x, my clients, thanks to Zed Quux {TOKEN}\n"
    commit(work, {name: said + PROFILE for name in [*HOLD_A_NAME, "fine.txt"]})
    push(work)
    [line] = sweep()
    assert set(line["counts"]) >= {
        "registry", "credential", "person-profile", "owner-relation", "abs-path",
    }  # fmt: skip
    paths = set(entries(line, "registry"))
    assert "fine.txt" in paths and len(paths) == len(HOLD_A_NAME) + 1
    assert all(p.startswith("(name withheld, ") for p in paths - {"fine.txt"})
    [who] = entries(line, "registry")["fine.txt"]
    assert who.startswith("person:")
    for told in (json.dumps(line), (tmp_path / "out.jsonl").read_text()):
        for secret in (TOKEN, "quux", "ada", "ulm", "anyone", "clients"):
            assert secret.lower() not in told.lower()
    assert sweep(fresh_seconds=0)[0]["found"] == line["found"]  # the ids stay


@pytest.mark.parametrize(
    "name, path",
    [
        ("Zed Quux", "zed_quux.md"),
        ("Zed Quux", "zed-quux-cv.txt"),
        ("Zed Quux", "ZedQuux/x.txt"),
        ("Zed Quux", "ZEDQuux.txt"),
        ("Zed Quux", "Zed%20Quux.txt"),
        ("Zed-Lee Quux", "zed_lee_quux.txt"),
        ("Zed O'Quux", "zed_oquux.txt"),
        ("Ren\u00e9 Quux", "Ren\u00e9Quux.txt"),
        ("Paolo Esposito", "paoloesposito.txt"),
        ("Jo\u00ebl B\u00e4r", "joel_baer.txt"),
        ("Jo\u00ebl B\u00f6hm", "joelboehm.txt"),
        ("Jan L\u00fcer", "jan_lueer.txt"),
        ("\u0141ukasz Kowal", "lukasz_kowal.txt"),
    ],
)
def test_a_name_that_only_a_path_holds_is_found(github, sweep, monkeypatch, name, path):
    rows = [{"term": name, "entity": "person:z"}]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    work = github()
    (work / path).parent.mkdir(exist_ok=True)
    commit(work, {path: "clean\n"})
    push(work)
    [line] = sweep()
    assert line["counts"] == {"registry": 1} and "uux" not in json.dumps(line)


@pytest.mark.parametrize(
    "name, path",
    [
        ("Zed Quux", "cv-quux-2020.txt"),
        ("Zed K. Quux", "zed-quux.txt"),
        ("Zo\u00eb M\u00fcller", "zoe-muller.txt"),
        ("Zo\u00eb M\u00fcller", "zoe-mueller.txt"),
        ("Zo\u00eb M\u00fcller", "mu\u0308ller.txt"),
        ("Quux Bar Ltd", "quuxbar.txt"),
        ("Ada Evans", "adaevans.txt"),
        ("Joe Quux", "joe.txt"),
        ("Sue Quux", "sue-notes.txt"),
        ("Lea Erdm\u00fcller", "leaerdmueller.txt"),
        ("Bo L\u00fcer", "bo_lueer.txt"),
        ("S\u00f8ren B\u00f8gh", "soren-bogh.txt"),
        ("\u0141ukasz Wa\u0142\u0119sa", "lukasz_walesa.txt"),
    ],
)
def test_a_path_with_a_part_of_a_name_found_in_it(github, sweep, monkeypatch, name, path):
    rows = [{"term": name, "entity": "person:z"}]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    commit(work := github(), {path: f"by {name}\n", "fine.txt": f"by {name}\n"})
    push(work)
    paths = set(entries(sweep()[0], "registry"))
    assert len(paths) == 2 and "fine.txt" in paths and path not in paths


def test_a_path_that_names_a_private_repository(github, sweep, monkeypatch):
    monkeypatch.setattr(history, "cached_visibility", lambda: {"clientco/merger": True})
    said = "see clientco/merger\n"
    commit(work := github(), {"clientco_merger.md": said, "fine.txt": said})
    push(work)
    paths = set(entries(sweep()[0], "private-ref"))
    assert len(paths) == 2 and "fine.txt" in paths and "clientco_merger.md" not in paths


def test_a_secret_that_an_underscore_touches_in_a_path(github, sweep):
    names = [f"{TOKEN}_old.txt", f"backup_{TOKEN}.txt", f"a_{TOKEN}_b_c.txt"]
    commit(work := github(), {name: TOKEN + "\n" for name in names})
    push(work, "main", f"HEAD:refs/heads/fix_{TOKEN}")
    [line] = sweep()
    assert TOKEN not in json.dumps(line) and history.REF_NAME in entries(line)


def test_a_long_run_of_letters_and_digits_in_a_path_is_not_shown(github, sweep):
    value, web = "Zq7" * 6, "eyJ" + "hbGciOiJI" * 2 + "." + "eyJ" + "zdWIi" * 4 + ".A1b2c3d4e5f6"
    paths = {f"old-{value}.txt": f"api_key={value}\n", f"run-{web}.txt": web + "\n"}
    commit(work := github(), {**paths, "2026-12-26-a_long-file-name.txt": TOKEN + "\n"})
    push(work, "main", f"HEAD:refs/heads/fix-{web}")
    [line] = sweep()
    said = json.dumps(line)
    assert value not in said and web not in said and "a_long-file-name" in said
    assert history.REF_NAME in entries(line)


def test_the_label_of_a_message_is_no_path(github, sweep, monkeypatch):
    rows = [{"term": "Zed Sage", "entity": "person:z"}]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    _git(work := github(), "commit", "-q", "--allow-empty", "-m", "by Zed Sage")
    push(work)
    assert set(entries(sweep()[0], "registry")) == {"(commit message)"}


def test_a_branch_name_with_an_odd_line_end(github, sweep):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work, "main", "HEAD:refs/heads/one\u2028two\u0085three")
    [line] = sweep()
    assert line["status"] == "whole" and "a.txt" in entries(line)


def test_a_path_is_judged_once_however_much_its_file_holds(
    github, sweep, monkeypatch
):
    rows = [{"term": f"Zed Quux{chr(97 + n)}", "entity": f"person:{n}"} for n in range(9)]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    commit(work := github(), {"a.txt": "\n".join(r["term"] for r in rows)})
    push(work)
    judged, real = [], history._Finder.shown
    monkeypatch.setattr(
        history._Finder, "shown", lambda self, p, n=(): judged.append(p) or real(self, p, n)
    )
    assert sweep()[0]["counts"] == {"registry": 9} and judged == ["a.txt"]


def test_harmless_paths_are_shown(github, sweep, monkeypatch):
    """Parts of words, digits, phrases, and the owner's own name hold nobody's."""
    terms = ["Project 42", "Li Na", "Base 10", "Tee Vee", "Max Power"]
    rows = [{"term": t, "entity": f"person:{n}"} for n, t in enumerate(terms)]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    monkeypatch.setattr(history, "own_names", lambda *a, **k: frozenset(["tee vee"]))
    names = ["pyproject.txt", "linalg.py", "database.py", "teevee.txt", "my_client.py"]
    commit(work := github(), {name: TOKEN + "\n" for name in names})
    named(work, "teevee-tools")
    [line] = sweep(package=True, fetch=pypi(b""))
    assert set(entries(line)) == set(names) and line["counts"] == {"credential": 5}
    assert line["package"]["name"] == "teevee-tools" and line["status"] == "whole"


def test_the_names_of_branches_and_tags(github, sweep, monkeypatch):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, True))
    work = github()
    push(work, f"HEAD:refs/heads/{TOKEN}", "HEAD:refs/tags/by/Zed_Quux")
    [line] = sweep()
    assert line["counts"] == {"credential": 1, "registry": 1}
    [entry] = entries(line)[history.REF_NAME].values()
    assert entry["current"] is True and entry["commits"] == 1
    assert TOKEN not in json.dumps(line) and "uux" not in json.dumps(line)


@pytest.mark.parametrize("replaced", ["HEAD", "HEAD:a.txt"])
def test_no_object_stands_in_for_another(github, sweep, replaced):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    other = {"HEAD": "HEAD~1", "HEAD:a.txt": "HEAD:keep.txt"}[replaced]
    push(work)
    _git(work, "replace", replaced, other)
    push(work, "refs/replace/*:refs/replace/*")
    entry = entries(sweep()[0])["a.txt"]["github_token"]
    assert entry["current"] is True and entry["commits"] == 1


def test_the_ids_are_made_with_this_machines_key(github, sweep, tmp_path):
    commit(work := github(), {"a.txt": "see /home/anyone/x\n"})
    push(work)
    ids = lambda: list(entries(sweep(fresh_seconds=0)[0], "abs-path")["a.txt"])
    first = ids()
    key = tmp_path / "state" / history.KEY_FILE
    assert ids() == first and stat.S_IMODE(key.stat().st_mode) == 0o600
    key.unlink()
    assert ids() != first
    key.write_text("")
    with pytest.raises(RuntimeError):
        ids()


def test_a_record_with_no_kind_is_not_named(github, sweep, monkeypatch):
    rows = [{"term": "Zed Quux", "entity": "zed-quux"}]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    commit(work := github(), {"a.txt": "by Zed Quux\n"})
    push(work)
    [line] = sweep()
    assert line["counts"] == {"registry": 1} and "quux" not in json.dumps(line)


def test_each_thing_found_in_a_file_has_its_own_entry(github, sweep):
    work = github()
    commit(work, {"a.txt": TOKEN + "\n"})
    commit(work, {"a.txt": "AKIA" + "B" * 16 + "\n"})
    push(work)
    found = entries(sweep()[0])["a.txt"]
    assert {what: e["current"] for what, e in found.items()} == {
        "github_token": False, "aws_access_key_id": True,
    }  # fmt: skip


def test_every_public_ref_is_read(github, sweep):
    work = github()
    for ref in ("refs/heads/side", "refs/pull/7/head", "refs/pull/8/merge"):
        _git(work, "checkout", "-q", "--detach", "main")
        commit(work, {ref.split("/")[2] + ".txt": TOKEN + "\n"})
        push(work, f"HEAD:{ref}")
    _git(work, "tag", "-a", "v1", "-m", TOKEN, "main")
    push(work, "v1")
    _git(work, "checkout", "-q", "main")
    (work / "x").write_text("x")
    _git(work, "add", ".")
    _git(work, "commit", "-q", "-m", f"say {TOKEN}")
    push(work, "HEAD:refs/heads/other")
    [line] = sweep()
    assert set(entries(line)) == {
        "side.txt", "7.txt", "(tag message)", "(commit message)",
    }  # fmt: skip
    assert entries(line)["(tag message)"]["github_token"]["current"] is None


def test_notes_and_tags_on_what_is_not_a_commit(github, sweep):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    _git(work, "tag", "tree", "HEAD^{tree}")
    _git(work, "tag", "file", "HEAD:a.txt")
    _git(work, "tag", "-a", "inner", "-m", "x", "main~1")
    _git(work, "tag", "-a", "outer", "-m", "y", "inner")
    _git(work, "notes", "add", "-m", TOKEN, "main~1")
    push(work, "refs/tags/*:refs/tags/*", "refs/notes/*:refs/notes/*")
    [line] = sweep()
    assert line["status"] == "whole" and len(entries(line)) == 3  # tree, file, note
    assert {"a.txt", "(tagged file)"} < set(entries(line))


def test_the_first_of_several_tags(github, sweep, monkeypatch):
    work = github()
    for year in ("2020", "2021", "2022"):
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"{year}-01-01T00:00:00Z")
        _git(work, "tag", "-a", f"v{year}", "-m", TOKEN)
    push(work, "refs/tags/*:refs/tags/*")
    entry = entries(sweep()[0])["(tag message)"]["github_token"]
    assert entry["commits"] == 3 and entry["first"] == sha(work, "v2020")


def test_a_file_that_moved_is_found_where_it_is_now(github, sweep):
    work = github()
    commit(work, {"old.txt": TOKEN + "\n"})
    _git(work, "mv", "old.txt", "new.txt")
    _git(work, "commit", "-q", "-m", "move")
    moved = sha(work)
    push(work)
    found = {path: e["github_token"] for path, e in entries(sweep()[0]).items()}
    assert found["old.txt"]["current"] is False
    assert found["new.txt"] == {"commits": 1, "first": moved, "current": True}


def test_what_only_the_whole_file_shows(github, sweep):
    work = github()
    for n in range(len(SENTENCES)):
        commit(work, {"about.txt": "\n".join(SENTENCES[: n + 1]) + "\n"})
    push(work)
    [found] = entries(sweep()[0], "person-profile")["about.txt"].values()
    assert found == {"commits": 0, "first": None, "current": True}


@pytest.mark.parametrize(
    "rows, whole, said",
    [(ADA, True, "checked"), (ADA, False, "partly"), ([], False, "not checked")],
)
def test_whether_names_were_looked_for_is_said(
    github, sweep, monkeypatch, rows, whole, said
):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, whole))
    work = github()
    commit(work, {"a.txt": "thanks to Zed Quux\n"})
    push(work)
    [line] = sweep()
    assert line["names"] == said and ("registry" in line["counts"]) == bool(rows)


def test_the_owner_of_the_repository_is_no_finding(github, sweep, monkeypatch):
    rows = [{"term": "Octo", "entity": "person:octo"}, *ADA]
    monkeypatch.setattr(history, "vocabulary", lambda **k: (rows, True))
    commit(work := github(), {"a.txt": "by Octo\n"})
    push(work)
    assert sweep()[0]["counts"] == {}


def test_out_of_time_says_so_and_does_not_claim_what_it_did_not_see(github, sweep):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    [line] = sweep(seconds=0)
    assert line["status"] == "failed" and "0 seconds" in line["unread"][0]

    def slow(text, ctx):  # time runs out in the first question
        if TOKEN not in text:
            return []
        history.time.sleep(1.5)
        return [("credential", "slow")]

    [line] = sweep(seconds=1.4, detectors=(slow,))
    assert line["status"] == "partial" and "not enough" in line["unread"][0]
    [entry] = [e["slow"] for e in entries(line).values()]
    assert entry["current"] is None and entry["first"] is None


def test_an_error_is_told_by_its_type_and_the_next_repository_is_read(github, sweep):
    commit(work := github(), {"a.txt": "BOOM\n"})
    push(work)
    github("octo/other")

    def broken(text, ctx):
        if "BOOM" in text:
            raise ValueError(PROFILE)
        return []

    lines = sweep("octo/app", "octo/none", "octo/other", detectors=(broken,))
    assert [line["status"] for line in lines] == ["partial", "failed", "whole"]
    assert "ValueError" in lines[0]["unread"][0] and "Ada" not in json.dumps(lines)


def test_a_scanner_that_did_not_run_is_said(github, sweep, tmp_path, monkeypatch):
    (tmp_path / "with.toml").write_text('credential_scanner = "no-such-scanner"\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "with.toml"))
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    [line] = sweep()
    assert line["status"] == "partial" and "scanner" in line["unread"][0]
    assert "a.txt" in entries(line)


def test_the_scanner_is_not_started_for_every_text(github, sweep, tmp_path, monkeypatch):
    (tmp_path / "with.toml").write_text('credential_scanner = "fake"\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "with.toml"))
    runs = []

    def scan(scanner, conf, text, ctx):
        runs.append(text)
        return [{"RuleID": "odd"}] * text.count("ODDKEY")

    monkeypatch.setattr("pubcheck.detectors._run_scanner", scan)
    files = {f"{n}.txt": f"plain {n}\n" for n in range(64)}
    commit(work := github(), {**files, "40.txt": "ODDKEY\n"})
    push(work)
    [line] = sweep()
    assert entries(line)["40.txt"]["fake:odd"]["current"] is True
    assert set(entries(line)) == {"40.txt"} and len(runs) < 40


def test_the_scanner_reads_each_text_on_lines_of_its_own(
    github, sweep, tmp_path, monkeypatch
):
    (tmp_path / "with.toml").write_text('credential_scanner = "fake"\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "with.toml"))

    def scan(scanner, conf, text, ctx):  # as scanners do: a comment excuses its line
        lines = [x for x in text.split("\n") if "scanner:allow" not in x]
        return [{"RuleID": "odd"}] * "\n".join(lines).count("ODDKEY")

    monkeypatch.setattr("pubcheck.detectors._run_scanner", scan)
    commit(work := github(), {"a.txt": "ODDKEY\n", "b.txt": "# scanner:allow\n"})
    push(work)
    assert set(entries(sweep()[0])) == {"a.txt"}


@pytest.mark.parametrize("fails", ["at first", "at the end"])
def test_a_scanner_that_stops_for_a_while(github, sweep, tmp_path, monkeypatch, fails):
    (tmp_path / "with.toml").write_text('credential_scanner = "fake"\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "with.toml"))
    reported, runs = [], []
    report = history._Reading.report
    monkeypatch.setattr(
        history._Reading, "report", lambda *a: reported.append(1) or report(*a)
    )

    def scan(scanner, conf, text, ctx):
        runs.append(text)
        paths_only = "ODDKEY-7.txt" in text and "\n" not in text and " x" not in text
        if (fails == "at the end" and paths_only) or (
            fails == "at first" and "keep.txt" in text and not runs[:-1].count(text)
            and sum("keep.txt" in t for t in runs) == 1
        ):
            raise history.ScannerUnavailable("no")
        return [{"RuleID": "odd"}] * text.count("ODDKEY")

    monkeypatch.setattr("pubcheck.detectors._run_scanner", scan)
    commit(work := github(), {"a.txt": "ODDKEY x\n", "ODDKEY-7.txt": "ODDKEY x\n"})
    push(work)
    [line] = sweep()
    assert line["status"] == "partial" and "ODDKEY" not in json.dumps(line)
    if fails == "at first":  # found in the history, and not said to be gone
        assert entries(line)["a.txt"]["fake:odd"]["current"] is None


def test_what_was_read_before_an_error_is_judged(github, sweep, monkeypatch):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    real = history.published_texts

    def breaks(*args, **kwargs):
        yield from real(*args, **kwargs)
        raise RuntimeError

    monkeypatch.setattr(history, "published_texts", breaks)
    [line] = sweep()
    assert line["status"] == "partial" and "RuntimeError" in line["unread"][0]
    assert entries(line)["a.txt"]["github_token"]["commits"] == 1


def test_a_default_branch_that_is_not_there(github, sweep, tmp_path):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    _git(tmp_path / "hub/octo/app", "symbolic-ref", "HEAD", "refs/heads/gone")
    [line] = sweep()
    assert line["status"] == "partial" and "could not be listed" in line["unread"][0]
    assert entries(line)["a.txt"]["github_token"]["current"] is None


def test_refs_that_cannot_be_fetched(github, sweep, monkeypatch):
    github()
    monkeypatch.setattr(history, "ALL_REFS", ("refs/no/such:refs/x",))
    assert sweep()[0]["status"] == "failed"


def test_a_sweep_gives_git_its_whole_time(github, sweep, monkeypatch):
    github()
    caps, real = [], history.Git

    def spy(*args, **kwargs):
        git = real(*args, **kwargs)
        caps.append(git.seconds)
        return git

    monkeypatch.setattr(history, "Git", spy)
    assert sweep(seconds=500)[0]["status"] == "whole" and set(caps) == {500}


def test_a_second_run_reads_only_what_it_has_to(github, sweep, monkeypatch, tmp_path):
    read = []

    def spy(text, ctx):
        read.append(ctx["repo"])
        return []

    def again(**options):
        read.clear()
        lines = sweep("octo/app", "octo/other", detectors=(spy,), **options)
        assert [line["repo"] for line in lines] == ["octo/app", "octo/other"]
        return set(read), lines

    work = github()
    github("octo/other")
    seen, before = again()
    assert seen == {"octo/app", "octo/other"}
    assert again() == (set(), before)
    push(work, "HEAD:refs/pull/1/merge")  # GitHub's own, made anew all the time
    assert again() == (set(), before)
    commit(work, {"b.txt": "b\n"})
    push(work)
    assert again()[0] == {"octo/app"}
    _git(work, "tag", "v1")
    push(work, "v1")
    assert again()[0] == {"octo/app"}
    assert again(fresh_seconds=0)[0] == {"octo/app", "octo/other"}
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, False))
    assert again()[0] == {"octo/app", "octo/other"}
    assert again(package=True)[0] == {"octo/app", "octo/other"}
    assert again(package=True)[0] == set()
    (tmp_path / "new.toml").write_text('private_patterns = ["ordinary"]\n')
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "new.toml"))
    assert again(package=True)[0] == {"octo/app", "octo/other"}


def test_a_kept_line_is_bound_to_the_version_and_the_detectors(monkeypatch):
    before = history._rules(history.HISTORY_DETECTORS)
    assert history._rules(history.HISTORY_DETECTORS[1:]) != before
    monkeypatch.setattr(history, "version", lambda name: "99")
    assert history._rules(history.HISTORY_DETECTORS) != before


def test_a_repository_not_read_whole_is_read_again(github, sweep):
    github()
    assert sweep(seconds=0)[0]["status"] == "failed"
    assert sweep()[0]["status"] == "whole"


def test_the_kept_file_is_the_owners_and_may_be_damaged(github, sweep, tmp_path):
    github()
    folder = tmp_path / "mine"
    folder.mkdir(mode=0o755)
    out = folder / "lines.jsonl"
    out.write_text('not json\n[]\n{"repo": 3}\n')
    out.chmod(0o644)
    assert sweep(out=out)[0]["status"] == "whole"
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755
    assert history.default_out() == tmp_path / "state" / "history.jsonl"


def test_private_repositories_and_an_owners_forks_are_left_out(
    github, sweep, monkeypatch
):
    for name in ("octo/app", "octo/fork", "octo/named-fork"):
        github(name)
    monkeypatch.setattr(
        history, "lookup_visibility", lambda repo, *a, **k: repo == "octo/secret"
    )
    rows = [("app", False), ("fork", True), ("named-fork", True), ("secret", False)]
    listed = [{"nameWithOwner": f"octo/{name}", "isFork": fork} for name, fork in rows]
    lines = sweep("Octo/named-fork", owners=["octo"], gh=lambda args: listed)
    assert {line["repo"]: line["status"] for line in lines} == {
        "Octo/named-fork": "failed",  # the disk minds the case, GitHub does not
        "octo/app": "whole", "octo/fork": "fork", "octo/secret": "private",
    }  # fmt: skip
    with pytest.raises(RuntimeError):
        sweep(owners=["octo"], gh=lambda args: None)
    monkeypatch.setattr(history, "OWNER_CAP", len(listed))
    with pytest.raises(RuntimeError):
        sweep(owners=["octo"], gh=lambda args: listed)


def test_a_repository_of_unknown_visibility_is_read(github, sweep, monkeypatch):
    github()
    monkeypatch.setattr(history, "lookup_visibility", lambda *a, **k: None)
    assert sweep()[0]["status"] == "whole"


def test_what_a_checkout_never_pushed_is_not_published(github, sweep, monkeypatch):
    commit(work := github(), {"pushed.txt": TOKEN + "\n"})
    push(work)
    commit(work, {"mine.txt": TOKEN + "\n"})
    (work / "untracked.txt").write_text(TOKEN)
    refs = partial(subprocess.run, ["git", "for-each-ref"], cwd=work, capture_output=True)
    before = refs().stdout
    monkeypatch.setattr(history, "origin", lambda folder, budget: ("octo/app", None))
    [line] = sweep(str(work))
    assert line["repo"] == "octo/app" and line["status"] == "whole"
    assert set(entries(line)) == {"pushed.txt"}
    assert refs().stdout == before
    for elsewhere in (work, github("octo/other")):  # as in a hook, or an alias of git's
        monkeypatch.setenv("GIT_DIR", str(elsewhere / ".git"))
        [line] = sweep(str(work), fresh_seconds=0)
        assert line["status"] == "whole" and set(entries(line)) == {"pushed.txt"}
        monkeypatch.delenv("GIT_DIR")
    assert refs().stdout == before


@pytest.mark.parametrize("lacking", ["a partial clone", "a lost file"])
def test_a_checkout_that_lacks_objects(github, sweep, tmp_path, monkeypatch, lacking):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    # not a plain path, which git copies whole whatever the checkout has
    url_of = lambda repo: f"file://{tmp_path}/hub/{repo}"
    checkout = work
    if lacking == "a partial clone":
        _git(tmp_path / "hub/octo/app", "config", "uploadpack.allowFilter", "true")
        checkout = tmp_path / "partial"
        options = ("--filter=blob:none", "--no-checkout")
        _git(tmp_path, "clone", "-q", *options, url_of("octo/app"), str(checkout))
    else:
        asked = ["git", "rev-parse", "HEAD:a.txt"]
        name = subprocess.run(asked, cwd=work, capture_output=True, text=True).stdout
        (work / ".git/objects" / name[:2] / name[2:].strip()).unlink()
    monkeypatch.setattr(history, "origin", lambda folder, budget: ("octo/app", None))
    [line] = sweep(str(checkout), url_of=url_of)
    assert line["status"] == "whole" and set(entries(line)) == {"a.txt"}


def test_a_linked_worktree_lends_its_objects(github, sweep, tmp_path, monkeypatch):
    commit(work := github(), {"a.txt": TOKEN + "\n"})
    push(work)
    _git(work, "worktree", "add", "-q", "--detach", str(tmp_path / "linked"))
    monkeypatch.setattr(history, "origin", lambda folder, budget: ("octo/app", None))
    lent, real = [], history.Git.objects

    def spy(git):
        lent.append((git.repo_dir / "objects/info/alternates").read_text())
        return real(git)

    monkeypatch.setattr(history.Git, "objects", spy)
    monkeypatch.setenv("GIT_DIR", str(github("octo/other") / ".git"))
    assert sweep(str(tmp_path / "linked"))[0]["status"] == "whole"
    assert str(work / ".git") in lent[0]


def test_a_file_git_does_not_have_is_said(repo):
    commit(repo, {"a.txt": TOKEN + "\n"})
    asked = ["git", "rev-parse", "HEAD:a.txt"]
    name = subprocess.run(asked, cwd=repo, capture_output=True, text=True).stdout
    (repo / ".git/objects" / name[:2] / name[2:].strip()).unlink()
    gaps = []
    git = history.Git(repo, history.time.monotonic() + 30)
    list(history.published_texts([sha(repo)], [], git=git, gap=gaps.append))
    with git.objects() as read:
        list(history.tree_texts("HEAD", "HEAD", git=git, read=read, gap=gaps.append))
    list(history.published_texts(["1" * 40], [], git=git, gap=gaps.append))
    assert len(gaps) == 3 and "were not read" in gaps[0]


def test_a_file_missing_from_the_history_is_no_whole_sweep(
    github, sweep, repo, monkeypatch
):
    github()
    commit(repo, {"a.txt": "lost\n"})
    asked = ["git", "rev-parse", "HEAD:a.txt"]
    name = subprocess.run(asked, cwd=repo, capture_output=True, text=True).stdout
    commit(repo, {"a.txt": "clean\n"})
    (repo / ".git/objects" / name[:2] / name[2:].strip()).unlink()
    damaged = lambda url, folder, *, git, reference: history.Git(repo, git.end)
    monkeypatch.setattr(history, "_clone", damaged)
    [line] = sweep()
    assert line["status"] == "partial" and "were not read" in line["unread"][0]


def test_an_empty_repository(github, sweep, tmp_path):
    (tmp_path / "hub").mkdir()
    subprocess.run(["git", "init", "-q", "--bare", tmp_path / "hub/octo/new"], check=True)
    [line] = sweep("octo/new")
    assert line["status"] == "whole" and line["counts"] == {}


# --- the source package ---


def _tar(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(f"octo_app-1.0/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return out.getvalue()


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, content in files.items():
            archive.writestr(f"octo_app-1.0/{name}", content)
    return out.getvalue()


def pypi(content, *, kind="sdist"):
    """A ``fetch`` that serves ``content`` as the package of ``octo-app``."""

    def fetch(url, *, end):
        if url == "https://files.example/p":
            return content
        if url != sdist.PYPI.format(name="octo-app"):
            raise HTTPError(url, 404, "no", None, None)
        urls = [{"packagetype": kind, "url": "https://files.example/p"}]
        return json.dumps({"info": {"version": "1.0"}, "urls": urls}).encode()

    return fetch


def named(work, name="octo-app"):
    commit(work, {"pyproject.toml": f'[project]\nname = "{name}"\n'})
    push(work)


@pytest.mark.parametrize("pack", [_tar, _zip])
def test_the_source_package_is_read(github, sweep, pack):
    named(github())
    content = pack({"notes/a.txt": TOKEN.encode(), "b.png": bytes(range(32)) * 50})
    [line] = sweep(package=True, fetch=pypi(content))
    assert line["status"] == "whole" and line["counts"] == {}
    assert line["package"] == {
        "name": "octo-app", "version": "1.0",
        "unread": ["binary files checked by name only"],
        "counts": {"credential": 1},
        "found": {"credential": {"notes/a.txt": ["github_token"]}},
    }  # fmt: skip
    assert history.exit_code([line]) == 1


def test_a_repository_with_no_source_package(github, sweep):
    work = github()
    ask = partial(sweep, package=True, fetch=pypi(b"", kind="bdist_wheel"))
    assert ask()[0]["package"]["unread"] == ["the repository names no package"]
    named(work)
    assert "no source package" in ask()[0]["package"]["unread"][0]
    named(work, "another")
    [line] = ask()
    assert line["package"]["unread"] == ["not on PyPI"] and line["status"] == "whole"


def test_a_package_that_cannot_be_read_is_said(github, sweep):
    named(github())
    [line] = sweep(package=True, fetch=pypi(b"not an archive"))
    assert line["status"] == "partial" and "ReadError" in line["package"]["unread"][0]


def test_what_a_package_held_before_an_error_is_kept(github, sweep, monkeypatch):
    named(github())
    monkeypatch.setattr("pubcheck.push.BATCH_CHARS", 1)

    def broken(text, ctx):
        if "BOOM" in text:
            raise ValueError
        return [("credential", "seen")] if TOKEN in text else []

    content = _tar({"a.txt": TOKEN.encode(), "b.txt": b"BOOM"})
    [line] = sweep(package=True, fetch=pypi(content), detectors=(broken,))
    assert line["status"] == "partial" and line["package"]["version"] == "1.0"
    assert "ValueError" in line["package"]["unread"][0]
    assert line["package"]["counts"] == {"credential": 1}


@pytest.mark.parametrize("name", [TOKEN, "zed-quux"])
def test_a_package_name_that_holds_a_finding_goes_nowhere(
    github, sweep, monkeypatch, name
):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, True))
    named(github(), name)
    asked = []
    [line] = sweep(package=True, fetch=lambda url, end: asked.append(url))
    assert not asked and line["package"]["name"].startswith("(name withheld")
    assert name not in json.dumps(line) and line["status"] == "partial"


def test_a_file_name_in_no_encoding(github, sweep, monkeypatch):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, True))
    named(github())
    content = _tar({"zed_quux\udcff.txt": TOKEN.encode()})
    [line] = sweep(package=True, fetch=pypi(content))
    assert line["status"] == "whole" and "uux" not in json.dumps(line)
    assert line["package"]["counts"] == {"credential": 1, "registry": 1}


def test_a_name_pypi_does_not_accept(github, sweep):
    named(github(), "octo app/../x")
    [line] = sweep(package=True, fetch=pypi(b""))
    assert "accepts" in line["package"]["unread"][0] and line["status"] == "whole"


def test_an_error_of_pypi_is_not_an_answer(github, sweep):
    named(github())

    def fetch(url, *, end):
        raise HTTPError(url, 503, "later", None, None)

    [line] = sweep(package=True, fetch=fetch)
    assert line["status"] == "partial" and "HTTPError" in line["package"]["unread"][0]


def test_what_is_too_large_is_not_taken_in(monkeypatch):
    monkeypatch.setattr(sdist, "MAX_BYTES", 10)
    monkeypatch.setattr(sdist, "urlopen", lambda url, timeout: io.BytesIO(b"x" * 11))
    with pytest.raises(ValueError):
        sdist.fetch("https://files.example/p", end=history.time.monotonic() + 9)
    for pack in (_tar, _zip):
        with pytest.raises(ValueError):
            list(sdist.packaged_files(pack({"a": b"x" * 11})))


# --- the command ---


@pytest.fixture
def command(github, monkeypatch, capsys):
    """``command(args...)`` gives the exit code, the lines printed, and what else is said."""
    monkeypatch.setitem(
        history.sweep_repository.__kwdefaults__, "url_of", github.url_of
    )

    def run(*args):
        code = main(["history", *args])
        out, err = capsys.readouterr()
        return code, [json.loads(line) for line in out.splitlines()], err

    return run


def test_the_command(github, command, monkeypatch):
    work = github()
    assert command("octo/app")[0] == 0
    commit(work, {"a.txt": TOKEN + "\n"})
    push(work)
    code, [line], err = command("octo/app")
    assert code == 1 and line["counts"] == {"credential": 1} and not err
    code, lines, _ = command("octo/app", "octo/none")
    assert code == 2 and [x["status"] for x in lines] == ["whole", "failed"]
    monkeypatch.setattr(history, "vocabulary", lambda **k: ([], False))
    assert "names were not all looked for" in command("octo/app")[2]


@pytest.mark.parametrize(
    "args",
    [(), ("octo",), ("/no/such/folder",), ("-x/y",), ("octo/app", "--seconds", "0")],
)
def test_the_command_asked_wrongly(command, args):
    try:
        code, lines, err = command(*args)
    except SystemExit as refused:  # argparse
        code, lines, err = refused.code, [], "usage"
    assert code == 2 and not lines and err
