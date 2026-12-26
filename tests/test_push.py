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
    monkeypatch.setattr("pubcheck.core.audience_vocabulary", lambda *a, **k: ([], True))


@pytest.fixture(autouse=True)
def target(repo, tmp_path):
    """The repository pushed to: a bare one on disk, which git finds at :data:`URL`."""
    bare = tmp_path / "target.git"
    _git(repo, "init", "-q", "--bare", str(bare))
    _git(repo, "config", f"url.{bare}.insteadOf", URL)
    _git(repo, "push", "-q", URL, "main")
    return bare


def merge(root, other, resolved):
    """Merge ``other`` and resolve it as ``resolved``, ``{file: text}``."""
    _git(root, "merge", "-q", "--no-commit", "--no-ff", "-s", "ours", other)
    commit(root, resolved)
    assert sha(root, "HEAD^2")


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
    assert code == push.FOUND and "notes.txt" in said and category in said
    assert text not in said and "Ada" not in said


def test_a_line_removed_by_a_later_commit_is_still_published(repo):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    commit(repo, {"notes.txt": "nothing\n"})
    assert pushing(repo)[0] == push.FOUND


def test_a_large_file_is_read_whole(repo):
    filler = "a line of ordinary text\n" * 20_000  # about 480,000 characters
    commit(repo, {"book.ipynb": filler + PROFILE + "\n" + filler})
    code, said = pushing(repo)
    assert code == push.FOUND and said.count("book.ipynb") == 1


def test_a_commit_message_is_read(repo):
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", PROFILE)
    code, said = pushing(repo)
    assert code == push.FOUND and push.MESSAGE in said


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
    assert code == push.FOUND and "registry" in said and "Quux" not in said


def test_a_merge_resolution_and_a_tag_message_are_read(repo):
    commit(repo, {"a.txt": "one\n"})
    _git(repo, "checkout", "-q", "-b", "other", "main")
    commit(repo, {"a.txt": "two\n"})
    merge(repo, "topic", {"a.txt": TOKEN + "\n"})
    code, said = pushing(repo)
    assert code == push.FOUND and "a.txt: credential" in said
    _git(repo, "checkout", "-q", "-B", "clean", "main")
    _git(repo, "tag", "-a", "v1", "-m", TOKEN)
    out = io.StringIO()
    refs = [f"refs/tags/v1 {sha(repo, 'v1')} refs/tags/v1 {ZERO}"]
    known = {"octo/app": False}
    code = push.main("origin", URL, refs=refs, out=out, repo_dir=repo, visibility=known)
    assert code == push.FOUND and "(tag message)" in out.getvalue()


@pytest.mark.parametrize(
    "content",
    [
        b"progress 1%\r" + TOKEN.encode() + b"\rdone\n",
        ("x\n" + TOKEN + "\n").encode("utf-16"),
        b"a\0b\n" + TOKEN.encode() + b"\n",
    ],
    ids=["a lone CR", "UTF-16", "a NUL"],
)
def test_text_that_git_reads_differently_is_read(repo, content):
    (repo / "log.txt").write_bytes(content)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "a log")
    assert pushing(repo)[0] == push.FOUND


def test_a_file_marked_as_binary_is_read(repo):
    commit(repo, {".gitattributes": "*.ipynb -diff\n", "n.ipynb": PROFILE + "\n"})
    code, said = pushing(repo)
    assert code == push.FOUND and "n.ipynb: person-profile" in said


def test_a_pure_rename_adds_nothing(repo):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    had = sha(repo)
    _git(repo, "mv", "notes.txt", "moved.txt")
    _git(repo, "commit", "-q", "-m", "move")
    assert pushing(repo, remote_sha=had) == (0, "")


def test_a_finding_made_before_an_error_still_stops_the_push(repo, monkeypatch):
    from pubcheck import check

    monkeypatch.setattr(push, "BATCH_CHARS", 1)
    commit(repo, {"a.txt": "a\n"})
    commit(repo, {"b.txt": TOKEN + "\n"})

    def fragile(text, **kwargs):  # the newest commit is read first
        if text.startswith("a.txt"):
            raise RuntimeError
        return check(text, **kwargs)

    code, said = pushing(repo, check=fragile)
    assert code == push.FOUND and "RuntimeError" in said


def test_an_unavailable_check_is_said(repo, monkeypatch):
    def broken(text, context):
        raise RuntimeError

    commit(repo, {"b.txt": "b\n"})
    code, said = pushing(repo, detectors=(broken,))
    assert code == 0 and "could not be checked" in said


def test_unknown_visibility_is_said_and_nothing_pushed_asks_nobody(repo, monkeypatch):
    asked = []
    monkeypatch.setattr(push, "lookup_visibility", lambda *a, **k: asked.append(a))
    gone = [f"(delete) {ZERO} refs/heads/x {sha(repo)}"]
    push.check_push(gone, remote="origin", url=URL, repo_dir=repo)
    assert not asked
    commit(repo, {"notes.txt": PROFILE + "\n"})
    code, said = pushing(repo, private=None)
    assert code == push.FOUND and "may be public" in said


