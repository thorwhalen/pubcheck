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
from test_diff import TOKEN, _git, commit
from test_push import PROFILE

from pubcheck import history, sdist
from pubcheck.__main__ import main

SENTENCES = PROFILE.replace(". ", ".|").split("|")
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
    found = line["found"]["credential"]
    assert found["gone.txt"] == {
        "commits": 1, "first": first, "current": False, "what": ["github_token"],
    }  # fmt: skip
    assert found["here.txt"]["commits"] == 2 and found["here.txt"]["first"] == first
    assert found["here.txt"]["current"] is True
    assert line["counts"] == {"credential": 2}


def test_the_report_never_holds_the_text(github, sweep, tmp_path, monkeypatch):
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, True))
    work = github()
    said = f"see /home/anyone/x, my clients, thanks to Zed Quux {TOKEN}\n"
    names = ["zed_quux.txt", "ZedQuux.md", f"{TOKEN}.txt", "fine.txt"]
    commit(work, {name: said + PROFILE for name in names})
    push(work)
    [line] = sweep()
    assert set(line["counts"]) >= {
        "registry", "credential", "person-profile", "owner-relation", "abs-path",
    }  # fmt: skip
    assert set(line["found"]["registry"]) == {
        "fine.txt", "(name withheld 1)", "(name withheld 2)", "(name withheld 3)",
    }  # fmt: skip
    [who] = line["found"]["registry"]["fine.txt"]["what"]
    assert who.startswith("person:")
    for told in (json.dumps(line), (tmp_path / "out.jsonl").read_text()):
        for secret in (TOKEN, "quux", "ada", "ulm", "anyone", "clients"):
            assert secret.lower() not in told.lower()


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
    assert set(line["found"]["credential"]) == {
        "side.txt", "7.txt", "(tag message)", "(commit message)",
    }  # fmt: skip


def test_a_file_that_moved_is_found_where_it_is_now(github, sweep):
    work = github()
    commit(work, {"old.txt": TOKEN + "\n"})
    _git(work, "mv", "old.txt", "new.txt")
    _git(work, "commit", "-q", "-m", "move")
    moved = sha(work)
    push(work)
    found = sweep()[0]["found"]["credential"]
    assert found["old.txt"]["current"] is False
    assert found["new.txt"]["current"] is True and found["new.txt"]["first"] == moved


def test_what_only_the_whole_file_shows(github, sweep):
    work = github()
    for n in range(len(SENTENCES)):
        commit(work, {"about.txt": "\n".join(SENTENCES[: n + 1]) + "\n"})
    push(work)
    found = sweep()[0]["found"]["person-profile"]["about.txt"]
    assert found == {"commits": 0, "first": None, "current": True, "what": []}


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
        history.time.sleep(1.5)
        return [("credential", "slow")]

    [line] = sweep(seconds=1.4, detectors=(slow,))
    assert line["status"] == "partial" and "not enough" in line["unread"][0]
    [entry] = line["found"]["credential"].values()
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
    assert "a.txt" in line["found"]["credential"]


def test_a_second_run_reads_only_what_it_has_to(github, sweep, monkeypatch):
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
    commit(work, {"b.txt": "b\n"})
    push(work)
    assert again()[0] == {"octo/app"}
    assert again(fresh_seconds=0)[0] == {"octo/app", "octo/other"}
    monkeypatch.setattr(history, "vocabulary", lambda **k: (ADA, False))
    assert again()[0] == {"octo/app", "octo/other"}
    assert again(package=True)[0] == {"octo/app", "octo/other"}
    assert again(package=True)[0] == set()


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
    assert set(line["found"]["credential"]) == {"pushed.txt"}
    assert refs().stdout == before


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
        "found": {"credential": {"notes/a.txt": {"what": ["github_token"]}}},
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


@pytest.mark.parametrize("args", [(), ("octo",), ("/no/such/folder",), ("-x/y",)])
def test_the_command_asked_wrongly(command, args):
    try:
        code, lines, err = command(*args)
    except SystemExit as refused:  # argparse
        code, lines, err = refused.code, [], "usage"
    assert code == 2 and not lines and err
