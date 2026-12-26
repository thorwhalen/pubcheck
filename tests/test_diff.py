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


def test_python_decorator_names_are_not_mentions(repo):
    commit(repo, {"m.py": "@property\ndef f(): ...\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    assert fake.calls[0][0] == "\ndef f(): ..."


def test_a_check_of_the_callers_own_is_given_no_new_argument(repo, monkeypatch):
    commit(repo, {"ok.txt": "fine\n"})
    monkeypatch.setattr(df, "look_up_named", lambda *a, **kw: 1 / 0)
    fake = Fake()
    assert df.check_diff("main", repo_dir=repo, check=fake) == []
    assert all("named_private" not in kw for _, kw in fake.calls)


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


def test_decorator_line_is_checked_after_its_name_is_dropped(repo, capsys):
    commit(repo, {"m.py": f'@retry(token="{TOKEN}")\ndef f(): ...\n'})
    assert main(["diff", "main", "--repo-dir", str(repo), "--attended"]) == 1
    assert capsys.readouterr().out.strip() == "m.py: flag credential"


def test_file_name_is_a_literal_not_a_pattern(repo):
    commit(repo, {"a[1].txt": "one\n", "a1.txt": "two\n"})
    assert df.added_lines("main", repo_dir=repo) == {
        "a[1].txt": ["one"],
        "a1.txt": ["two"],
    }


def test_a_file_that_adds_no_lines_still_has_its_name_checked(repo):
    commit(repo, {"empty-name.md": ""})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    assert [kw["more"] for _, kw in fake.calls] == [["empty-name.md"]]


def test_categories_merge_across_chunks_into_one_line(repo):
    commit(repo, {"big.txt": "BAD\nfine\nBAD\n"})
    found = df.check_diff("main", repo_dir=repo, check=Fake(), chunk_size=4)
    assert len(found) == 1 and found[0].where == "big.txt"


def test_reserved_keywords_are_refused(repo):
    commit(repo, {"ok.txt": "fine\n"})
    with pytest.raises(TypeError):
        df.check_diff("main", repo_dir=repo, check=Fake(), public=True)


def test_target_is_resolved_once_for_all_chunks(repo, monkeypatch):
    """N chunks (and N files) make one visibility lookup and one origin read, not N."""
    _git(repo, "remote", "add", "origin", "https://github.com/o/r.git")
    lookups = []

    def fake_view(slug, *, budget):
        lookups.append(slug)
        return False

    monkeypatch.setattr(df, "gh_repo_view", fake_view)
    commit(repo, {"a.txt": "\n".join(["line"] * 10) + "\n", "b.txt": "x\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake, chunk_size=20)
    assert len(fake.calls) > 2
    assert lookups == ["o/r"]
    assert all(kw["repo"] == "o/r" and kw["public"] is True for _, kw in fake.calls)
    assert all(kw["repo_dir"] is None for _, kw in fake.calls)


def test_private_target_is_passed_as_not_public(repo, monkeypatch):
    _git(repo, "remote", "add", "origin", "https://github.com/o/r.git")
    monkeypatch.setattr(df, "gh_repo_view", lambda slug, *, budget: True)
    commit(repo, {"a.txt": "x\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    assert fake.calls[0][1]["public"] is False


def test_unknown_visibility_is_public(repo, monkeypatch):
    _git(repo, "remote", "add", "origin", "https://github.com/o/r.git")
    monkeypatch.setattr(df, "gh_repo_view", lambda slug, *, budget: None)
    commit(repo, {"a.txt": "x\n"})
    fake = Fake()
    df.check_diff("main", repo_dir=repo, check=fake)
    assert fake.calls[0][1]["public"] is True


@pytest.mark.parametrize(
    "between, lines",
    [
        ("\r", ["one", "BAD", "two"]),
        ("\r\n", ["one", "BAD", "two"]),
        *((c, [f"one{c}BAD{c}two"]) for c in "\v\f\x1c\x1d\x1e\x85\u2028\u2029"),
    ],
)
def test_all_of_an_added_line_is_read(repo, between, lines):
    text = between.join(["one", "BAD", "two"]) + "\n"
    (repo / "a.txt").write_bytes(text.encode())
    commit(repo, {})
    assert df.added_lines("main", repo_dir=repo) == {"a.txt": lines}
    [found] = df.check_diff("main", repo_dir=repo, check=Fake())
    assert df.format_finding(found) == "a.txt: flag credential"


@pytest.mark.parametrize("where", ["sub", "sub/deep", "."])
@pytest.mark.parametrize("relative", ["false", "true"])
def test_any_folder_of_the_checkout_will_do(repo, where, relative, monkeypatch):
    (repo / "sub/deep").mkdir(parents=True)
    commit(repo, {"top.txt": "BAD\n", "sub/a.txt": "BAD\n", "sub/deep/b.txt": "fine\n"})
    _git(repo, "config", "diff.relative", relative)
    every = {"top.txt": ["BAD"], "sub/a.txt": ["BAD"], "sub/deep/b.txt": ["fine"]}
    assert df.added_lines("main", repo_dir=repo / where) == every
    monkeypatch.chdir(repo / where)
    assert df.added_lines("main") == every
    found = df.check_diff("main", check=Fake())
    assert [f.where for f in found] == ["sub/a.txt", "top.txt"]


def test_a_repository_without_a_working_tree(repo, tmp_path):
    commit(repo, {"a.txt": "one\n"})
    _git(repo, "clone", "-q", "--bare", str(repo), str(tmp_path / "bare.git"))
    assert df.added_lines("main", repo_dir=tmp_path / "bare.git", head="topic") == {
        "a.txt": ["one"]
    }


def _commit_named(root, name: bytes, text: bytes):
    """Commit a file whose name the disk may not take."""
    run = dict(cwd=root, check=True, capture_output=True)
    made = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=text, **run)
    entry = b"100644," + made.stdout.strip() + b"," + name
    git = ["git", "-c", "core.precomposeunicode=false"]
    subprocess.run([*git, "update-index", "--add", "--cacheinfo", entry], **run)
    _git(root, "commit", "-q", "-m", "change")


def test_a_file_name_in_another_encoding(repo):
    _commit_named(repo, b"caf\xe9.txt", b"BAD\n")
    assert df.added_lines("main", repo_dir=repo) == {"caf\\xe9.txt": ["BAD"]}
    [found] = df.check_diff("main", repo_dir=repo, check=Fake())
    df.format_finding(found).encode("utf-8")  # it can be printed


def test_lines_that_git_counts_and_does_not_show(repo, monkeypatch, capsys):
    commit(repo, {"a.txt": "fine\n"})
    real = df._git
    monkeypatch.setattr(df, "_git", lambda *a: b"" if "--unified=0" in a else real(*a))
    with pytest.raises(RuntimeError):
        df.added_lines("main", repo_dir=repo)
    assert main(["diff", "main", "--repo-dir", str(repo), "--attended"]) == 2
    assert "unavailable" in capsys.readouterr().out


def test_a_submodule_and_a_link_that_replaces_a_file(repo):
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},module")
    _git(repo, "config", "diff.submodule", "log")
    _git(repo, "config", "diff.ignoreSubmodules", "all")
    (repo / "keep.txt").unlink()
    (repo / "keep.txt").symlink_to("elsewhere")
    _git(repo, "add", "keep.txt")
    _git(repo, "commit", "-q", "-m", "change")
    assert df.added_lines("main", repo_dir=repo) == {
        "module": [f"Subproject commit {sha}"],
        "keep.txt": ["elsewhere"],
    }


@pytest.mark.parametrize("how", ["mode only", "empty"])
def test_a_binary_file_that_adds_nothing(repo, how):
    (repo / ".gitattributes").write_text("*.bin binary\n")
    if how == "mode only":
        (repo / "x.bin").write_bytes(b"\0\1")
        commit(repo, {})
        _git(repo, "branch", "-f", "main", "HEAD")
        _git(repo, "update-index", "--chmod=+x", "x.bin")
        _git(repo, "commit", "-q", "-m", "change")
    else:
        commit(repo, {"x.bin": ""})
    assert df.added_lines("main", repo_dir=repo)["x.bin"] == []


def test_an_accent_written_as_two_characters(repo):
    _git(repo, "config", "core.precomposeunicode", "true")
    name = "cafe\u0301.txt"
    _commit_named(repo, name.encode(), b"BAD\n")
    assert df.added_lines("main", repo_dir=repo) == {name: ["BAD"]}