def test_what_a_remote_name_had_before_is_not_what_the_target_has(repo):
    """``origin`` was a private repository, then its address was changed to this one."""
    commit(repo, {"notes.txt": PROFILE + "\n"})
    _git(repo, "update-ref", "refs/remotes/origin/topic", "HEAD")
    assert pushing(repo)[0] == push.FOUND
    _git(repo, "push", "-q", URL, "topic")  # now the target itself has it
    commit(repo, {"b.txt": "b\n"})
    assert pushing(repo) == (0, "")


def test_a_target_that_does_not_answer(repo, target):
    commit(repo, {"notes.txt": PROFILE + "\n"})
    _git(repo, "update-ref", "refs/remotes/origin/topic", "HEAD")
    target.rename(target.with_name("gone.git"))
    _git(repo, "remote", "add", "origin", "git@github.com:octo/_app.git")
    code, said = pushing(repo)
    assert code == push.FOUND and "not all known" in said
    _git(repo, "remote", "set-url", "origin", "git@github.com:Octo/app.git")
    assert pushing(repo)[0] == 0


def test_a_message_that_quotes_a_diff_is_read_whole(repo):
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", f"fix\n\ndiff --git a/x b/x\nsee {TOKEN}")
    code, said = pushing(repo)
    assert code == push.FOUND and push.MESSAGE in said


@pytest.mark.parametrize("name", ["cats and dogs.ipynb", 'a "b".cfg', "é.srt", ":x"])
def test_no_name_attribute_or_setting_hides_a_file(repo, name):
    _git(repo, "config", "diff.dstPrefix", "zz/")
    _git(repo, "config", "log.showRoot", "false")
    commit(repo, {".gitattributes": "* -diff\n", name: TOKEN + "\n"})
    assert pushing(repo)[0] == push.FOUND


def test_a_first_commit_a_long_file_and_a_binary(repo):
    _git(repo, "checkout", "-q", "--orphan", "new")
    (repo / "p.png").write_bytes(bytes(range(256)) * 50)
    commit(repo, {"long.txt": "ordinary text here\n" * 300_000 + TOKEN + "\n"})
    code, said = pushing(repo)
    assert code == push.FOUND and "long.txt" in said and "1 binary file" in said


def test_a_merge_of_published_text_adds_nothing(repo):
    commit(repo, {"a.txt": "mine\n"})
    _git(repo, "checkout", "-q", "main")
    commit(repo, {"a.txt": TOKEN + "\n"})
    _git(repo, "push", "-q", URL, "main")
    _git(repo, "checkout", "-q", "topic")
    merge(repo, "main", {"a.txt": f"mine\n{TOKEN}\n"})
    assert pushing(repo) == (0, "")


def test_a_tag_of_a_tag_and_a_tag_on_a_file(repo):
    _git(repo, "tag", "-a", "inner", "-m", TOKEN)
    _git(repo, "tag", "-a", "outer", "-m", "outer", "inner")
    (repo / "x.txt").write_text(TOKEN + "\n")
    blob = subprocess.run(
        ["git", "hash-object", "-w", "x.txt"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()
    known = {"octo/app": False}
    for tip in (sha(repo, "outer"), blob):
        refs = [f"refs/tags/t {tip} refs/tags/t {ZERO}"]
        report = push.check_push(
            refs, remote="origin", url=URL, repo_dir=repo, visibility=known
        )
        assert report.findings


def test_an_ssh_host_nothing_resolves_is_said():
    said = []
    assert (
        push.github_repo("work:octo/app", ssh_hostname=lambda h: None, note=said.append)
        is None
    )
    assert "could not be resolved" in said[0]


def test_the_target_moved_on_since_the_last_fetch(repo, tmp_path):
    """Text published long ago stops no new branch, though the target's tip is unknown here."""
    _git(repo, "checkout", "-q", "main")
    commit(repo, {"old.txt": PROFILE + "\n"})
    _git(repo, "push", "-q", URL, "main")
    other = tmp_path / "other"
    _git(repo, "clone", "-q", str(tmp_path / "target.git"), str(other), "-b", "main")
    commit(other, {"version.txt": "2\n"})
    _git(other, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "-b", "new")
    commit(repo, {"b.txt": "b\n"})
    refs = _git_refs(repo)
    assert pushing(repo) == (0, "")
    assert _git_refs(repo) == refs and not (repo / ".git" / "FETCH_HEAD").exists()
    commit(repo, {"c.txt": TOKEN + "\n"})
    assert pushing(repo)[0] == push.FOUND


def _git_refs(root):
    return subprocess.run(["git", "for-each-ref"], cwd=root, capture_output=True).stdout


def test_the_words_of_a_path_and_not_the_header_of_a_tag(repo, monkeypatch):
    terms = [{"term": "Zed Quux", "entity": "person:z"}]
    monkeypatch.setattr(
        "pubcheck.core.audience_vocabulary", lambda *a, **k: (terms, True)
    )
    who = ("-c", "user.name=Zed Quux", "-c", "user.email=z@example.org")
    subprocess.run(["git", *who, "tag", "-a", "v1", "-m", "one"], cwd=repo, check=True)
    refs = [f"refs/tags/v1 {sha(repo, 'v1')} refs/tags/v1 {ZERO}"]
    known = {"octo/app": False}
    report = push.check_push(
        refs, remote="origin", url=URL, repo_dir=repo, visibility=known
    )
    assert report.findings == []
    commit(repo, {"zed_quux.txt": "clean\n"})
    assert pushing(repo)[0] == push.FOUND
