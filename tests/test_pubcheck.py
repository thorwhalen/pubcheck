"""Tests for pubcheck. No network: visibility from a temporary priv-format cache, the vocabulary from a file, no ``gh`` or ``acquaint`` on ``PATH`` (a fake ``gh`` where a test needs one)."""

import getpass
import json
import os
import random
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pubcheck import check, findings
from pubcheck import detectors as d
from pubcheck import sources as s
from pubcheck.base import CACHE_DIR_ENV, STATE_DIR_ENV, Budget, settings
from pubcheck.correspond import (
    before_send_no_desk,
    disclosure_audience,
    make_before_send,
)
from pubcheck.diff import check_texts
from pubcheck.hold import file_hold, hold_body
from pubcheck.named import named_slugs

VOCAB = [
    {"term": "Ada Quill", "entity": "person:ada-quill"},
    {"term": "adaq", "entity": "person:ada-quill"},
    {"term": "candidate", "entity": "person:ada-quill"},
    {"term": "AQ", "entity": "person:ada-quill"},
    {"term": "Heronworks", "entity": "org:heronworks"},
    {"term": "heronworks-org", "entity": "org:heronworks"},
    {"term": "miles", "entity": "person:bo-miles"},
    {"term": "octo", "entity": "person:me-twin"},
    {"term": "me.twin@example.org", "entity": "person:me-twin"},
]
PUBLIC, PRIVATE = "octo/app", "octo/secretproj"
CONFIG = """private_owner = "octo"
private_issues = "octo/_private-issues"
private_patterns = ['\\b_agent_work\\b', '\\bwork/proj\\b']
"""
TOKEN = "ghp_" + "A1" * 18


@pytest.fixture
def env(tmp_path, monkeypatch):
    vis, state = tmp_path / "vis", tmp_path / "state"
    vis.mkdir()
    (tmp_path / "vocab.json").write_text(json.dumps(VOCAB))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv(s.VISIBILITY_CACHE_ENV, str(vis))
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(tmp_path / "vocab.json"))
    monkeypatch.setenv(STATE_DIR_ENV, str(state))
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / "cache"))
    (tmp_path / "config.toml").write_text(CONFIG)
    monkeypatch.setenv("PUBCHECK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setenv("PUBCHECK_HOLD_UNDER_TEST", "1")  # these file through a fake gh
    monkeypatch.setattr(
        s, "ACQUAINT_CANDIDATES", ()
    )  # no acquaint: the vocabulary is the file's
    # the same small word list everywhere (a CI runner has none; unattended checks need one)
    (tmp_path / "words").write_text("candidate\nmiles\nword\n")
    monkeypatch.setenv(d.DICTIONARY_ENV, str(tmp_path / "words"))
    d.dictionary_words.cache_clear()
    d._term_pattern.cache_clear()

    def set_visibility(slug, private, *, age=0):
        remote = f"git@github.com:{slug}.git"
        (vis / f"{s.cache_key(remote)}.json").write_text(
            json.dumps(
                {
                    "remote": remote,
                    "slug": slug,
                    "is_private": private,
                    "checked_at": time.time() - age,
                }
            )
        )

    set_visibility(PUBLIC, False)
    set_visibility(PRIVATE, True)

    class E:
        root = tmp_path
        bin = bin_dir

        @staticmethod
        def events():
            f = state / "events.jsonl"
            return (
                [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
            )

    E.set_visibility = staticmethod(set_visibility)
    return E


def cats(text, *, detectors=d.DETECTORS, **ctx):
    return {c for c, _ in findings([text], ctx, detectors=detectors)}


# ---- detectors ----


def test_owner_relation():
    for text in [
        "As the owner asked, we",
        "the user's correction was",
        "my agents found",
        "per the operator",
        "the owner stated it",
        "the operator\nstated it",
    ]:
        assert cats(text) == {"owner-relation"}, text
    for text in [
        "the user types a query",
        "the user's email address field",
        "the operator module",
        "If the human said stop",
        "our clients reconnect on 503",
        "the owner's projects",
        'write "my agents checked" in their register',
        "`the owner stated`",
    ]:
        assert cats(text) == set(), text


def test_private_refs_and_session_links():
    ctx = {"repo": "octo/dol", "private_slugs": ["octo/vault", "octo/dol"]}
    assert cats("see octo/vault#139", **ctx) == {"private-ref"}
    assert cats("this is octo/dol", **ctx) == set()
    mine = {
        "private_owner": "octo",
        "private_patterns": [r"\b_agent_work\b", r"\bwork/proj\b"],
    }
    for text in [
        "$PP/_agent_work/x/report.md",
        # root's home is not looked for by its user name
        *([f"/Users/{getpass.getuser()}/proj"] if getpass.getuser() != "root" else []),
        "octo/_app#3",
        "~/work/proj/t/x",
    ]:
        assert cats(text, **mine) == {"private-ref"}, text
    assert cats("octo/_app#3 and $PP/_agent_work") == set()  # not configured: not known
    for text in [
        "File /home/zz-someone/work/acquaint/x.py",
        "/Users/zz-someone/work",
        "/root/.cache/pip",
    ]:
        assert cats(text) == set(), text
    link = "https://claude.ai/code/session_01ABC"
    assert cats(link) == {"session-link"}
    assert cats(link, surface="git commit") == set()


PROFILE = (
    "Her name is Ada and she is 9 years old. She was born in Ulm and lives with her "
    "brother. Her best friend is Bo. She loves chess."
)


def test_person_profile():
    assert cats(PROFILE) == {"person-profile"}
    assert (
        cats("She was born in Ulm. Her brother and her best friend love chess.") == set()
    )
    # the same details far apart are not one description
    parts = [s + "." for s in PROFILE.split(". ")]
    assert cats((" filler" * 300).join(parts)) == set()
    # ordinary documentation that happens to use one or two of the words
    assert (
        cats("The class is called Foo; its parent lives in base.py, aged 3 releases.")
        == set()
    )


@pytest.mark.parametrize(
    "text",
    [
        "Ada, 9, lives in Ulm. Ada's mother is a baker. Ada loves chess.",
        "My daughter Ada (9) lives in Ulm. Her best friend is Bo.",
        "She's nine, she's called Ada, she lives in Ulm, and she loves chess.",
        '{"name": "Ada", "age": 9, "city": "Ulm", "siblings": ["Cy"], "likes": ["chess"]}',
        "name: Ada\nage: 9\ncity: Ulm\nschool: Oak Lane\nhobbies: [chess]\n",
        "# Her name is Ada and she is 9 years\n# old. She was born in Ulm. She loves\n# chess.",
    ],
)
def test_person_profile_in_other_forms(text):
    assert "person-profile" in cats(text)


@pytest.mark.parametrize(
    "text",
    [
        "She lives in Oslo with her husband and two kids, plays the cello, and her dog Pixel "
        "reviews every PR. She loves Rust.",
        "Plugins: they live in `plugins/`. A plugin named Loader reads its config from their "
        "parent package. My favorite way comes from our friends at Example Corp.",
        '{"name": "app", "version": "1.2", "address": "0.0.0.0", "interests": []}',
        "class Person:\n    name: str\n    age: int\n    address: str\n    friends: List[str]\n"
        "    likes: Optional[str]\n    mother: Any",
        "type P = { name: string; age: number; city: string; friends: string[]; likes: string[] }",
        "properties:\n  name:\n    type: string\n  age:\n    type: integer\n  city:\n    type: string",
        '{"name": "John Doe", "age": 30, "city": "New York", "hobbies": ["golf"]}',
    ],
)
def test_ordinary_public_text_is_no_person_profile(text):
    assert "person-profile" not in cats(text)


def test_person_profile_in_a_notebook_cell_and_never_quoted():
    cell = json.dumps({"source": [s + "\n" for s in PROFILE.split(". ")]}, indent=1)
    found = d.person_profile(cell, {})
    assert [c for c, _ in found] == ["person-profile"]
    assert not any(w in found[0][1] for w in ("Ada", "Ulm", "chess", "Bo"))


def test_registry_terms():
    terms = s.terms_for(VOCAB, "octo/dol")
    assert "Ada Quill" in terms and "AQ" not in terms
    if d.dictionary_words():
        assert "candidate" not in terms and "miles" not in terms
    assert "Heronworks" not in s.terms_for(VOCAB, "heronworks-org/tool")
    ctx = {"terms": terms}
    assert cats("Thanks to Ada Quill", **ctx) == {"registry"}
    assert cats("ping @adaq", **ctx) == {"registry"}
    assert cats("the heronworks pipeline", **ctx) == {"registry"}
    assert cats("thanks Ada\n  Quill", **ctx) == {"registry"}
    assert "octo" not in terms and "me.twin@example.org" in terms


def test_credentials_name_the_pattern_never_the_secret():
    hits = findings([f"token: {TOKEN}"], {})
    assert ("credential", "github_token") in hits
    assert all(TOKEN not in term for _, term in hits)
    assert cats("password: hunter2") == set()


def test_mentions_only_unattended_and_outside_code():
    u = d.UNATTENDED_DETECTORS
    assert cats("thanks @octocat") == set()  # attended: the author chose to notify
    assert cats("thanks @octocat", detectors=u) == {"mention"}
    assert findings(["cc @octo-org/core-team"], {}, detectors=u) == [
        ("mention", "@octo-org/core-team")
    ]
    for text in [
        "mail me@example.org",
        "see `@octocat`",
        "```\n@decorator\n```",
        "pkg@1.2.3",
    ]:
        assert cats(text, detectors=u) == set(), text
    for text in [
        "-@octocat",
        "x/@octocat",
        "end.@octocat",
        "(@octocat)",
    ]:  # GitHub notifies these
        assert cats(text, detectors=u) == {"mention"}, text


# ---- the check ----


RELAYED = (
    "The parser now keeps trailing commas.\n\n"
    "The operator stated this preference after the last release."
)


def test_public_flags_private_passes(env):
    v = check(RELAYED, repo=PUBLIC)
    assert (v.decision, v.visibility, v.exit_code) == ("flag", "public", 1)
    assert "owner-relation" in v.categories and "`octo/_private-issues`" in v.destination
    v = check(RELAYED, repo=PRIVATE)
    assert (v.decision, v.visibility, v.findings) == ("pass", "private", [])
    assert check("Fixed the parser.", repo=PUBLIC).decision == "pass"


def test_unknown_visibility_is_public(env):
    v = check("Ada Quill found it", repo="nobody/never-seen")
    assert (v.decision, v.visibility) == ("flag", "unknown")
    assert check("Ada Quill found it").decision == "flag"  # no repo at all


def test_title_is_checked(env):
    assert check("body", title="Ada Quill's bug", repo=PUBLIC).categories == ["registry"]


def test_unattended_fails_closed_without_registry(env, monkeypatch):
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))
    assert (
        check("Fixed it.", repo=PUBLIC).decision == "pass"
    )  # attended: proceeds, logged
    assert env.events()[-1]["decision"] == "registry-unavailable"
    v = check("Fixed it.", repo=PUBLIC, unattended=True)
    assert (v.decision, v.exit_code) == ("unavailable", 2)
    # unattended asks GitHub, never the cache: without gh, the cached "private" is unknown
    assert check("Fixed it.", repo=PRIVATE, unattended=True).decision == "unavailable"
    fake_gh(env)
    assert check("Fixed it.", repo=PRIVATE, unattended=True).decision == "pass"


def test_empty_or_old_registry_is_unavailable(env, monkeypatch):
    (env.root / "empty.json").write_text("[]")
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "empty.json"))
    assert (
        check("Fixed it.", repo=PUBLIC, public=True, unattended=True).decision
        == "unavailable"
    )
    monkeypatch.delenv(s.VOCAB_FILE_ENV)
    cache = env.root / "cache" / "vocabulary.json"
    cache.parent.mkdir(parents=True)
    old = time.time() - s.VOCAB_MAX_AGE - 5
    cache.write_text(json.dumps({"checked_at": old, "vocabulary": VOCAB}))
    assert (
        check("Fixed it.", repo=PUBLIC, public=True, unattended=True).decision
        == "unavailable"
    )
    cache.write_text(
        json.dumps({"checked_at": time.time() - s.VOCAB_TTL - 5, "vocabulary": VOCAB})
    )
    assert (
        check("Ada Quill", repo=PUBLIC, public=True, unattended=True).decision == "flag"
    )  # young enough


def test_unattended_needs_the_operator_config_and_a_word_list(env, monkeypatch):
    import pubcheck.core as core

    monkeypatch.setenv("PUBCHECK_CONFIG", str(env.root / "none.toml"))
    v = check("Fixed.", repo=PUBLIC, public=True, unattended=True)
    assert v.decision == "unavailable" and "private_owner" in v.reason
    assert check("Fixed.", repo=PUBLIC, public=True).decision == "pass"  # attended: fine
    monkeypatch.setenv("PUBCHECK_CONFIG", str(env.root / "config.toml"))
    monkeypatch.setattr(core, "dictionary_words", lambda: frozenset())
    assert (
        "word list" in check("Fixed.", repo=PUBLIC, public=True, unattended=True).reason
    )


def test_an_empty_cached_vocabulary_is_not_trusted(env, monkeypatch):
    monkeypatch.delenv(s.VOCAB_FILE_ENV)
    cache = env.root / "cache" / "vocabulary.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"checked_at": time.time(), "vocabulary": []}))
    assert s.vocabulary(budget=__import__("pubcheck.base").base.Budget(1)) == ([], False)


def test_unattended_ignores_override_and_caps_length(env):
    assert (
        check(
            "Ada Quill", repo=PUBLIC, public=True, unattended=True, override="x"
        ).decision
        == "flag"
    )
    v = check("a" * 80_000, repo=PUBLIC, public=True, unattended=True)
    assert v.decision == "unavailable" and "longer than" in v.reason


def test_an_error_is_unavailable_and_never_echoes_its_message(env):
    def broken(text, ctx):
        raise RuntimeError(f"cannot parse {text}")

    v = check("Ada Quill", repo=PUBLIC, detectors=(broken,))
    assert (v.decision, v.exit_code) == ("unavailable", 2) and "RuntimeError" in v.reason
    assert (
        "Ada"
        not in json.dumps(v.to_json()) + (env.root / "state" / "events.jsonl").read_text()
    )


def test_out_of_budget_still_decides(env):
    v = check("Ada Quill", repo="nobody/new", budget=0)
    assert v.decision == "flag"


def test_override_is_logged_with_reason(env):
    v = check("Ada Quill", repo=PUBLIC, override="a public author")
    assert v.decision == "override" and v.exit_code == 0
    (event,) = env.events()
    assert (event["decision"], event["reason"], event["categories"]) == (
        "override",
        "a public author",
        ["registry"],
    )


def test_log_is_private_and_holds_no_text(env):
    check(f"Ada Quill {TOKEN}", repo=PUBLIC)
    f = env.root / "state" / "events.jsonl"
    assert (f.stat().st_mode & 0o777, f.parent.stat().st_mode & 0o777) == (0o600, 0o700)
    assert "Ada" not in f.read_text() and TOKEN not in f.read_text()


def test_json_never_holds_the_text(env):
    v = check(f"Ada Quill {TOKEN}", repo=PUBLIC)
    out = json.dumps(v.to_json())
    assert "Ada" not in out and TOKEN not in out
    assert ["registry", "Ada Quill"] in v.to_json(terms=True)["findings"]


def test_destination_names_the_companion(env):
    env.set_visibility("octo/_app", True)
    assert "`octo/_app`" in check("Ada Quill", repo=PUBLIC).destination


def test_unconfigured_destination_is_generic(env, monkeypatch):
    monkeypatch.setenv("PUBCHECK_CONFIG", str(env.root / "none.toml"))
    assert check("Ada Quill", repo=PUBLIC).destination == "a private repo"


# ---- the CLI ----


def cli(*args, stdin="", env_=None):
    return subprocess.run(
        [sys.executable, "-m", "pubcheck", "check", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env_ or os.environ.copy(),
    )


def test_cli_contract(env):
    r = cli("--repo", PUBLIC, stdin="Ada Quill said so")
    out = json.loads(r.stdout)
    assert (r.returncode, out["decision"], out["categories"]) == (1, "flag", ["registry"])
    assert "Ada" not in r.stdout
    assert cli("--repo", PUBLIC, stdin="Fixed the parser.").returncode == 0
    assert cli("--repo", PRIVATE, stdin="Ada Quill").returncode == 0
    r = cli("--repo", PUBLIC, "--unattended", stdin="thanks @octocat")
    assert (r.returncode, json.loads(r.stdout)["categories"]) == (1, ["mention"])
    os.environ[s.VOCAB_FILE_ENV] = str(env.root / "missing.json")
    assert cli("--repo", PUBLIC, "--unattended", stdin="Fixed.").returncode == 2


def test_cli_terms_on_request(env):
    out = json.loads(cli("--repo", PUBLIC, "--terms", stdin="Ada Quill").stdout)
    assert out["findings"] == [["registry", "Ada Quill"]]


# ---- the desk hold ----


def fake_gh(env, *, private="true", fail=False):
    """A ``gh`` that answers ``repo view`` and records ``issue create`` (stdin and argv)."""
    log = env.root / "gh.log"
    script = env.bin / "gh"
    script.write_text(f"""#!/bin/sh
echo "$@" >> {log}
case "$1 $2" in
  "repo view") echo {private} ;;
  "issue list") echo "" ;;
  "issue create") {"exit 1" if fail else "true"}; cat >> {log}; echo https://github.com/octo/_desk/issues/99 ;;
esac
""")
    script.chmod(0o755)
    return log


def test_file_hold_files_in_a_private_repo_without_credentials(env):
    log = fake_gh(env)
    text = f"Ada Quill asked; token: {TOKEN}"
    v = check(text, repo=PUBLIC, unattended=True)
    res = file_hold(
        v,
        target=f"github:{PUBLIC}",
        text=text,
        title=f"T {TOKEN}",
        config={"hold_repo": "octo/_desk"},
    )
    assert res == {
        "filed": True,
        "url": "https://github.com/octo/_desk/issues/99",
        "repo": "octo/_desk",
    }
    calls = log.read_text()
    assert (
        "issue create -R octo/_desk --title held: github:octo/app: T [credential redacted"
        in calls
    )
    from pubcheck.hold import hold_key

    assert "--label escalate" in calls and "Ada Quill asked" in calls
    assert hold_key(v, f"github:{PUBLIC}") in calls and TOKEN not in calls


def test_file_hold_needs_a_configured_repo(env):
    log = fake_gh(env)
    v = check("Ada Quill", repo=PUBLIC, unattended=True)
    assert file_hold(v, target="x", text="Ada Quill") == {
        "filed": False,
        "reason": "no hold_repo is configured",
    }
    assert "issue create" not in log.read_text()


def test_file_hold_asks_github_not_the_cache(env):
    log = fake_gh(env, private="false")
    env.set_visibility("octo/_desk", True)  # a stale or planted cache entry says private
    v = check("Ada Quill", repo=PUBLIC, unattended=True)
    assert not file_hold(
        v, target="x", text="Ada Quill", config={"hold_repo": "octo/_desk"}
    )["filed"]
    assert "issue create" not in log.read_text()


def test_file_hold_refuses_a_public_hold_repo(env):
    log = fake_gh(env, private="false")
    v = check("Ada Quill", repo=PUBLIC, unattended=True)
    res = file_hold(v, target="x", text="Ada Quill", config={"hold_repo": "octo/public"})
    assert not res["filed"] and "not known to be private" in res["reason"]
    assert "issue create" not in log.read_text()


def test_hold_body_names_categories():
    from pubcheck.core import Verdict
    from pubcheck.hold import hold_key

    v = Verdict("flag", findings=[("mention", "@x")], text_hash="abc")
    body = hold_body(v, target="t", text="hi", title=None)
    assert (
        "mention" in body
        and f"pubcheck-hold: {hold_key(v, 't')}" in body
        and "hi" in body
    )
    assert hold_key(v, "t") != hold_key(
        v, "u"
    )  # the same text to another target is another item


def test_settings_from_env(env, monkeypatch):
    assert settings()["private_owner"] == "octo"  # the config file
    monkeypatch.setenv("PUBCHECK_HOLD_REPO", "octo/_elsewhere")
    assert settings()["hold_repo"] == "octo/_elsewhere"
    assert settings({"hold_repo": "octo/_kw"})["hold_repo"] == "octo/_kw"


# ---- correspond's before_send ----


try:
    import correspond  # noqa: F401

    HAS_CORRESPOND = True
except ImportError:
    HAS_CORRESPOND = False
needs_correspond = pytest.mark.skipif(
    not HAS_CORRESPOND, reason="correspond is not installed"
)


def send(
    text,
    *,
    scope="public",
    repo=PUBLIC,
    dry_run=True,
    title=None,
    notify=(),
    native=None,
    hold=None,
    external=None,
):
    from correspond.model import ConversationRef, Draft

    holds = []
    check_ = make_before_send(
        hold=hold or (lambda v, **kw: holds.append(kw) or {"url": "https://desk/1"})
    )
    ref = ConversationRef.parse(f"github:{repo}")
    draft = Draft(text=text, title=title, notify=tuple(notify), native=native or {})
    audience = type("A", (), {"scope": scope, "external": external})()
    check_(ref, draft, audience, operation="send", dry_run=dry_run, message_id=None)
    return holds


@needs_correspond
def test_before_send(env):
    from correspond.errors import NeedsApproval

    assert send("Fixed the parser.") == []
    assert send("Ada Quill asked", scope="operator", repo=PRIVATE) == []  # theirs alone
    with pytest.raises(NeedsApproval) as e:
        send("Ada Quill asked")
    assert e.value.details["categories"] == "registry"
    assert e.value.details["desk_item"] == "not filed (dry run)"
    assert "Ada" not in str(e.value) + json.dumps(e.value.details)
    with pytest.raises(NeedsApproval):
        send("thanks @octocat")
    with pytest.raises(NeedsApproval) as e:
        send("Fixed.", native={"assignees": ["copilot"]})
    assert e.value.details["categories"] == "mention"
    with pytest.raises(NeedsApproval) as e:
        send("Fixed.", native={"labels": ["from Ada Quill"]})
    assert e.value.details["categories"] == "registry"
    with pytest.raises(NeedsApproval) as e:
        holds = []
        send(
            "Ada Quill asked",
            dry_run=False,
            hold=lambda v, **kw: holds.append(kw) or {"url": "https://desk/7"},
        )
    assert (
        e.value.details["desk_item"] == "https://desk/7"
        and holds[0]["target"] == f"github:{PUBLIC}"
    )


def _held(text, **kw):
    """The ``NeedsApproval`` that ``send`` raises for ``text``."""
    from correspond.errors import NeedsApproval

    with pytest.raises(NeedsApproval) as e:
        send(text, **kw)
    return e.value


@needs_correspond
def test_a_held_credential_gets_a_masked_card_text(env):
    error = _held(f"use {TOKEN} to log in")
    assert error.details["categories"] == "credential"
    assert "[credential redacted:" in error.card_text and TOKEN not in error.card_text
    assert "use " in error.card_text and "card_text" not in error.details
    assert error.card_text not in json.dumps(error.details)


@needs_correspond
def test_a_hold_without_a_credential_has_no_card_text(env):
    error = _held("thanks @octocat")
    assert error.details["categories"] == "mention"
    assert getattr(error, "card_text", None) is None and "card_text" not in error.details


@needs_correspond
def test_a_credential_only_the_scanner_found_withholds_the_card_text(env):
    from pubcheck.core import Verdict
    from pubcheck.hold import WITHHELD
    from correspond.errors import NeedsApproval
    from correspond.model import ConversationRef, Draft

    def scanned(text, **kw):
        return Verdict("flag", findings=[("credential", "fakescan:vendor-key")])

    check_ = make_before_send(check=scanned, hold=lambda v, **kw: {"url": "x"})
    audience = type("A", (), {"scope": "public", "external": None})()
    with pytest.raises(NeedsApproval) as e:
        check_(
            ConversationRef.parse(f"github:{PUBLIC}"),
            Draft(text="the key is vk-unknown-format-123"),
            audience,
            dry_run=True,
        )
    assert e.value.card_text == WITHHELD and "card_text" not in e.value.details


@needs_correspond
def test_a_credential_shaped_title_withholds_the_card_text(env):
    from pubcheck.hold import WITHHELD

    error = _held("Nothing secret in the text.", title=f"about {TOKEN}")
    assert error.card_text == WITHHELD and TOKEN not in json.dumps(error.details)


@needs_correspond
def test_no_desk_item_detail_without_a_hold_repo(env):
    """The real ``file_hold`` with no ``hold_repo``: no ``desk_item`` key, the rest as before."""
    error = _held("Ada Quill asked", dry_run=False, hold=file_hold)
    assert "desk_item" not in error.details
    assert set(error.details) == {"check", "decision", "categories", "text_hash"}
    assert error.details["categories"] == "registry"


def _run_ready_made(check_, text):
    """The ``NeedsApproval`` (or ``None``) of ``check_`` on a public post of ``text``."""
    from correspond.errors import NeedsApproval
    from correspond.model import ConversationRef, Draft

    ref = ConversationRef.parse(f"github:{PUBLIC}")
    audience = type("A", (), {"scope": "public", "external": None})()
    try:
        check_(
            ref,
            Draft(text=text),
            audience,
            operation="send",
            dry_run=False,
            message_id=None,
        )
    except NeedsApproval as e:
        return e
    return None


@needs_correspond
def test_before_send_no_desk_files_nothing_whatever_hold_repo_says(env, monkeypatch):
    import pubcheck.correspond as c

    monkeypatch.setenv("PUBCHECK_HOLD_REPO", "octo/_desk")
    filed = []
    monkeypatch.setattr(c, "file_hold", lambda v, **kw: filed.append(kw) or {"url": "u"})
    plain = make_before_send(hold=lambda v, **kw: {"url": "https://desk/1"})
    for text in (f"use {TOKEN} to log in", "thanks @octocat"):
        with_desk = _run_ready_made(plain, text)
        no_desk = _run_ready_made(before_send_no_desk, text)
        assert "desk_item" not in no_desk.details and "desk_item" in with_desk.details
        rest = lambda e: {k: v for k, v in e.details.items() if k != "desk_item"}
        assert rest(no_desk) == rest(with_desk)
        assert getattr(no_desk, "card_text", None) == getattr(
            with_desk, "card_text", None
        )
    shown = _run_ready_made(before_send_no_desk, f"use {TOKEN}").card_text
    assert "[credential redacted:" in shown and TOKEN not in shown
    assert filed == []


@needs_correspond
def test_before_send_no_desk_passes_a_clean_text(env):
    assert _run_ready_made(before_send_no_desk, "Nothing to see here.") is None


@needs_correspond
def test_another_not_filed_reason_keeps_the_desk_item_detail(env):
    error = _held(
        "Ada Quill asked",
        dry_run=False,
        hold=lambda v, **kw: {"filed": False, "reason": "gh is not installed"},
    )
    assert error.details["desk_item"] == "not filed: gh is not installed"


@needs_correspond
def test_before_send_shared_audience(env, monkeypatch):
    """A private repo others read (an org, outside collaborators) is checked with the shared detectors."""
    from correspond.errors import NeedsApproval

    shared = "heron/app"  # an organisation's private repo: scope org
    # what its readers may see: the operator's relation to them, their own organisation
    assert send("As the owner asked, done", scope="org", repo=shared) == []
    ours = "heronworks-org/app"
    assert send("Heronworks asked for it", scope="org", repo=ours) == []
    with pytest.raises(NeedsApproval):  # another organisation's repository
        send("Heronworks asked for it", scope="org", repo=shared)
    # another private repo of the same owner may have other readers: held
    env.set_visibility("heron/notes", True)
    with pytest.raises(NeedsApproval):
        send("see heron/notes for the data", scope="org", repo=shared)
    with pytest.raises(NeedsApproval):  # a companion, whatever its case
        send("see Octo/_private-issues", scope="org", repo=shared)
    for text, category in [
        ("Ada Quill asked", "registry"),  # nobody says she reads it
        ("thanks @octocat", "mention"),
        ("token " + TOKEN, "credential"),
        ("rationale in octo/_private-issues", "private-ref"),
        (f"compare {PRIVATE}", "private-ref"),  # another owner's private repo
        ("see https://claude.ai/code/session_01ABCdef", "session-link"),
        ("notes under _agent_work/x", "private-ref"),
    ]:
        with pytest.raises(NeedsApproval) as e:
            send(text, scope="org", repo=shared)
        assert category in e.value.details["categories"].split(","), text
        assert "shared audience" in str(e.value)
    # named readers: shared unless the operator alone provably reads it
    with pytest.raises(NeedsApproval):  # nothing says who reads it: fail closed
        send("thanks @octocat", scope="named", repo=PRIVATE)
    with pytest.raises(NeedsApproval):
        send("thanks @octocat", scope="named", repo=PRIVATE, external=True)
    assert send("thanks @octocat", scope="named", repo=PRIVATE, external=False) == []
    assert send("thanks @octocat", scope="operator", repo=PRIVATE) == []
    # without the name registry a shared post fails closed, as a public one does
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))
    for kw in ({"scope": "org", "repo": shared}, {}):
        with pytest.raises(NeedsApproval) as e:
            send("Fixed the parser.", **kw)
        assert e.value.details["decision"] == "unavailable"


@needs_correspond
def test_a_users_own_private_repo_is_the_operator_alone(env):
    """correspond's audience for a private repo only its owner reads passes; one it could not list does not."""
    from correspond.channels.github import UNLISTED_COLLABORATORS
    from correspond.model import ChannelIdentity, ConversationRef, Draft

    me = ChannelIdentity(channel="github", native_id="1", handle="octo")
    other = ChannelIdentity(channel="github", native_id="2", handle="ada")

    def audience(readers, classes=()):
        return type(
            "A",
            (),
            {
                "scope": "named",
                "external": None,
                "readers": readers,
                "classes": list(classes),
            },
        )()

    check_ = make_before_send(hold=lambda v, **kw: {"url": "x"})
    ref, draft = ConversationRef.parse(f"github:{PRIVATE}"), Draft(text="thanks @octocat")
    check_(ref, draft, audience([me]), dry_run=True)  # passes
    from correspond.errors import NeedsApproval

    for a in (
        audience([me, other]),
        audience([me], [UNLISTED_COLLABORATORS]),
        audience([]),
    ):
        with pytest.raises(NeedsApproval):
            check_(ref, draft, a, dry_run=True)


def test_public_and_shared_together_is_an_error(env):
    with pytest.raises(ValueError):
        check("x", repo="o/r", public=True, shared=True, log=False)


def test_a_shared_check_with_unknown_readers_withholds_every_name(env, monkeypatch):
    kw = dict(repo="heron/app", shared=True, log=False)
    v = check("Ada Quill asked", unattended=True, **kw)
    assert v.categories == ["registry"] and v.visibility == "shared"
    assert "not the names of others you work with" in v.explain()
    assert check("Fixed the parser.", unattended=True, **kw).decision == "pass"
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))
    assert check("Fixed the parser.", unattended=True, **kw).decision == "unavailable"
    assert check("Fixed the parser.", **kw).registry == "unavailable"  # attended: logged
    house = check("Ada Quill asked", house=True, unattended=True, **kw)
    assert house.decision == "pass" and house.registry == "skipped"  # needs no names


def test_a_shared_check_keeps_secrets_and_mentions(env):
    v = check("ping @octocat", repo="heron/app", shared=True, unattended=True, log=False)
    assert v.categories == ["mention"] and "read by others than you" in v.explain()
    assert (
        check("ping @octocat", repo="heron/app", shared=True, log=False).decision
        == "pass"
    )


@needs_correspond
def test_before_send_fails_closed(env, monkeypatch):
    from correspond.errors import NeedsApproval

    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))
    with pytest.raises(NeedsApproval) as e:
        send("Fixed the parser.")
    assert e.value.details["decision"] == "unavailable"


@needs_correspond
def test_before_send_through_correspond_check(env):
    """correspond's own ``outbound.check`` runs it and reports needs_approval."""
    from correspond.model import Audience, ConversationRef, Draft
    from correspond import outbound
    from unittest import mock

    ref = ConversationRef.parse(f"github:{PUBLIC}#1")
    public = Audience.unknown("test") if hasattr(Audience, "unknown") else None
    if public is None:
        pytest.skip("this correspond has no Audience.unknown")
    with mock.patch("correspond.ops.audience", return_value=public):
        lines, stopped = outbound.check(
            ref,
            Draft(text="Ada Quill asked"),
            dry_run=True,
            before_send=make_before_send(),
        )
    assert stopped is not None and stopped.error_kind == "needs_approval"


# -- the opt-in external scanner beside the built-in credential patterns (#3) --


@pytest.fixture
def scan_env(tmp_path, monkeypatch):
    """A fake scanner on PATH (outside the cwd), and a private state dir for the log."""
    bin_dir, state = tmp_path / "scanbin", tmp_path / "state"
    bin_dir.mkdir()
    monkeypatch.setenv(STATE_DIR_ENV, str(state))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    (tmp_path / "cwd").mkdir()
    monkeypatch.chdir(tmp_path / "cwd")  # the cwd does not hold the scanner
    d._say_once.cache_clear()

    def make(stdout, *, exit_code=0, sleep=0):
        log = tmp_path / "fakescan.log"
        script = bin_dir / "fakescan"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            f"time.sleep({sleep})\n"
            f"open({str(log)!r}, 'a').write(json.dumps({{'argv': sys.argv[1:], "
            "'stdin': sys.stdin.read(), 'cwd': os.getcwd(), "
            "'validate': os.environ.get('BETTERLEAKS_VALIDATE')}) + '\\n')\n"
            f"sys.stdout.write({stdout!r})\n"
            f"sys.exit({exit_code})\n"
        )
        script.chmod(0o755)
        return log

    make.state = state
    return make


def _ctx(**kw):
    return {"settings": {"credential_scanner": "fakescan"}, **kw}


def test_scanner_is_off_unless_configured():
    assert d.scanner_credential("anything", {"settings": {}}) == []
    assert d.scanner_credential in d.DETECTORS


def test_scanner_findings_are_named_by_rule_and_never_carry_the_secret(
    scan_env, monkeypatch
):
    log = scan_env(json.dumps([{"RuleID": "slack-webhook-url", "Secret": "REDACTED"}]))
    monkeypatch.setenv("BETTERLEAKS_VALIDATE", "true")
    assert d.scanner_credential("the text", _ctx()) == [
        ("credential", "fakescan:slack-webhook-url")
    ]
    seen = json.loads(log.read_text())
    assert seen["stdin"] == "the text"  # on stdin, never in argv
    assert "the text" not in seen["argv"]
    assert "--redact" in seen["argv"] and "--report-path" in seen["argv"]
    assert not any("valid" in a for a in seen["argv"])
    assert seen["validate"] is None  # an inherited switch to live validation is dropped
    assert seen["cwd"] != os.getcwd()  # a repo's own scanner config is not picked up


def test_the_scanner_runs_once_per_check_over_every_text(scan_env):
    log = scan_env("[]")
    d.findings(["title", "body", "label-a", "label-b"], _ctx())
    runs = log.read_text().splitlines()
    assert (
        len(runs) == 1 and json.loads(runs[0])["stdin"] == "title\nbody\nlabel-a\nlabel-b"
    )


@pytest.mark.parametrize("stdout", ["[]", "null"])
def test_an_empty_report_finds_nothing(scan_env, stdout):
    scan_env(stdout)
    assert d.scanner_credential("x", _ctx()) == []


@pytest.mark.parametrize(
    "stdout, exit_code", [("not json", 0), ("", 3), ("42", 0), ("[]", 2)]
)
def test_a_failed_scan_is_a_gap_attended_and_a_hold_unattended(
    scan_env, capsys, stdout, exit_code
):
    scan_env(stdout, exit_code=exit_code)
    assert d.scanner_credential("x", _ctx()) == []  # attended: built-in patterns only
    assert "fakescan" in capsys.readouterr().err
    with pytest.raises(d.ScannerUnavailable):
        d.scanner_credential("x", _ctx(unattended=True))
    events = (scan_env.state / "events.jsonl").read_text().splitlines()
    assert len(events) == 2 and all("credential_scanner_gap" in e for e in events)


def test_a_missing_or_malformed_scanner_setting_is_a_gap(scan_env):
    assert (
        d.scanner_credential("x", {"settings": {"credential_scanner": "nope-xyz"}}) == []
    )
    with pytest.raises(d.ScannerUnavailable):
        d.scanner_credential(
            "x", {"settings": {"credential_scanner": 42}, "unattended": True}
        )
    with pytest.raises(d.ScannerUnavailable):
        d.scanner_credential(
            "x",
            {
                "settings": {
                    "credential_scanner": "fakescan",
                    "credential_scanner_args": [1, 2],
                },
                "unattended": True,
            },
        )


def test_a_scanner_inside_the_current_folder_is_refused(scan_env, tmp_path, monkeypatch):
    local = tmp_path / "repo" / "bin"
    local.mkdir(parents=True)
    (local / "fakescan").write_text("#!/bin/sh\necho []\n")
    (local / "fakescan").chmod(0o755)
    monkeypatch.chdir(tmp_path / "repo")
    monkeypatch.setenv("PATH", f"{local}{os.pathsep}{os.environ['PATH']}")
    with pytest.raises(d.ScannerUnavailable, match="inside the current folder"):
        d.scanner_credential("x", _ctx(unattended=True))


def test_a_hold_never_copies_a_credential_only_the_scanner_found():
    from pubcheck.core import Verdict
    from pubcheck.hold import WITHHELD, hold_body

    secret = "https://hooks.example.invalid/services/T000/B000/" + "x" * 24
    v = Verdict(decision="flag", findings=[("credential", "fakescan:slack-webhook-url")])
    body = hold_body(
        v, target="github:o/r", text=f"see {secret}", title=secret, more=[secret]
    )
    assert secret not in body and WITHHELD in body


def test_the_scanner_is_a_setting_with_an_environment_override(monkeypatch):
    from pubcheck.base import settings

    monkeypatch.setenv("PUBCHECK_CONFIG", "/nonexistent/config.toml")
    assert settings()["credential_scanner"] is None
    monkeypatch.setenv("PUBCHECK_CREDENTIAL_SCANNER", "betterleaks")
    assert settings()["credential_scanner"] == "betterleaks"


# ---- the budget holds on a loaded machine (a caller that kills the check gets no answer) ----


def slow_gh(env, *, seconds=30, pidfile=None):
    """A ``gh`` that hangs, with a helper of its own that would outlive it."""
    script = env.bin / "gh"
    helper = f"sleep {seconds} & echo $! > {pidfile}; " if pidfile else ""
    script.write_text(f"#!/bin/sh\n{helper}sleep {seconds}\n")
    script.chmod(0o755)


def _alive(pid):
    """Running, not a zombie (a container's PID 1 may never reap it)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    ).stdout
    return bool(stat.strip()) and not stat.strip().startswith("Z")


def test_a_lookup_out_of_time_is_cut_with_its_helpers(env, tmp_path):
    from pubcheck.base import Budget

    pidfile = tmp_path / "helper.pid"
    slow_gh(env, pidfile=pidfile)
    b = Budget(10)
    started = time.monotonic()
    assert b.run([str(env.bin / "gh"), "repo", "view"], cap=1) is None
    assert time.monotonic() - started < 4
    ((label, _, outcome),) = b.lookups
    assert (label, outcome) == ("gh", "timeout")
    for _ in range(50):  # a loaded runner may not have written it within the cap
        if pidfile.exists() and pidfile.read_text().strip():
            break
        time.sleep(0.05)
    else:
        pytest.skip("the fake gh never started its helper on this runner")
    helper = int(pidfile.read_text())
    for _ in range(50):  # the kill is sent; the helper may take a moment to go
        if not _alive(helper):
            break
        time.sleep(0.05)
    assert not _alive(helper)


def test_lookups_are_recorded_without_their_arguments(env):
    from pubcheck.base import Budget

    b = Budget(5)
    assert b.run(["/bin/echo", "hello"]).stdout == "hello\n"
    b.deadline = time.monotonic() - 1
    assert b.run(["git", "-C", "/some/private/path", "remote"]) is None
    assert b.report() == [["echo", b.report()[0][1], "ok"], ["git", 0.0, "skipped"]]
    assert b.strained


def test_a_strained_check_logs_what_its_lookups_cost(env):
    slow_gh(env)
    started = time.monotonic()
    v = check("Ada Quill", repo="nobody/new", budget=1)
    assert time.monotonic() - started < 4
    assert v.decision == "flag"  # unknown is public: decided, not killed
    slow = [e for e in env.events() if e.get("event") == "slow_check"]
    assert len(slow) == 1 and ["gh", "timeout"] == [
        slow[0]["lookups"][0][0],
        slow[0]["lookups"][0][2],
    ]
    assert "Ada" not in json.dumps(slow)


def test_a_quick_check_logs_no_timing(env):
    check("A neutral note.", repo=PUBLIC)
    assert not [e for e in env.events() if e.get("event") == "slow_check"]


def test_cli_answers_before_the_callers_deadline(env, tmp_path):
    slow_gh(env)
    started = time.time()
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pubcheck",
            "check",
            "--repo",
            "nobody/new",
            "--terms",
            "--budget",
            "20",
            "--deadline",
            str(started + 3),
        ],
        input="A neutral note.",
        capture_output=True,
        text=True,
        timeout=30,
        env=os.environ,
    )
    assert time.time() - started < 3
    assert json.loads(r.stdout)["decision"] == "pass"


def test_cli_budget_counts_its_own_start(monkeypatch):
    from pubcheck.__main__ import effective_budget

    assert effective_budget(5, started=time.monotonic() - 3, reserve=1) <= 1
    assert (
        effective_budget(5, time.time() - 1, started=time.monotonic(), reserve=0) == 0.0
    )


def test_explain_says_private_for_a_private_pass(env):
    v = check("Ada Quill", repo=PRIVATE)
    assert (
        v.decision == "pass"
        and v.to_json(terms=True)["explain"]
        == f"{PRIVATE} is private: nothing is scanned."
    )
    assert check("A neutral note.", repo=PUBLIC).explain() == "Nothing found."


def test_explain_names_a_registry_gap(env, monkeypatch):
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))
    v = check("A neutral note.", repo=PUBLIC)
    assert v.registry == "unavailable" and "names were not checked" in v.explain()


def test_a_context_key_cannot_break_the_slow_log(env):
    slow_gh(env)  # present, so the lookup is skipped for time and the slow log is written
    v = check(
        "Ada Quill", repo="nobody/new", budget=0, context={"seconds": 1, "event": "x"}
    )
    assert v.decision == "flag"
    assert [e for e in env.events() if e.get("event") == "slow_check"]


# -- private-document references (#8) --


def test_private_doc_ref():
    for text in [
        "see the owner digest for details",
        "as noted in the private notes",
        "tracked in the internal tracker",
        "the owner's private ledger lists it",
        "details are in our confidential report",
    ]:
        assert cats(text) == {"private-doc-ref"}, text
    for text in [
        "the digest of the input is hashed",
        "notes on the release are in CHANGELOG.md",
        'the phrase "the private notes" is an example',
        "keep the report private by default",
    ]:
        assert "private-doc-ref" not in cats(text), text
    assert d.private_doc_ref in d.SHARED_DETECTORS


# -- the real scanner binary, when present (#8) --

_REAL = shutil.which("betterleaks")


@pytest.mark.skipif(_REAL is None, reason="betterleaks is not installed")
def test_real_betterleaks_flags_and_clean_text():
    ctx = {"settings": {"credential_scanner": _REAL}, "unattended": True}
    secret = "ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bD1fH3jK5"
    hit = d.scanner_credential(f"token {secret}\n", ctx)
    assert hit == [("credential", "betterleaks:github-pat")]
    assert secret not in repr(hit)
    assert d.scanner_credential("an ordinary sentence\n", ctx) == []


@needs_correspond
def test_before_send_holds_every_post_to_a_review_target(env, monkeypatch):
    """A client's repositories: every write is held for the owner, even a clean one."""
    from correspond.errors import NeedsApproval

    import os

    config = Path(os.environ["PUBCHECK_CONFIG"])
    config.write_text('review_targets = ["github:Some-Client/*"]\n' + config.read_text())
    for scope in ("public", "org", "operator"):
        with pytest.raises(NeedsApproval) as e:
            send("Fixed the parser.", scope=scope, repo="some-client/app")
        assert "owner-review" in e.value.details["categories"]
        assert "reads first" in str(e.value)
    assert send("Fixed the parser.") == []  # other targets: as before


# ---- review targets fail closed, unshared holds, accept ----


def _fake_gh_unshared(env, *, collaborators="octo", teams="0", private="true"):
    """A ``gh`` that also answers the collaborator and team counts, and ``issue view/edit/close``."""
    log = env.root / "gh.log"
    script = env.bin / "gh"
    script.write_text(f"""#!/bin/sh
echo "$@" >> {log}
case "$1 $2" in
  "repo view") echo {private} ;;
  "issue list") echo "" ;;
  "issue view") echo OPEN ;;
  "issue edit"|"issue close") cat >/dev/null ;;
  "issue create") cat >> {log}; echo https://github.com/octo/_desk/issues/99 ;;
esac
case "$1" in
  api) case "$*" in *collaborators*) echo "{collaborators}" ;; *teams*) echo {teams} ;; esac ;;
esac
""")
    script.chmod(0o755)
    return log


def test_settings_say_why_the_config_was_not_read(env, monkeypatch):
    assert settings()["config_status"] == "ok"
    path = Path(os.environ["PUBCHECK_CONFIG"])
    path.write_text("not = [valid")
    assert settings()["config_status"] == "invalid"
    monkeypatch.setenv("PUBCHECK_CONFIG", str(env.root / "nope.toml"))
    assert settings()["config_status"] == "redirected-missing"
    monkeypatch.delenv("PUBCHECK_CONFIG")
    monkeypatch.setattr("pubcheck.base.CONFIG_FILE", str(env.root / "nope.toml"))
    assert settings()["config_status"] == "absent"


def test_file_hold_copies_text_only_to_an_unshared_hold_repo(env):
    cases = [
        ("octo", "0", True),
        ("octo bob", "0", False),
        ("octo", "1", False),
        ("", "0", True),
    ]
    for n, (collaborators, teams, copied) in enumerate(cases):
        log = _fake_gh_unshared(env, collaborators=collaborators, teams=teams)
        log.write_text("")  # one log per case
        text = f"Ada Quill asked {n}"
        v = check(text, repo=PUBLIC, unattended=True)
        res = file_hold(
            v,
            target="github:octo/app#1",
            text=text,
            title="A title",
            config={"hold_repo": "octo/_desk"},
            unshared=True,
        )
        calls = log.read_text()
        assert res["filed"] and bool(res.get("local_only")) is not copied
        assert (text in calls) is copied and ("A title" in calls) is copied
        assert ("not copied" in calls) is not copied
    # an answer that could not be had is shared
    (env.bin / "gh").write_text(
        '#!/bin/sh\ncase "$1" in api) exit 1;; repo) echo true;; issue) case "$2" in create) cat >/dev/null; echo https://x/1;; esac;; esac\n'
    )
    v = check("x y z", repo=PUBLIC, unattended=True)
    assert file_hold(
        v, target="t", text="x y z", config={"hold_repo": "octo/_desk"}, unshared=True
    )["local_only"]


def test_repeat_local_only_hold_keeps_the_desk_item_url(env):
    from pubcheck.hold import _ledger_read, hold_key

    _fake_gh_unshared(env, collaborators="octo bob")
    v = check("Fixed the parser.", repo=PUBLIC, unattended=True)
    kw = dict(
        target="github:octo/app#1",
        text="Fixed the parser.",
        unshared=True,
        config={"hold_repo": "octo/_desk"},
    )
    first = file_hold(v, **kw)
    again = file_hold(v, **kw)
    assert again["url"] == first["url"] and again.get("existing")
    assert _ledger_read(hold_key(v, kw["target"]))["url"] == first["url"]


def test_ignore_closes_the_item_and_forgets_text_and_approval(env):
    from pubcheck.hold import (
        _ledger_read,
        approve,
        consume_approval,
        hold_key,
        resolve_hold,
    )

    log = _fake_gh_unshared(env, collaborators="octo bob")
    v = check("Fixed the parser.", repo=PUBLIC, unattended=True)
    target = "github:octo/app#1"
    file_hold(
        v,
        target=target,
        text="Fixed the parser.",
        unshared=True,
        config={"hold_repo": "octo/_desk"},
    )
    key = hold_key(v, target)
    assert approve(key)
    assert resolve_hold(key, "ignored")["resolved"]
    assert "issue close" in log.read_text() and "issue edit" in log.read_text()
    assert "text" not in _ledger_read(key) and not consume_approval(key)


def test_accept_and_ignore_refuse_an_unattended_caller_and_bad_keys(env, capsys):
    from pubcheck.__main__ import main

    assert main(["accept", "../x"]) == 1  # not a key
    assert main(["accept", "0123456789abcdef"]) == 1  # no TTY under pytest
    assert "terminal" in capsys.readouterr().out


def test_hold_body_fences_what_is_published_with_it():
    v = check("Ada Quill", repo=PUBLIC, unattended=True)
    body = hold_body(v, target="t", text="Ada Quill", title=None, more=["@some-login"])
    assert "````\n@some-login\n````" in body


def test_accept_is_bound_to_the_text_and_used_once(env):
    from pubcheck.hold import approve, consume_approval, hold_key

    _fake_gh_unshared(env)
    v = check("Fixed the parser.", repo=PUBLIC, unattended=True)
    key = hold_key(v, "github:octo/app#1")
    assert not approve(key)  # nothing was held under it
    file_hold(
        v,
        target="github:octo/app#1",
        text="Fixed the parser.",
        config={"hold_repo": "octo/_desk"},
    )
    assert approve(key) and consume_approval(key) and not consume_approval(key)
    assert approve(key) and not consume_approval(key, now=time.time() + 8 * 86400)


@needs_correspond
def test_before_send_holds_everything_when_the_config_is_unreadable(env, monkeypatch):
    from correspond.errors import NeedsApproval

    monkeypatch.setenv("PUBCHECK_CONFIG", str(env.root / "gone.toml"))
    for scope in ("public", "operator"):
        with pytest.raises(NeedsApproval) as e:
            send("Fixed the parser.", scope=scope)
        assert "unavailable" in e.value.details["decision"]
    Path(env.root / "gone.toml").write_text("review_targets = []\n" + CONFIG)
    assert (
        send("Fixed the parser.") == []
    )  # an empty list is a setting; a missing file is not


@needs_correspond
def test_review_target_hold_is_logged_unshared_and_accepted_once(env):
    from correspond.errors import NeedsApproval
    from pubcheck.hold import approve, hold_key

    config = Path(os.environ["PUBCHECK_CONFIG"])
    config.write_text('review_targets = ["github:Some-Client/*"]\n' + config.read_text())
    _fake_gh_unshared(env)
    from correspond.model import ConversationRef, Draft

    asked = []
    check_ = make_before_send(
        hold=lambda v, **kw: (
            asked.append(kw)
            or file_hold(
                v,
                config={"hold_repo": "octo/_desk"},
                **{k: x for k, x in kw.items() if k != "config"},
            )
        )
    )
    ref = ConversationRef.parse("github:some-client/app#3")
    draft = Draft(text="Fixed the parser.", title=None, notify=(), native={})
    audience = type("A", (), {"scope": "public", "external": None})()
    with pytest.raises(NeedsApproval):
        check_(ref, draft, audience, operation="send", dry_run=False, message_id=None)
    assert asked[0]["unshared"] is True
    assert any(e.get("decision") == "owner-review" for e in env.events())
    v = check("Fixed the parser.", repo="some-client/app", shared=True, unattended=True)
    key = hold_key(v, "github:some-client/app#3")
    assert approve(key)
    check_(
        ref, draft, audience, operation="send", dry_run=False, message_id=None
    )  # passes
    with pytest.raises(NeedsApproval):  # used once
        check_(ref, draft, audience, operation="send", dry_run=False, message_id=None)


def test_a_private_repo_named_without_its_owner_is_a_private_ref(tmp_path, monkeypatch):
    """A distinctive bare name of a private repo counts; words, code names and public names do not."""
    (tmp_path / "words").write_text("word\ncrew\nmedia\nplayer\nsound\nlibrary\n")
    monkeypatch.setenv(d.DICTIONARY_ENV, str(tmp_path / "words"))
    d.dictionary_words.cache_clear()
    ctx = {
        "repo": "octo/dol",
        "private_slugs": [
            "octo/vaultkit",
            "octo/_ledgerapp",
            "octo/crew",
            "octo/papers-app",
            "octo/wording",
            "octo/media_player",
            "octo/sound_library",
        ],
        "public_slugs": ["other/papers-app", "octo/dol"],
    }
    assert cats("other users: vaultkit and ledgerapp", **ctx) == {"private-ref"}
    for text in [
        "the crew fixed it",
        "fix the wording",
        "see papers-app",
        "vaultkitten",
        "x.vaultkit.y",
        "domain: media_player",
        "def _ledgerapp(self):",
        "_sound_library = {}",
    ]:
        assert cats(text, **ctx) == set(), text
    assert cats("vaultkit", **ctx, audience="shared") == set()  # its readers may know it
    assert cats("vaultkit", **ctx, settings={"public_names": ["vaultkit"]}) == set()
    monkeypatch.setenv(d.DICTIONARY_ENV, str(tmp_path / "none"))
    d.dictionary_words.cache_clear()
    assert cats("other users: vaultkit", **ctx) == set()  # no dictionary: no bare names
    d.dictionary_words.cache_clear()


# ---- house targets: a private repository of the operator's own organisations ----

HOUSE_REPO = "acme/vault"
#: The operator's own organisations in these tests: acme, and octo (also ``private_owner``).
HOUSE_OWNERS = ("acme", "octo")
HOUSE_ANSWER = {
    "name_with_owner": HOUSE_REPO,
    "visibility": "PRIVATE",
    "in_organization": True,
    "outside_collaborators": 0,
}
#: A private repository of someone else (a client): never the house's to read.
CLIENT_SLUG = "clientco/merger"
#: The house's own private work: a shared audience is not shown it, a house audience may be.
HOUSE_TEXT = (
    f"compare {PRIVATE} and acme/ledger, rationale in octo/_vaultnotes, notes under "
    f"work/proj/x and {Path.home()}/x, see https://claude.ai/code/session_01ABCdef "
    "and see the private notes"
)
HOUSE_WORDS = "a private repository of the operator's own organisations"


def _house_cache(env):
    env.set_visibility("acme/ledger", True)
    env.set_visibility(CLIENT_SLUG, True)


def house_send(
    text,
    *,
    asked,
    owners=HOUSE_OWNERS,
    repo=HOUSE_REPO,
    scope="org",
    readers=(),
    classes=(),
    answer=HOUSE_ANSWER,
    head=None,
    readership=None,
    hold=None,
    dry_run=True,
    config=None,
):
    """Send ``text`` through ``before_send`` with ``house_owners`` set and a fake readership."""
    from correspond.model import ConversationRef, Draft

    config_file = Path(os.environ["PUBCHECK_CONFIG"])
    head = f"house_owners = {json.dumps(list(owners))}\n" if head is None else head
    config_file.write_text(head + CONFIG)

    def fake(slug, *, budget):
        asked.append(slug)
        return answer

    check_ = make_before_send(
        config=config,
        hold=hold or (lambda v, **kw: {"url": "x"}),
        readership=readership or fake,
    )
    audience = type(
        "A",
        (),
        {
            "scope": scope,
            "external": None,
            "readers": list(readers),
            "classes": list(classes),
        },
    )()
    return check_(
        ConversationRef.parse(f"github:{repo}#3"),
        Draft(text=text),
        audience,
        operation="send",
        dry_run=dry_run,
        message_id=None,
    )


@needs_correspond
def test_a_house_target_may_read_the_operators_own_private_work(env):
    _house_cache(env)
    asked = []
    assert house_send(HOUSE_TEXT, asked=asked) is None
    assert asked == [HOUSE_REPO]
    # owners compared in any (ASCII) case, entries stripped
    assert house_send(HOUSE_TEXT, asked=asked, owners=("ACME", "Octo")) is None
    assert house_send(HOUSE_TEXT, asked=asked, repo="Acme/vault") is None
    head = 'house_owners = [" acme ", "octo"]\n'
    assert house_send(HOUSE_TEXT, asked=asked, head=head) is None


@needs_correspond
def test_another_owners_private_repository_is_held_in_the_house(env):
    from correspond.errors import NeedsApproval

    _house_cache(env)
    for text, owners in [
        (f"the numbers are in {CLIENT_SLUG}", HOUSE_OWNERS),
        (f"compare {PRIVATE}", ("acme",)),  # octo is not a house owner here
        ("rationale in octo/_vaultnotes", ("acme",)),  # nor is private_owner
    ]:
        with pytest.raises(NeedsApproval) as e:
            house_send(text, asked=[], owners=owners)
        assert e.value.details["categories"] == "private-ref", text
        assert HOUSE_WORDS in str(e.value), text


@needs_correspond
def test_anything_short_of_a_house_target_is_checked_as_shared(env):
    from correspond.channels.github import (
        PENDING_INVITATION,
        UNLISTED_COLLABORATORS,
        UNLISTED_INVITATIONS,
    )
    from correspond.errors import NeedsApproval
    from correspond.model import ChannelIdentity

    _house_cache(env)
    invited = ChannelIdentity(
        channel="github", native_id="2", handle="ada", authority=PENDING_INVITATION
    )
    member = ChannelIdentity(channel="github", native_id="3", handle="bo")

    def boom(slug, *, budget):
        raise RuntimeError("the lookup broke")

    cases = {
        "no house_owners": dict(owners=()),
        "owner not listed": dict(owners=("other",)),
        "named scope": dict(scope="named", readers=[member, invited]),
        "an outside collaborator": dict(
            answer={**HOUSE_ANSWER, "outside_collaborators": 1}
        ),
        "internal": dict(answer={**HOUSE_ANSWER, "visibility": "INTERNAL"}),
        "not an organisation's": dict(answer={**HOUSE_ANSWER, "in_organization": False}),
        "transferred away": dict(
            answer={**HOUSE_ANSWER, "name_with_owner": "other/vault"}
        ),
        "lookup failed": dict(answer=None),
        "lookup raised": dict(readership=boom),
        "a pending invitation": dict(readers=[member, invited]),
        "unlisted collaborators": dict(classes=[UNLISTED_COLLABORATORS]),
        "unlisted invitations": dict(classes=[UNLISTED_INVITATIONS]),
    }
    for why, kw in cases.items():
        asked = []
        with pytest.raises(NeedsApproval) as e:
            house_send(HOUSE_TEXT, asked=asked, **kw)
        assert "a shared audience" in str(e.value), why
        assert "private-ref" in e.value.details["categories"], why
        assert len(asked) <= 2, why
        if why in (
            "no house_owners",
            "owner not listed",
            "named scope",
            "a pending invitation",
        ):
            assert asked == [], why  # nothing is asked when it cannot matter
    # a lookup that raised is no answer: a clean text still passes, as shared
    assert house_send("Fixed the parser.", asked=[], readership=boom) is None


@needs_correspond
def test_a_review_target_is_held_even_in_the_house(env):
    from correspond.errors import NeedsApproval

    asked = []
    head = 'house_owners = ["acme"]\nreview_targets = ["github:acme/*"]\n'
    with pytest.raises(NeedsApproval) as e:
        house_send("Fixed the parser.", asked=asked, head=head)
    assert "reads first" in str(e.value) and asked == []


@needs_correspond
def test_a_house_target_still_holds_credentials_and_mentions(env):
    from correspond.errors import NeedsApproval

    for text, category in [
        ("token " + TOKEN, "credential"),
        ("thanks @octocat", "mention"),
    ]:
        asked = []
        with pytest.raises(NeedsApproval) as e:
            house_send(text, asked=asked)
        assert e.value.details["categories"] == category, text
        assert HOUSE_WORDS in str(e.value)
        assert asked == [HOUSE_REPO]
    # a real send: the hold is filed, with a house verdict
    held = []
    with pytest.raises(NeedsApproval) as e:
        house_send(
            "token " + TOKEN,
            asked=[],
            dry_run=False,
            hold=lambda v, **kw: held.append((v, kw)) or {"url": "https://desk/5"},
        )
    assert (
        HOUSE_WORDS in str(e.value) and e.value.details["desk_item"] == "https://desk/5"
    )
    ((verdict, kw),) = held
    assert verdict.visibility == "house" and verdict.categories == ["credential"]
    assert kw["target"] == f"github:{HOUSE_REPO}#3"


@needs_correspond
def test_a_slow_lookup_leaves_the_check_its_full_budget(env):
    """A lookup that runs out of its time is not house; the shared check then has all of its own."""
    scanner = (
        env.root / "scanner.sh"
    )  # an external scanner: the check needs time to run it
    scanner.write_text("#!/bin/sh\ncat >/dev/null\necho '[]'\n")
    scanner.chmod(0o755)
    head = f'budget_seconds = 1.5\ncredential_scanner = "{scanner}"\nhouse_owners = ["acme"]\n'
    given, held = [], []

    def slow(slug, *, budget):
        given.append(budget.left(60))
        budget.run(["/bin/sleep", "5"])  # a slow gh, cut at the lookup's own budget
        return None

    out = house_send(
        "Fixed the parser.",
        asked=[],
        head=head,
        readership=slow,
        dry_run=False,
        hold=lambda v, **kw: held.append(v) or {"url": "x"},
    )
    assert out is None and held == []
    from pubcheck.correspond import HOUSE_LOOKUP_SECONDS

    assert given and given[0] <= min(1.5, HOUSE_LOOKUP_SECONDS)


@needs_correspond
def test_public_and_operator_alone_audiences_never_ask_the_readership(env):
    from correspond.errors import NeedsApproval

    asked = []
    assert house_send("Fixed the parser.", asked=asked, scope="operator") is None
    with pytest.raises(NeedsApproval):  # public: checked in full, as before
        house_send(HOUSE_TEXT, asked=asked, scope="public")
    assert asked == []


@needs_correspond
def test_house_owners_must_be_a_list_of_logins(env):
    from correspond.errors import NeedsApproval

    for head in (
        'house_owners = "acme"\n',
        'house_owners = ["acme/*"]\n',
        'house_owners = [""]\n',
    ):
        asked = []
        with pytest.raises(NeedsApproval) as e:
            house_send("Fixed the parser.", asked=asked, head=head)
        assert e.value.details["decision"] == "unavailable" and asked == [], head
        assert settings()["config_status"] == "invalid", head
    assert settings({"house_owners": [" acme "]})["house_owners"] == ("acme",)


def test_a_house_owner_is_an_ascii_login():
    from pubcheck.correspond import _house_owner

    class Ref:
        channel = "github"

        def __init__(self, id_):
            self.id = id_

    assert _house_owner(Ref("ACME/app#1"), ["acme"])
    assert not _house_owner(Ref("Korg/app#1"), ["korg"])  # a look-alike K
    assert not _house_owner(Ref("/app#1"), [""])  # no owner
    assert not _house_owner(Ref("-acme/app#1"), ["-acme"])


def test_check_house_runs_the_house_detectors(env, monkeypatch):
    monkeypatch.setenv(s.VOCAB_FILE_ENV, str(env.root / "missing.json"))  # not needed
    config = Path(os.environ["PUBCHECK_CONFIG"])
    config.write_text(f"house_owners = {json.dumps(list(HOUSE_OWNERS))}\n" + CONFIG)
    _house_cache(env)
    kw = dict(repo=HOUSE_REPO, unattended=True, log=False, house_owners=HOUSE_OWNERS)
    v = check(HOUSE_TEXT, shared=True, house=True, **kw)
    assert v.decision == "pass" and v.visibility == "house"
    # the owners travel with the call, never from the file: none given, none excused
    v = check(HOUSE_TEXT, house=True, **{**kw, "house_owners": ()})
    assert v.visibility == "house" and v.categories == ["private-ref"]
    v = check(f"see {CLIENT_SLUG}", house=True, **kw)
    assert v.categories == ["private-ref"] and "another owner's" in v.explain()
    v = check("token " + TOKEN, house=True, **kw)
    assert v.categories == ["credential"] and v.visibility == "house"
    assert "members of your own organisations" in v.explain()
    v = check("thanks @octocat", repo=HOUSE_REPO, shared=True, house=True, log=False)
    assert v.decision == "pass"  # attended: a chosen mention
    assert check("thanks @octocat", house=True, **kw).categories == ["mention"]
    assert d.HOUSE_DETECTORS == (d.private_ref, d.credential, d.scanner_credential)
    assert d.HOUSE_UNATTENDED_DETECTORS == d.HOUSE_DETECTORS + (d.mention,)
    with pytest.raises(ValueError):
        check("x", repo=HOUSE_REPO, public=True, house=True, log=False)
    # shared alone is unchanged: the house owners do not matter there
    v = check(HOUSE_TEXT, shared=True, **kw)
    assert v.visibility == "shared" and "private-ref" in v.categories


class _FakeBudget:
    """Answers ``run`` from a list, as :class:`pubcheck.base.Budget` would (``None``: no answer)."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def run(self, argv, **kw):
        self.calls.append(argv)
        return self.answers.pop(0) if self.answers else None

    def left(self, cap=8.0):
        return cap


def _gh_answer(stdout, code=0):
    return subprocess.CompletedProcess(["gh"], code, stdout, "")


def _graphql(**repo):
    base = {
        "nameWithOwner": HOUSE_REPO,
        "visibility": "PRIVATE",
        "isInOrganization": True,
        "collaborators": {"totalCount": 0},
    }
    return {"data": {"repository": {**base, **repo}}}


def test_repo_readership_parses_one_graphql_answer_and_fails_closed(monkeypatch):
    monkeypatch.setattr(s.shutil, "which", lambda name: "/bin/gh")

    def ask(*answers):
        b = _FakeBudget(*answers)
        return s.repo_readership(HOUSE_REPO, budget=b, pause=0), len(b.calls), b

    good = json.dumps(_graphql())
    answer, calls, b = ask(_gh_answer(good))
    assert answer == HOUSE_ANSWER and calls == 1
    argv = b.calls[0]
    assert argv[:3] == ["gh", "api", "graphql"]
    assert "o=acme" in argv and "n=vault" in argv
    assert any("nameWithOwner" in a and "affiliation:OUTSIDE" in a for a in argv)
    # a transfer: GitHub answers for the repository's new name, which is returned
    answer, _, _ = ask(_gh_answer(json.dumps(_graphql(nameWithOwner="other/vault"))))
    assert answer["name_with_owner"] == "other/vault"
    # no JSON (a transport failure): one more try
    assert ask(_gh_answer("not json"), _gh_answer(good))[:2] == (HOUSE_ANSWER, 2)
    assert ask(_gh_answer("not json"), _gh_answer("{"))[:2] == (None, 2)
    assert ask(_gh_answer("", 1), _gh_answer("", 1))[:2] == (None, 2)
    # final at once: out of time, GitHub's errors (exit 0 or not), a missing fact
    forbidden = _graphql(collaborators=None)
    forbidden["errors"] = [{"type": "FORBIDDEN", "message": "no access"}]
    for answers in [
        (None,),
        (_gh_answer(json.dumps({"errors": [{"message": "x"}], "data": None})),),
        (_gh_answer(json.dumps(forbidden), 1),),
        (_gh_answer(json.dumps(_graphql(collaborators=None))),),
        (_gh_answer(json.dumps(_graphql(nameWithOwner=None))),),
        (_gh_answer(json.dumps(_graphql()), 1),),
    ]:
        assert ask(*answers, _gh_answer(good))[:2] == (None, 1), answers
    # no gh: nothing asked
    monkeypatch.setattr(s.shutil, "which", lambda name: None)
    assert ask(_gh_answer(good))[:2] == (None, 0)


@needs_correspond
def test_the_owners_that_make_a_house_are_the_owners_the_detector_excuses(env):
    """``make_before_send(config=...)`` overrides decide both the house and what it excuses."""
    from correspond.errors import NeedsApproval

    _house_cache(env)
    # no house_owners in the file: the override alone makes the house and excuses acme
    over = {"house_owners": ["acme"]}
    assert house_send("see acme/ledger", asked=[], head="", config=over) is None
    # an override narrower than the file: octo, listed only in the file, is not excused
    head = f"house_owners = {json.dumps(list(HOUSE_OWNERS))}\n"
    with pytest.raises(NeedsApproval) as e:
        house_send(f"compare {PRIVATE}", asked=[], head=head, config=over)
    assert e.value.details["categories"] == "private-ref" and HOUSE_WORDS in str(e.value)


@needs_correspond
def test_the_lookup_budget_is_capped_whatever_the_check_budget(env):
    from pubcheck.correspond import HOUSE_LOOKUP_SECONDS

    given = []

    def records(slug, *, budget):
        given.append(budget.left(60))
        return HOUSE_ANSWER

    head = 'budget_seconds = 12\nhouse_owners = ["acme"]\n'
    assert house_send("Fixed.", asked=[], head=head, readership=records) is None
    assert given and given[0] <= HOUSE_LOOKUP_SECONDS < 12


SLUG_FOUND = [
    "the numbers are in clientco/merger.",
    "the numbers are in clientco/merger. Next",
    "clone clientco/merger.git",
    "https://github.com/clientco/merger.",
    "see clientco/merger, then",
    "(clientco/merger)",
    "Clientco/Merger",
]
SLUG_NOT_FOUND = [
    "clientco/merger-two",
    "clientco/merger.x",
    "clientco/merger.py",
    "clientco/merger.github",
    "clientco/merger_v2",
    "myclientco/merger",
]


@pytest.mark.parametrize("audience", ["shared", "house"])
@pytest.mark.parametrize("text", SLUG_FOUND + SLUG_NOT_FOUND)
def test_a_private_slug_is_found_in_every_form_it_ends(text, audience):
    ctx = {
        "repo": HOUSE_REPO,
        "audience": audience,
        "private_slugs": [CLIENT_SLUG],
        "house_owners": ["acme"],  # clientco is not a house owner
    }
    hits = d.private_ref(text, ctx)
    assert (hits == [("private-ref", CLIENT_SLUG)]) == (text in SLUG_FOUND), hits


# ---- shared audiences: whose names their readers may not see (#22) ----

#: A stand-in for ``acquaint disclosure --audience JSON --json`` with invented records: it
#: answers by the audience, as acquaint does, and logs each audience it was asked about.
FAKE_ACQUAINT = """#!{python}
import json, pathlib, sys
root = pathlib.Path({root!r})
mode = (root / "mode").read_text() if (root / "mode").exists() else ""
if sys.argv[1] == "resolve":
    with open(root / "resolved.txt", "a") as f:
        f.write(sys.argv[2] + "\\n")
    known = {{"github:octo": "people/me"}} if mode not in ("namesake", "at-login") else {{}}
    known |= {{"email:octo@example.org": "people/me"}} if mode == "at-login" else {{}}
    known |= {{"github:kestrel": "orgs/kestrel"}}
    if mode == "org-namesake":
        del known["github:kestrel"]
    if mode == "org-other":  # the login is another one's: kestrel is only alike
        known["github:kestrel"] = "orgs/mine"
    found = [{{"key": known[a]}} for a in [sys.argv[2].lower()] if a in known]
    if mode == "org-twice":
        found.append({{"key": "orgs/mine"}})
    answer = {{"ok": bool(found), "matches": found}}
    print(json.dumps(answer) if "--json" in sys.argv else "a sentence")
    sys.exit(0)
if sys.argv[1] == "who":  # ORG -f sealed_from --json
    answer = {{"ok": False, "key": sys.argv[2].replace("org:", "orgs/"), "field": sys.argv[4]}}
    if mode == "sealed-org":  # from an organisation nobody is linked to
        answer |= {{"ok": True, "value": ["org:gull"]}}
    if mode == "broken-org":
        answer["warnings"] = ["orgs/kestrel: identities.yaml: YAML did not parse"]
    if mode == "other-org":
        answer["key"] = "orgs/kestrel-two"
    print("" if mode == "no-who" else json.dumps(answer))
    sys.exit(0 if answer["ok"] else 1)
audience = json.loads(sys.argv[sys.argv.index("--audience") + 1])
with open(root / "asked.jsonl", "a") as f:
    f.write(json.dumps(audience) + "\\n")
if mode == "fail":
    sys.exit(3)
records = {{
    "person:ada": (["Ada Quill", "adaq"], "github:adaq", "email:ada@example.org"),
    "person:bram": (["Bram Osier", "bramo"], "github:bramo", "email:bram@example.org"),
    "org:kestrel": (["Kestrel Labs", "kestrel"], "github:kestrel"),
    "project:wren": (["Wren Project"],),
    "person:me": (["Octavia Twin", "octo"], "github:octo"),
}}
if mode == "namesake":  # the operator's own record is not withheld
    del records["person:me"]
    records["person:dov"] = (["Dov Larch", "octo"], "telegram:octo")
if mode == "twin-handle":
    records["person:dov"] = (["Dov Larch", "octo"], "telegram:octo")
if mode == "at-login":  # known by an address, the login recorded with its @
    records["person:me"] = (["Octavia Twin", "@octo", "octo@example.org"],)
if mode == "person-kestrel":
    records["person:kestrel"] = (["Kes Trellis", "kestrel"],)
if mode == "project-octo":
    records["project:octo"] = (["Octo"],)
listed = [r or {{}} for r in audience.get("readers", [])]
blank = [r for r in listed if not r.get("handle") and not r.get("native_id")]
readers = [
    r["channel"] + ":" + (r["handle"] or r["native_id"])
    for r in listed
    if r not in blank and r["is_self"] is not True
]
people, strangers = [], bool(blank) or audience.get("scope") not in ("named", "operator") or not readers
for reader in readers:
    known = [ref for ref, rec in records.items() if reader in rec[1:]]
    people += known
    strangers = strangers or not known
rows = []
for ref, (terms, *_) in records.items():
    sealed = ["bram"] if mode == "sealed" and ref == "person:ada" else []
    told = {{"person:ada": ["org:kestrel"]}} if mode == "told" else {{}}  # cleared for it
    if strangers or any(ref not in [p, *told.get(p, [])] for p in people):
        rows += [{{"term": t, "entity": ref, "sealed_from": sealed}} for t in terms]
scope = audience.get("scope")
unlisted = [r for r in readers if r != "github:octo" and not any(r in rec[1:] for rec in records.values())]
print(json.dumps({{
    "warnings": ["a reader without an address"] if blank else [],
    "audience": {{"scope": scope if scope in ("named", "group", "org", "operator") else "public"}},
    "people": {{p.split(":")[1]: {{}} for p in people}},
    "entities": {{}} if mode == "empty" else {{
        ref: {{
            "sealed_from": ["gil"] if mode == "sealed-elsewhere" and "ada" in ref else [],
            "label": "red" if mode == "red-org" else "amber",
        }}
        for ref in records
    }},
    "vocabulary": {{"empty": [], "no-term": [{{"name": "Bram Osier"}}], "strings": ["x"]}}.get(
        mode, rows
    ),
    "gaps": None if mode == "no-gaps" else {{
        "unreadable": ["people/cato/PROFILE.md: not YAML"] if mode == "unreadable" else [],
        "unresolved_seals": ["person:ada: a: nobody"] if mode == "bad-seal" else [],
        "unrecorded": unlisted,
        "ambiguous": ["github:adaq"] if mode == "ambiguous" else [],
        "not_a_person": ["github:adaq"] if mode == "not-a-person" else [],
    }},
}}))
"""


@pytest.fixture
def acquaint(env, monkeypatch):
    """The fake acquaint on ``PATH``: ``.asked()`` lists the audiences it was asked about."""
    monkeypatch.delenv(s.VOCAB_FILE_ENV)
    exe = env.bin / "acquaint"
    exe.write_text(FAKE_ACQUAINT.format(python=sys.executable, root=str(env.root)))
    exe.chmod(0o755)

    class A:
        @staticmethod
        def asked():
            f = env.root / "asked.jsonl"
            return [json.loads(x) for x in f.read_text().splitlines()]

        @staticmethod
        def resolved():
            f = env.root / "resolved.txt"
            return f.read_text().split() if f.exists() else []

        @staticmethod
        def mode(name):
            (env.root / "mode").write_text(name)

    return A


def _held_for(text, *, readers=(), scope="org", ref="github:heron/app", classes=(), **kw):
    """The categories ``before_send`` holds ``text`` for, or ``None`` when it passes.
    ``cc=`` and ``bcc=`` are the draft's; ``external=`` is the audience's.
    ``audience=`` gives the whole audience, such as one an adapter computed."""
    from correspond.errors import NeedsApproval
    from correspond.model import Audience, ConversationRef, Draft

    audience = kw.get("audience") or Audience(
        ref=ref,
        scope=scope,
        readers=tuple(readers),
        classes=tuple(classes),
        external=kw.get("external"),
    )
    draft = Draft(text=text, cc=kw.get("cc", ()), bcc=kw.get("bcc", ()))
    check_ = make_before_send(hold=lambda v, **kw: {"url": "x"})
    try:
        check_(ConversationRef.parse(ref), draft, audience, dry_run=True)
    except NeedsApproval as error:
        assert "Quill" not in str(error) + json.dumps(error.details)
        return error.details["categories"] or error.details["decision"]
    return None


def _gh(handle, **kw):
    from correspond.model import ChannelIdentity

    return ChannelIdentity(
        channel="github", native_id=f"id-{handle}", handle=handle, **kw
    )


def _mail(address):
    from correspond.model import ChannelIdentity

    return ChannelIdentity(channel="email", native_id=address, handle=address)


@needs_correspond
def test_a_name_that_belongs_to_another_client_is_held_from_the_readers(env, acquaint):
    readers = [_gh("octo"), _gh("adaq")]  # the operator, and client A's Ada
    for text in ("Bram Osier wants this too", "as we did for Kestrel Labs", "ask bramo"):
        assert _held_for(text, readers=readers) == "registry", text
    # their own names, and their own organisation's, are theirs to read
    assert _held_for("Hi Ada Quill, fixed.", readers=readers) is None
    both = [*readers, _gh("bramo")]
    assert _held_for("Ada Quill and Bram Osier: fixed.", readers=both) is None
    assert _held_for("Kestrel Labs: ok", readers=readers, ref="github:kestrel/x") is None


@needs_correspond
def test_the_operator_is_not_a_stranger_in_their_own_repository(env, acquaint):
    text = "Fixed, see octo/app. Octavia Twin"  # it is their post: their name is on it
    assert _held_for(text, readers=[_gh("Octo"), _gh("adaq")]) is None
    [asked] = acquaint.asked()
    assert [r["is_self"] for r in asked["readers"]] == [True, False]
    assert asked["scope"] == "org" and asked["ref"] == "github:heron/app"


@needs_correspond
def test_readers_nobody_could_list_are_strangers(env, acquaint):
    from correspond.channels.github import UNLISTED_COLLABORATORS, UNLISTED_INVITATIONS

    for classes in ([UNLISTED_COLLABORATORS], [UNLISTED_INVITATIONS]):
        for scope in ("org", "named"):
            text, kw = "Kestrel Labs", dict(readers=[_gh("adaq")], scope=scope)
            assert _held_for(text, classes=classes, **kw) == "registry"
            assert acquaint.asked()[-1]["scope"] == "public"
            # nor does an unlisted reader know that Ada is one
            assert _held_for("Hi Ada Quill", classes=classes, **kw) == "registry"
    # a named audience that is not complete, on a channel that does not list everyone
    from correspond.model import ChannelIdentity

    drive = ChannelIdentity(channel="gdrive", native_id="1", handle="ada@example.org")
    _held_for("x", readers=[drive], scope="named", classes=["the members of the group g"])
    assert acquaint.asked()[-1]["scope"] == "public"
    ref = "slack:C0123ABCD"
    assert _held_for("Octavia Twin", readers=[], scope="group", ref=ref) is None
    # a group's unlisted members are judged by acquaint, at the group's own clearance
    _held_for("x", readers=[], scope="group", ref=ref)
    assert acquaint.asked()[-1]["scope"] == "group"


@needs_correspond
def test_an_email_is_judged_by_its_addresses(env, acquaint):
    ada, bram = _mail("ada@example.org"), _mail("bram@example.org")
    kw = dict(scope="named", ref="email:ada@example.org")
    assert _held_for("Dear Ada Quill,", readers=[ada], **kw) is None
    assert acquaint.asked()[-1]["scope"] == "named"
    assert _held_for("Bram Osier says hi", readers=[ada], **kw) == "registry"
    assert _held_for("Bram Osier", readers=[ada, bram], cc=[bram.handle], **kw) is None
    # copied blind: Ada must not learn that Bram is there
    bcc = ("bram@example.org",)
    assert _held_for("Bram Osier", readers=[ada, bram], bcc=bcc, **kw) == "registry"


@needs_correspond
def test_an_invitation_not_accepted_yet_is_not_announced(env, acquaint):
    from correspond.channels.github import PENDING_INVITATION

    invited = [_gh("adaq"), _gh("bramo", authority=PENDING_INVITATION)]
    assert _held_for("Bram Osier will help", readers=invited) == "registry"


@needs_correspond
def test_a_reader_sealed_from_another_is_not_named(env, acquaint):
    readers = [_gh("adaq"), _gh("bramo")]
    assert _held_for("Ada Quill asked", readers=readers) is None
    for mode in ("sealed", "sealed-elsewhere"):  # from a reader, from one nobody matched
        acquaint.mode(mode)
        assert _held_for("Ada Quill asked", readers=readers) == "registry", mode


@needs_correspond
@pytest.mark.parametrize("mode", ["fail", "empty", "unreadable", "no-term", "strings"])
def test_no_answer_about_the_readers_holds_the_post(env, acquaint, mode):
    """Not even a fresh public vocabulary stands in: it lacks what is sealed from one reader."""
    budget = __import__("pubcheck.base").base.Budget(5)
    assert s.vocabulary(budget=budget)[1] is True  # cached now
    acquaint.mode(mode)
    assert _held_for("Fixed.", readers=[_gh("adaq")]) == "unavailable"


@needs_correspond
def test_an_address_that_may_be_a_mailing_list_is_read_by_strangers(env, acquaint):
    """The audience is the email adapter's own: it lists one reader and says who may be behind."""
    from correspond.channels.mail import Email
    from correspond.model import ConversationRef, Draft

    for to, want in (("ada@example.org", None), ("ada-team@example.org", "registry")):
        ref = ConversationRef.parse(f"email:{to}")
        audience = Email().audience(ref, draft=Draft(text="Hi Ada Quill"))
        got = _held_for("Hi Ada Quill", ref=ref.encoded, audience=audience)
        assert got == want, to


@needs_correspond
def test_an_internal_repository_is_read_by_the_whole_enterprise(env, acquaint):
    import inspect

    from correspond.channels import github

    from pubcheck.correspond import INTERNAL

    assert INTERNAL in inspect.getsource(github)  # the words are correspond's
    classes = [f"every member of every organisation in the enterprise {INTERNAL}"]
    assert _held_for("x", readers=[_gh("adaq")], classes=classes) is None
    assert acquaint.asked()[-1]["scope"] == "public"


@needs_correspond
def test_a_seal_that_names_nobody_withholds_the_reader_from_the_others(env, acquaint):
    acquaint.mode("bad-seal")
    readers = [_gh("adaq"), _gh("bramo")]
    assert _held_for("Ada Quill asked", readers=readers) == "registry"
    assert _held_for("Bram Osier asked", readers=readers) is None


@needs_correspond
def test_a_namesake_of_the_operator_is_not_the_operator(env, acquaint):
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("Octavia Twin asked", readers=readers) is None
    acquaint.mode("namesake")
    assert _held_for("Dov Larch asked", readers=readers) == "registry"
    assert _held_for("see octo/app", readers=readers) is None  # the login is on the post


@needs_correspond
@pytest.mark.parametrize("copies", ["cc", "bcc"])
def test_the_copies_of_an_earlier_draft_are_not_this_one_s(env, acquaint, copies):
    """correspond reuses a conversation's audience for a while, whatever the next draft's copies."""
    ada, bram = _mail("ada@example.org"), _mail("bram@example.org")
    kw = dict(scope="named", ref="email:ada@example.org")
    copied = {copies: ("Bram <bram@example.org>",)}
    # worked out before Bram was added: a stranger, and Ada's name is not theirs to read
    assert _held_for("Hi Ada Quill", readers=[ada], **kw) is None
    assert _held_for("Hi Ada Quill", readers=[ada], **copied, **kw) == "registry"
    # also when the audience, without Bram, was the operator's own domain: not checked at all
    own = dict(readers=[ada], external=False, **kw)
    assert _held_for("Kestrel Labs", **own) is None
    assert _held_for("Kestrel Labs", **own, **copied) == "registry"
    # worked out when Bram was copied, and he no longer is: Ada may not learn that he was
    assert _held_for("Bram Osier is in", readers=[ada, bram], **kw) == "registry"
    # and what she may read is not held on his account
    assert _held_for("Hi Ada Quill", readers=[ada, bram], **kw) is None
    assert [r["handle"] for r in acquaint.asked()[-1]["readers"]] == [ada.handle, "octo"]


@needs_correspond
def test_only_a_person_goes_by_the_operator_s_handle(env, acquaint):
    acquaint.mode("project-octo")
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("the Octo launch", readers=readers) == "registry"


def _own(env, *identities, owner="octo"):
    """Configure ``own_identities`` (and ``private_owner``)."""
    config = CONFIG.replace('"octo"', f'"{owner}"', 1)
    config += f"own_identities = {json.dumps(identities)}\n"
    (env.root / "config.toml").write_text(config)


def _own_organisations(env, *logins, **kw):
    _own(env, **kw)
    with open(env.root / "config.toml", "a") as f:
        f.write(f"own_organisations = {json.dumps(logins)}\n")


_KESTREL = "Kestrel Labs can host it"


@needs_correspond
def test_an_organisation_of_the_operator_s_own_is_named_once_declared(env, acquaint):
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for(_KESTREL, readers=readers) == "registry"
    for held in (dict(owner="kestrel"), dict(owner="octo")):
        _own(env, "github:kestrel", **held)  # an address of the operator is no such claim
        assert _held_for(_KESTREL, readers=readers) == "registry"
    _own_organisations(env, "Kestrel")
    assert _held_for(_KESTREL, readers=readers) is None
    assert _held_for("ask kestrel", readers=readers) is None  # its login, on its own
    ada = dict(scope="named", ref="email:ada@example.org")
    assert _held_for(_KESTREL, readers=[_mail("ada@example.org")], **ada) is None
    # nobody else's names pass with it, and nobody is asked about it in vain
    assert _held_for("Bram Osier of Kestrel Labs", readers=readers) == "registry"
    asked = len(acquaint.asked()), len(acquaint.resolved())
    assert _held_for("Fixed.", readers=readers) is None
    assert (len(acquaint.asked()), len(acquaint.resolved())) == (asked[0] + 1, asked[1])


@needs_correspond
@pytest.mark.parametrize(
    "mode",
    [
        *("sealed-org", "red-org", "broken-org", "other-org", "no-who"),
        *("org-namesake", "org-other", "org-twice", "person-kestrel", "unreadable"),
        *("ambiguous", "not-a-person"),
    ],
)
def test_a_declared_organisation_is_still_held_when(env, acquaint, mode):
    """acquaint does not say that it is theirs, that it knows the readers, and no seal."""
    from pubcheck import check

    acquaint.mode(mode)
    _own_organisations(env, "kestrel")
    text = "ask kestrel" if mode == "person-kestrel" else _KESTREL
    assert _held_for(text, readers=[_gh("octo"), _gh("adaq")]) == "registry"
    # nor does a post that somebody reads first go out without a word
    verdict = check(text, repo="heron/app", shared=True, audience=_LISTED, log=False)
    assert verdict.decision == "flag"


_ADA = {"channel": "github", "handle": "adaq", "native_id": "1", "is_self": False}
_LISTED = {
    "ref": "github:heron/app",
    "scope": "org",
    "readers": [_ADA],
    "readers_know_each_other": True,
}


@needs_correspond
def test_a_declared_organisation_is_held_from_strangers(env, acquaint):
    from correspond.channels.github import UNLISTED_COLLABORATORS
    from correspond.channels.mail import Email
    from correspond.model import ConversationRef, Draft

    from pubcheck import check

    _own_organisations(env, "kestrel")
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for(_KESTREL, readers=readers) is None
    team = ConversationRef.parse("email:ada-team@example.org")
    for held in (
        dict(readers=readers, classes=[UNLISTED_COLLABORATORS]),
        dict(readers=[*readers, _gh("newbie")]),  # listed, but nobody acquaint knows
        dict(readers=[]),
        dict(readers=readers, scope="public"),
        # a group's members are not listed, whoever is named
        dict(readers=readers, scope="group", ref="slack:T01/C02"),
        dict(readers=(), scope="group", ref="slack:T01/C02"),
        dict(readers=readers, scope="org", ref="gdrive:file"),
        dict(ref=team.encoded, audience=Email().audience(team, draft=Draft(text="x"))),
    ):
        assert _held_for(_KESTREL, **held) == "registry", held
    assert check(_KESTREL, repo="heron/app", public=True, log=False).decision == "flag"


def test_an_organisation_passes_on_a_whole_answer_only(env, acquaint, monkeypatch):
    rows = [{"term": term, "entity": "org:kestrel"} for term in ("Kestrel", "kestrel")]
    rows += [{"term": "Bram Osier", "entity": "person:bram"}]
    kw = dict(logins=["kestrel"], texts=[_KESTREL])

    def left():
        kept = s.without_own_organisations(rows, _LISTED, **kw, budget=Budget(20))
        return [row["entity"] for row in kept]

    assert left() == ["person:bram"]
    ask = s._disclosure
    monkeypatch.setattr(s, "_disclosure", lambda *a: (ask(*a)[0], False))
    assert left() == [row["entity"] for row in rows]


@pytest.mark.parametrize("other", ["orgs/heron", "orgs/a", "people/ada", "people/zoe"])
def test_an_address_of_two_records_is_nobody_s(env, acquaint, other):
    """Whichever of the two comes first."""

    class Answers:
        def run(self, argv, **_):
            matches = [{"key": "orgs/kestrel"}, {"key": other}][: self.n]
            out = json.dumps({"ok": True, "matches": matches})
            return subprocess.CompletedProcess(argv, 0, out, "")

    answers = Answers()
    for answers.n, owner in ((1, "org:kestrel"), (2, None)):
        assert s._record_of("github:kestrel", answers) == owner


@needs_correspond
@pytest.mark.parametrize(
    "odd",
    [
        *({"scope": scope} for scope in (None, "", "Public", "everyone", ["public"])),
        *({"defaulted": True}, {"readers": []}, {"readers_know_each_other": "yes"}),
        {"ref": None},
    ],
)
def test_an_audience_of_another_caller_must_say_who_reads(env, acquaint, odd):
    """What acquaint made of the scope counts, not the word itself."""
    from pubcheck import check

    _own_organisations(env, "kestrel")
    kw = dict(repo="heron/app", shared=True, log=False)
    assert check(_KESTREL, audience=_LISTED, **kw).decision == "pass"
    assert check(_KESTREL, audience={**_LISTED, **odd}, **kw).decision == "flag"


@needs_correspond
def test_another_repository_of_a_declared_organisation_is_held(env, acquaint):
    """Its name may be private, and an attended check does not look it up."""
    from pubcheck import check

    _own_organisations(env, "kestrel")
    text = "see kestrel/vault for it"
    assert _held_for(text, readers=[_gh("octo"), _gh("adaq")]) is not None
    kw = dict(repo="heron/app", shared=True, audience=_LISTED, log=False)
    assert check(text, **kw).decision == "flag"
    # the one it goes to can be named
    rows = [{"term": t, "entity": "org:kestrel"} for t in ("Kestrel Labs", "kestrel")]
    own = {**_LISTED, "ref": "github:kestrel/app"}
    left = []
    for text in ("Kestrel Labs: see kestrel/app#3", "Kestrel Labs: kestrel/app-vault"):
        told = dict(logins=["kestrel"], texts=[text], budget=Budget(20))
        left.append(s.without_own_organisations(rows, own, **told))
    assert left == [[], rows]


@pytest.mark.parametrize(
    "text",
    [
        *(
            "clients/kestrel/vault",
            "~/work/kestrel/vault/README.md",
            "/srv/kestrel/vault",
        ),
        *("C:\\work\\kestrel\\vault", "ssh://git@work/kestrel/vault.git"),
        *("https://deepwiki.com/Kestrel/vault", "https://kestrel.github.io/vault"),
        *("git@work:kestrel/vault.git", "compare/main...kestrel:vault:fix"),
        *(
            "`kestrel`/`vault`",
            "kestrel/**vault**",
            "kestrel%2Fvault",
            "kestrel&#47;vault",
        ),
        *("Kestrel/\nvault is down", "kestrel-clients/merger", "kes\u200btrel/vault"),
    ],
)
def test_no_form_of_a_repository_of_a_declared_organisation_passes(env, acquaint, text):
    rows = [{"term": t, "entity": "org:kestrel"} for t in ("Kestrel Labs", "kestrel")]
    told = dict(logins=["kestrel"], budget=Budget(20))
    kept = s.without_own_organisations(rows, _LISTED, texts=[text, _KESTREL], **told)
    assert kept == rows


def test_a_repository_under_its_other_login_is_held_too(env, acquaint):
    names = ("Kestrel Labs", "kestrel", "quillworks")  # the last one not declared
    rows = [{"term": t, "entity": "org:kestrel"} for t in names]
    told = dict(logins=["kestrel"], texts=["see quillworks/merger", _KESTREL])
    assert s.without_own_organisations(rows, _LISTED, budget=Budget(20), **told) == rows


def test_the_addresses_of_a_declared_organisation_are_still_withheld(env, acquaint):
    names = [{"term": t, "entity": "org:kestrel"} for t in ("Kestrel Labs", "kestrel")]
    ways = [
        {"term": t, "entity": "org:kestrel"}
        for t in ("ceo-private@home.example", "+33 6 12 34 56 78")
    ]
    told = dict(logins=["kestrel"], texts=[_KESTREL], budget=Budget(20))
    assert s.without_own_organisations(names + ways, _LISTED, **told) == ways


@needs_correspond
def test_a_declared_organisation_is_held_from_a_reader_without_an_address(env, acquaint):
    """An invitation sent by email has no login: acquaint only warns of such a reader."""
    from pubcheck import check

    _own_organisations(env, "kestrel")
    kw = dict(repo="heron/app", shared=True, log=False)
    assert check(_KESTREL, audience=_LISTED, **kw).decision == "pass"
    for nobody in (None, {}, {"channel": "github", "handle": None, "native_id": ""}):
        listed = {**_LISTED, "readers": [_ADA, nobody]}
        assert check(_KESTREL, audience=listed, **kw).decision == "flag", nobody


@needs_correspond
def test_the_time_of_the_private_lookup_is_not_spent_on_it(env, acquaint, monkeypatch):
    """That lookup lets a text pass when it has no time left; this one holds it."""
    import pubcheck.core as core

    _own_organisations(env, "kestrel")
    order = []
    for name in ("look_up_named", "without_own_organisations"):

        def seen(*args, name=name, real=getattr(core, name), **kw):
            order.append(name)
            return real(*args, **kw)

        monkeypatch.setattr(core, name, seen)
    assert _held_for(_KESTREL, readers=[_gh("octo"), _gh("adaq")]) is None
    assert order == ["look_up_named", "without_own_organisations"]
    rows = [{"term": "kestrel", "entity": "org:kestrel"}]
    told = dict(logins=["kestrel"], texts=["ask kestrel"], budget=Budget(0))
    assert s.without_own_organisations(rows, _LISTED, **told) == rows


@pytest.mark.parametrize("value", ['"kestrel"', '["github:kestrel"]', '["kes*"]', '[""]'])
def test_own_organisations_are_logins_or_the_config_is_invalid(env, value):
    (env.root / "config.toml").write_text(f"own_organisations = {value}\n")
    assert settings()["config_status"] == "invalid"
    assert settings()["own_organisations"] == ()


@needs_correspond
def test_the_operator_s_own_address_in_copy_is_not_a_stranger(env, acquaint):
    acquaint.mode("told")  # Ada may read about Kestrel Labs
    ada, me = _mail("ada@example.org"), _mail("Octo@example.org")
    kw = dict(scope="named", ref="email:ada@example.org", cc=[me.handle], external=True)
    text = "Kestrel Labs is in"
    assert _held_for(text, readers=[ada, me], **kw) == "registry"
    _own(env, "email:octo@example.org")
    assert _held_for(text, readers=[ada, me], **kw) is None
    # nor when the audience was worked out before the copy was added
    assert _held_for(text, readers=[ada], **kw) is None
    assert acquaint.asked()[-1]["scope"] == "named"
    # everybody else still counts, and what Ada may not read is still held
    assert _held_for("Bram Osier too", readers=[ada, me], **kw) == "registry"
    # an address of another channel is no email address
    _own(env, "email:octo@example.org", "signal:gil@example.org")
    for stranger in ("octo@example.com", "oct\u00f6@example.org", "gil@example.org"):
        other = {**kw, "cc": [me.handle, stranger]}
        assert _held_for(text, readers=[ada, me], **other) == "registry", stranger


@needs_correspond
def test_a_look_alike_letter_is_not_the_operator_s_address(env, acquaint):
    acquaint.mode("told")
    _own(env, "email:kit@example.org")
    kelvin = "\u212ait@example.org"  # str.lower() makes it kit@example.org
    kw = dict(scope="named", ref="email:ada@example.org", cc=[kelvin], external=True)
    readers = [_mail("ada@example.org")]
    assert _held_for("Kestrel Labs is in", readers=readers, **kw) == "registry"
    readers += [_mail(kelvin)]
    assert _held_for("Kestrel Labs is in", readers=readers, **kw) == "registry"


@needs_correspond
def test_all_the_operator_s_addresses_are_known_beside_a_marked_one(env, acquaint):
    from correspond.model import ChannelIdentity

    marked = ChannelIdentity(channel="slack", native_id="U9", handle="o", is_self=True)
    kw = dict(readers=[marked, _mail("ada@example.org")], scope="group")
    assert _held_for("Octavia Twin", ref="slack:C0123ABCD", **kw) is None
    assert {"channel": "github", "handle": "octo", "is_self": True} in acquaint.asked()[
        -1
    ]["readers"]


@needs_correspond
def test_the_operator_s_login_beside_an_organisation_s(env, acquaint):
    """``private_owner`` may be an organisation: the operator's own login is listed apart."""
    acquaint.mode("told")
    kw = dict(readers=[_gh("gil"), _gh("adaq")], scope="named")
    _own(env, owner="gil-org")
    assert _held_for("Kestrel Labs is in", **kw) == "registry"
    _own(env, "github:Gil", owner="gil-org")
    assert _held_for("Kestrel Labs is in", **kw) is None


@needs_correspond
def test_an_email_to_the_operator_alone_is_not_checked(env, acquaint):
    me, also = _mail("octo@example.org"), _mail("octo@example.com")
    kw = dict(scope="named", ref="email:octo@example.org", external=True)
    copied = dict(cc=[also.handle], **kw)
    assert _held_for("Bram Osier", readers=[me], **kw) == "registry"
    _own(env, "email:octo@example.org", "email:octo@example.com")
    assert _held_for("Bram Osier", readers=[me], **kw) is None
    assert _held_for("Bram Osier", readers=[me, also], **copied) is None
    # a copy to somebody the audience does not have yet
    late = dict(bcc=["ada@example.org"], **kw)
    assert _held_for("Bram Osier", readers=[me], **late) == "registry"


@needs_correspond
def test_a_handle_like_the_operator_s_elsewhere_is_not_the_operator(env, acquaint):
    from correspond.model import ChannelIdentity

    _own(env, "slack:U01", "email:octo@example.org")
    for channel, native_id, own in (
        ("slack", "U01", True),
        ("slack", "U02", False),
        ("slack", "u01", False),
        ("telegram", "U01", False),
    ):
        reader = ChannelIdentity(channel=channel, native_id=native_id, handle="U01")
        _held_for("x", readers=[reader], scope="group", ref=f"{channel}:C0123ABCD")
        assert acquaint.asked()[-1]["readers"][0]["is_self"] is own, (channel, native_id)


@needs_correspond
def test_an_own_identity_without_a_channel_holds_every_write(env):
    _own(env, "octo@example.org")
    assert settings()["own_identities"] == ()
    assert _held_for("Fixed.", readers=[_gh("adaq")]) == "unavailable"


@needs_correspond
@pytest.mark.parametrize("login", ["octo_acme", "octo-app[bot]"])
def test_an_enterprise_s_login_or_an_app_s_may_be_the_operator_s(env, login):
    _own(env, f"github:{login}")
    assert settings()["own_identities"] == (f"github:{login}",)
    assert settings()["config_status"] != "invalid"
    for wrong in ("octo_", "[bot]", "octo[bot]x", "octo[*]"):
        _own(env, f"github:{wrong}")
        assert settings()["config_status"] == "invalid"


@needs_correspond
def test_without_correspond_s_mail_every_address_may_be_a_list(monkeypatch):
    from pubcheck import correspond

    monkeypatch.setitem(sys.modules, "correspond.channels.mail", None)
    monkeypatch.delattr("correspond.channels.mail", raising=False)
    assert correspond._may_be_a_list("octo@example.org") is True


@needs_correspond
def test_whose_address_it_is_is_asked_only_when_the_text_says_a_name(env, acquaint):
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("Fixed, see octo/app.", readers=readers) is None
    assert acquaint.resolved() == []
    assert _held_for("Octavia Twin fixed it", readers=readers) is None
    assert acquaint.resolved() == ["github:octo"]


@needs_correspond
def test_the_operator_s_login_may_be_recorded_with_its_at_sign(env, acquaint):
    acquaint.mode("at-login")
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("Fixed, see octo/app", readers=readers) is None
    # the record is the operator's by any of their addresses
    assert _held_for("Octavia Twin fixed it", readers=readers) == "registry"
    _own(env, "github:octo", "email:octo@example.org")
    assert _held_for("Octavia Twin fixed it", readers=readers) is None


@needs_correspond
def test_a_project_named_like_the_login_is_not_named_by_a_repository(env, acquaint):
    acquaint.mode("project-octo")
    env.set_visibility("octo/dol", False)
    readers = [_gh("octo"), _gh("adaq")]
    text = "see octo/dol, octo/dol#3 and https://github.com/octo/dol/issues/3"
    assert _held_for(text, readers=readers) is None
    for text in (
        "the Octo launch",
        "Octo/Wren",
        "octo/2027 plan",
        "see octo/dol for octo",
        "the file is clients/octo/dol",
        "https://gitlab.com/octo/dol",
        "octo/dolphin",
        "octo/dol.xlsx",
        "Octo/Dol\u00e9ances de mars",  # an accent, as one character
        "Octo/Dole\u0301ances de mars",
        "Octo/Dol\u0301",  # and as two
        "github.com.example.org/octo/dol",
        "https://evilgithub.com/octo/dol",
        "clients/github.com/octo/dol",
        "norepo:octo/dol",
    ):
        assert _held_for(text, readers=readers) == "registry", text
    for text in (
        "github.com/octo/dol",
        "https://www.github.com/octo/dol/issues/3",
        "(www.github.com/octo/dol)",
        "ssh://git@github.com/octo/dol.git",
        "git@github.com:octo/dol.git",
        "repo:octo/dol is:open",
        "octo/dol.",
    ):
        assert _held_for(text, readers=readers) is None, text
    # another reader's login excuses nothing, on GitHub or elsewhere
    others = [_gh("adaq"), _gh("octo")]
    _own(env, owner="gil")
    assert _held_for("see octo/dol", readers=others) == "registry"
    _own(env, "signal:octo", owner="gil")
    assert _held_for("see octo/dol", readers=others) == "registry"


def test_only_the_operator_s_github_logins_own_repositories():
    readers = [
        {"channel": "github", "handle": "Octo", "is_self": True},
        {"channel": "github", "handle": "adaq", "is_self": False},
        {"channel": "telegram", "handle": "gil", "is_self": True},
    ]
    assert s.own_logins({"readers": readers}) == ["Octo"]
    cache = {"octo/app": False, "adaq/app": False, "gil/app": False}
    assert s.own_repositories({"readers": readers}, cache, None) == ["octo/app"]


@needs_correspond
def test_an_unattended_check_asks_whether_the_repository_exists(env, acquaint, github):
    acquaint.mode("project-octo")
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("see octo/open", readers=readers) is None
    assert _held_for("see octo/wren", readers=readers) == "registry"  # there is none


@needs_correspond
def test_an_own_address_that_may_be_a_list_is_still_checked(env, acquaint, monkeypatch):
    """Others may read it, whoever owns it, and whatever was worked out before."""
    from correspond.channels.mail import Email
    from correspond.model import ConversationRef, Draft

    team, me = "octo-team@example.org", "octo@example.org"
    _own(env, f"email:{me}", f"email:{team}")
    text = "Bram Osier"
    ref = ConversationRef.parse(f"email:{me}")

    def audience(*cc):
        return Email().audience(ref, draft=Draft(text=text, cc=cc))

    kw = dict(ref=f"email:{me}")
    assert _held_for(text, audience=audience(), **kw) is None
    assert _held_for(text, audience=audience(team), cc=[team], **kw) == "registry"
    # the audience of an earlier draft, without the copy
    assert _held_for(text, audience=audience(), cc=[team], **kw) == "registry"
    assert _held_for(text, audience=audience(), bcc=[team], **kw) == "registry"
    # correspond's own setting counts, and so does a failure to read it
    also = "octo@example.com"
    _own(env, f"email:{me}", f"email:{also}")
    assert _held_for(text, audience=audience(), cc=[also], **kw) is None
    monkeypatch.setattr("correspond.channels.mail.value", lambda *a: also)
    assert _held_for(text, audience=audience(), cc=[also], **kw) == "registry"
    monkeypatch.setattr("correspond.channels.mail.value", lambda *a: 1 / 0)
    stale = _mail(me)
    kw.update(readers=[stale], scope="named", cc=[also])
    assert _held_for(text, **kw) == "registry"


@needs_correspond
def test_the_operator_alone_is_alone_only_when_every_reader_is_listed(env, acquaint):
    from correspond.channels.github import UNLISTED_COLLABORATORS

    _own(env, "github:octo", "github:octo-too")
    kw = dict(readers=[_gh("octo"), _gh("octo-too")], scope="named")
    assert _held_for("Bram Osier", **kw) is None
    assert _held_for("Bram Osier", classes=[UNLISTED_COLLABORATORS], **kw) == "registry"


@needs_correspond
def test_the_operator_s_own_blind_copy_hides_nobody(env, acquaint):
    ada, bram, me = (_mail(f"{n}@example.org") for n in ("ada", "bram", "octo"))
    _own(env, "email:octo@example.org")
    kw = dict(scope="named", ref="email:ada@example.org", external=True)
    kw["readers"] = [ada, bram, me]
    text, own = "Hi Ada Quill and Bram Osier", ["Octo <Octo@example.org>"]
    assert _held_for(text, cc=[bram.handle], bcc=own, **kw) is None
    assert _held_for(text, bcc=[bram.handle, *own], **kw) == "registry"


@needs_correspond
def test_an_entry_that_is_a_name_elsewhere_lets_no_name_through(env, acquaint):
    """``slack:bramo`` is no id: it is nobody, not a reason to write "bramo" to Ada."""
    _own(env, "slack:bramo", "telegram:@bramo")
    assert _held_for("ask bramo", readers=[_gh("octo"), _gh("adaq")]) == "registry"


@needs_correspond
def test_a_name_in_the_title_is_whose_name_is_asked_about(env, acquaint):
    """The operator's name passes wherever it stands."""
    kw = dict(repo="heron/app", shared=True, unattended=True, log=False)
    audience = {
        "scope": "org",
        "complete": True,
        "readers_know_each_other": True,
        "readers": [
            {"channel": "github", "handle": "octo", "is_self": True},
            {"channel": "github", "handle": "adaq", "is_self": False},
        ],
    }
    for where in ({"title": "Octavia Twin"}, {"more": ["Octavia Twin"]}):
        assert check("Fixed.", audience=audience, **where, **kw).decision == "pass"


@needs_correspond
def test_a_namesake_of_the_operator_is_not_excused(env, acquaint):
    """Another record with the same handle is somebody else's."""
    acquaint.mode("twin-handle")
    readers = [_gh("octo"), _gh("adaq")]
    assert _held_for("Octavia Twin fixed it", readers=readers) is None
    assert _held_for("Dov Larch fixed it", readers=readers) == "registry"


def test_a_damaged_copy_of_the_vocabulary_is_no_copy(env, acquaint):
    """It is asked for again and written over, whatever is wrong with it."""
    kw = dict(repo=PUBLIC, unattended=True, log=False)
    cached = env.root / "cache" / "vocabulary.json"
    assert check("Fixed.", **kw).decision == "pass"
    now, rows = time.time(), json.loads(cached.read_text())["vocabulary"]
    whole = {"whole": True, "vocabulary": rows}
    for damaged in (
        {**whole, "checked_at": 10**400},
        {**whole, "checked_at": float("nan")},
        {**whole, "checked_at": now + 9999},
        {**whole, "checked_at": str(now)},
        {"checked_at": now, "whole": True, "vocabulary": ["Bram Osier"]},
        {"checked_at": now, "whole": True, "vocabulary": "Bram Osier"},
        [whole],
        None,
    ):
        cached.write_text(json.dumps(damaged))
        assert check("Fixed.", **kw).decision == "pass", damaged
        fresh = json.loads(cached.read_text())
        assert fresh["vocabulary"] == rows and now <= fresh["checked_at"] <= time.time()
        assert check("Bram Osier asked", **kw).decision == "flag"


@pytest.mark.parametrize("copy", [True, False])
def test_a_public_post_does_not_rest_on_a_record_nobody_could_read(env, acquaint, copy):
    """The names of a record that does not parse are a best effort: a whole copy serves, else nothing."""
    kw = dict(repo=PUBLIC, log=False)
    if copy:
        assert check("Fixed.", unattended=True, **kw).decision == "pass"
        cached = env.root / "cache" / "vocabulary.json"
        old = json.loads(cached.read_text())
        rows = [v for v in old["vocabulary"] if v["term"] != "Bram Osier"]
        assert old["whole"] is True
        old = {**old, "checked_at": time.time() - 2 * s.VOCAB_TTL, "vocabulary": rows}
        cached.write_text(json.dumps(old))
    acquaint.mode("unreadable")
    got = check("Fixed.", unattended=True, **kw)
    assert got.decision == ("pass" if copy else "unavailable")
    # what acquaint did give is looked for, with a copy or without
    for unattended in (True, False):
        verdict = check("Bram Osier asked", unattended=unattended, **kw)
        assert verdict.categories == ["registry"]
    if copy:
        assert json.loads(cached.read_text()) == old  # a partial answer is not kept


def test_an_audience_nobody_checked_for_unlisted_readers_is_public(env, acquaint):
    """correspond's own record, given to ``check`` as it is, must not fail open."""
    ada = {"channel": "github", "handle": "adaq", "native_id": "1", "is_self": False}
    kw = dict(repo="heron/app", shared=True, unattended=True, log=False)
    raw = {"ref": "github:heron/app", "scope": "named", "readers": [ada]}
    for text in ("Kestrel Labs", "Ada Quill"):
        assert check(text, audience=raw, **kw).categories == ["registry"], text
    checked = {**raw, "readers_know_each_other": True}
    assert check("Ada Quill", audience=checked, **kw).decision == "pass"


def test_a_hand_made_audience_fails_closed(env, acquaint):
    ada = {"channel": "github", "handle": "adaq", "native_id": "1", "is_self": False}
    good = {
        "ref": "github:heron/app",
        "scope": "named",
        "readers": [ada],
        "readers_know_each_other": True,
    }
    kw = dict(repo="heron/app", shared=True, unattended=True, log=False)
    assert check("Ada Quill", audience=good, **kw).decision == "pass"
    for worse in (
        {"readers": [], "complete": True},
        {"readers": None, "complete": True},
        {"defaulted": True},
        {
            "readers": [ada, {**ada, "handle": "bramo", "is_self": "false"}],
            "scope": "org",
        },
    ):
        verdict = check("Ada Quill, Kestrel Labs", audience={**good, **worse}, **kw)
        assert verdict.categories == ["registry"], worse


def test_an_unreadable_record_does_not_hide_the_others(env, acquaint):
    acquaint.mode("unreadable")
    ada = {"channel": "github", "handle": "adaq", "native_id": "1", "is_self": False}
    audience = {"scope": "named", "readers": [ada], "readers_know_each_other": True}
    kw = dict(repo="heron/app", shared=True, audience=audience, log=False)
    assert check("Kestrel Labs", **kw).categories == ["registry"]
    assert "could not be read" in check("Fixed.", unattended=True, **kw).reason


def test_a_shared_write_without_text_needs_no_registry(env, acquaint):
    acquaint.mode("fail")
    kw = dict(repo="heron/app", shared=True, unattended=True, log=False)
    assert check("", **kw).decision == "pass"
    assert check("Fixed.", **kw).decision == "unavailable"


# ---- private repositories this machine never looked up (#24) ----


@pytest.fixture
def github(env):
    """A ``gh`` that knows one private and one public repository beside the target's, and
        takes 20 seconds for any repository called ``slow``: ``.asked()`` lists the ones asked
    about, but for the private companion a flagged post is pointed to."""
    script = env.bin / "gh"
    script.write_text(f"""#!/bin/sh
[ "$1 $2" = "repo view" ] || exit 1
echo "$3" >> {env.root}/viewed
case "$3" in
  clientco/merger) echo true ;;
  clientco/quibblers) echo true ;;
  {PUBLIC}|octo/open|other/zorblatt) echo false ;;
  nobody/answers) echo "HTTP 401: Bad credentials" >&2; exit 1 ;;
  */slow) exec sleep 20 ;;
  *) echo "Could not resolve to a Repository" >&2; exit 1 ;;
esac
""")
    script.chmod(0o755)

    def asked():
        viewed = env.root / "viewed"
        lines = viewed.read_text().split() if viewed.exists() else []
        viewed.write_text("")
        return sorted(x for x in lines if "/_" not in x)

    return type("G", (), {"asked": staticmethod(asked)})


FOUND = [("private-ref", "clientco/merger")]


@pytest.mark.parametrize(
    "kw",
    [
        dict(repo=PUBLIC),
        dict(repo=PUBLIC, public=True),
        dict(repo="heron/app", shared=True),
        dict(repo=HOUSE_REPO, house=True, house_owners=("acme",)),
    ],
)
@pytest.mark.parametrize(
    "text",
    [
        "see clientco/merger#12",
        "in clientco/merger.",
        "https://github.com/clientco/merger/pull/3",
        "git@github.com:clientco/merger.git",
        "gh api repos/clientco/merger/issues",
    ],
)
def test_a_private_repository_never_looked_up_is_found(env, github, kw, text):
    target = (
        [PUBLIC] if kw == dict(repo=PUBLIC) else []
    )  # its visibility, asked each time
    kw = dict(unattended=True, log=False, **kw)
    assert check(text, **kw).findings == FOUND
    assert github.asked() == ["clientco/merger", *target]
    assert "clientco/merger" not in s.cached_visibility()  # other checks do not learn it


def test_only_an_unattended_check_looks_up_what_a_text_names(env, github):
    assert check("see clientco/merger#12", repo=PUBLIC, log=False).decision == "pass"
    assert github.asked() == []


def test_a_public_or_unknown_repository_is_not_a_finding(env, github):
    text = "octo/open and nobody/knows, either/or; src/main.py, 3/4"
    kw = dict(repo=PUBLIC, public=True, unattended=True, log=False)
    assert check(text, **kw).decision == "pass"
    assert github.asked() == ["either/or", "nobody/knows", "octo/open", "src/main.py"]
    assert check(text, **kw).decision == "pass"
    assert github.asked() == []  # a missing repository is remembered too


def test_a_house_does_not_look_up_its_own_repositories(env, github):
    kw = dict(repo=HOUSE_REPO, house=True, house_owners=("Acme",), unattended=True)
    assert check("acme/other#3", log=False, **kw).decision == "pass"
    assert github.asked() == []


def test_the_surest_repositories_are_asked_about_first(env, github):
    words = " ".join(f"word{i}/other{i}.txt x{i}/y{i}" for i in range(6))
    text = f"{words} and clientco/merger#12"
    verdict = check(text, repo=PUBLIC, unattended=True, log=False)
    assert verdict.findings == FOUND
    asked = ["clientco/merger", "x0/y0", "x1/y1", "x2/y2", "x3/y3"]
    assert [x for x in github.asked() if x != PUBLIC] == asked


def test_public_repositories_take_nobody_s_place(env, github):
    script = env.bin / "gh"
    script.write_text(script.read_text().replace("octo/open|", "octo/open|pub/*|"))
    listed = " ".join(f"git+https://github.com/pub/r{i}" for i in range(7))
    text = f"{listed} and clientco/merger"
    assert check(text, log=False, **UNATTENDED).findings == FOUND
    assert len(github.asked()) == 8
    # but there is an end to it, and what is no repository does take a place
    many = " ".join(f"https://github.com/pub/m{i}" for i in range(40))
    check(many, log=False, **UNATTENDED)
    assert len(github.asked()) == s.NAMED_LOOKUPS * s.NAMED_ROUNDS
    check(" ".join(f"x{i}/y{i}" for i in range(9)), log=False, **UNATTENDED)
    assert len(github.asked()) == s.NAMED_LOOKUPS


def test_what_there_was_no_time_to_ask_is_counted(env, github):
    script = env.bin / "gh"
    script.write_text(script.read_text().replace("octo/open|", "octo/open|pub/*|"))
    text = "pub/a#1 pub/b#1 pub/c#1 pub/d#1 o/slow#1 x1/y1 x2/y2 clientco/merger"
    found = s.look_up_named([text], {}, budget=s.Budget(9), seconds=1.0)
    assert found == ([], 4)  # the slow one, and the three that no time was left for


def test_a_slow_answer_costs_its_share_and_holds_nothing(env, github, monkeypatch):
    monkeypatch.setattr(
        s.look_up_named,
        "__kwdefaults__",
        {**s.look_up_named.__kwdefaults__, "seconds": 1.0},
    )
    started = time.monotonic()
    names = " ".join(f"o{i}/slow" for i in range(4))
    verdict = check(f"{names} clientco/merger", repo=PUBLIC, unattended=True)
    assert verdict.findings == FOUND
    assert time.monotonic() - started < 4  # all at once, not one after the other
    slow = [e for e in env.events() if e.get("event") == "slow_check"]
    assert [row[2] for row in slow[-1]["lookups"]].count("timeout") == 4
    assert "slow" not in json.dumps(slow[-1]["lookups"])  # never which repositories
    assert check("o0/slow", repo=PUBLIC, unattended=True, log=False).decision == "pass"


UNATTENDED = dict(repo=PUBLIC, public=True, unattended=True)


def test_a_public_repository_a_text_names_does_not_free_a_private_name(env, github):
    env.set_visibility("octo/zorblatt", True)
    held = [("private-ref", "zorblatt")]
    for text in ("as in zorblatt, unlike other/zorblatt", "as in zorblatt"):
        assert check(text, log=False, **UNATTENDED).findings == held
    assert github.asked() == ["other/zorblatt"]
    assert "other/zorblatt" not in s.cached_visibility()


@pytest.mark.parametrize(
    "text",
    [
        "clientco/merger#12",
        "clientco/merger/issues/12",
        "https://github.com/clientco/merger",
        "github.com/clientco/merger.git",
        "https://user:pw@github.com/clientco/merger/tree/main/src",
        "ssh://git@github.com:22/clientco/merger.git",
        "git@github.com:clientco/merger.git",
        "https://api.github.com/repos/clientco/merger/pulls",
        "https://raw.githubusercontent.com/clientco/merger/main/a.py",
        "https://github.dev/clientco/merger",
        "ghcr.io/clientco/merger:latest",
        "git@github.com-work:clientco/merger.git",
        "ssh://git@ssh.github.com:443/clientco/merger.git",
        "https://maven.pkg.github.com/clientco/merger",
        "https://pkg.go.dev/github.com/clientco/merger",
        "https://web.archive.org/web/2020/https://github.com/clientco/merger",
        "https://img.shields.io/github/v/release/clientco/merger",
        "https://img.shields.io/github/commit-activity/m/clientco/merger",
        "gh api /repos/clientco/merger/issues",
        "GET repos/clientco/merger",
        "https://codecov.io/gh/clientco/merger/branch/main",
        "https://colab.research.google.com/github/clientco/merger/blob/main/a.ipynb",
        "https://img.shields.io/github/license/clientco/merger",
        "https://img.shields.io/github/actions/workflow/status/clientco/merger/ci.yml",
    ],
)
def test_what_surely_names_a_repository_comes_before_any_other(env, text):
    others = "o1/p1 @scope/pkg@7.1 actions/checkout@v4 src/a.py#L1 src/b.py#3 word/miles"
    assert named_slugs([f"{others} {text}"])[0] == "clientco/merger"


@pytest.mark.parametrize(
    "text",
    [
        "clientco/merger",
        "(clientco/merger).",
        "_clientco/merger_",
        "**clientco/merger**",
        "~~clientco/merger~~",
        "repo:clientco/merger",
        "--repo=clientco/merger",
        "clientco/merger@v4",
        "clientco/merger/src/main.py",
        "$PP/clientco/merger",
        "./clientco/merger/x",
    ],
)
def test_a_plain_name_comes_before_files_scopes_directories_and_words(env, text):
    others = "@scope/pkg@7.1 src/a.py#L1 x/a.toml feat/login word/miles CI/CD async/await"
    names = named_slugs([f"{others} {text}"])
    assert names[:4] == ["clientco/merger", "word/miles", "CI/CD", "async/await"]
    assert len(names) == 8


def test_an_account_an_enterprise_manages_and_a_known_owner(env):
    assert named_slugs(["mona_corp/vault"]) == ["mona_corp/vault"]
    text = "o1/p1 acme/b/c src/x"
    assert named_slugs([text], owners=["Src"]) == ["src/x", "o1/p1", "acme/b"]
    assert named_slugs(["acme/b/c o1/p1"]) == ["o1/p1", "acme/b"]


@pytest.mark.parametrize(
    "text",
    [
        "https://github.com/user-attachments/assets/1",
        "https://github.com/orgs/acme/people",
        "https://github.com/advisories/GHSA-aaaa-bbbb-cccc",
        "https://docs.github.com/en/rest",
        "https://gist.github.com/ada/123abc",
        "https://api.github.com/users/ada",
        "https://example.org/a/b",
        "12/22 and 3/4, ../.. and /",
    ],
)
def test_an_address_that_is_no_repository_is_not_offered(env, text):
    assert named_slugs([text]) == []


def test_neither_the_target_nor_a_credential_is_asked_about(env, github):
    token = "ghp_" + "a1B2" * 9
    verdict = check(f"{PUBLIC}#3 and admin/{token}", log=False, **UNATTENDED)
    assert "credential" in verdict.categories
    assert github.asked() == []
    new = {**UNATTENDED, "repo": "acme/new"}  # nor when this machine does not know it
    assert check("In Acme/New#3", log=False, **new).decision == "pass"
    assert github.asked() == []
    assert check_texts({"a.txt": ["acme/new#3"]}, repo="acme/new") == []
    assert github.asked() == ["acme/new"]  # its own visibility, once


def test_a_question_without_an_answer_is_counted_and_asked_again(env, github):
    for _ in range(2):
        assert check("nobody/answers#1", **UNATTENDED).decision == "pass"
        assert github.asked() == ["nobody/answers"]
    gaps = [e for e in env.events() if e.get("event") == "named_lookup_gap"]
    assert [e["unanswered"] for e in gaps] == [1, 1]
    assert "nobody" not in json.dumps(gaps)


def test_a_missing_repository_is_asked_about_again_after_an_hour(env, github):
    check("nobody/knows#1", log=False, **UNATTENDED)
    file = s.cache_dir() / "companions.json"
    for age, asked in ((1800, []), (3700, ["nobody/knows"])):
        github.asked()
        known = json.loads(file.read_text())
        known["nobody/knows"]["checked_at"] = time.time() - age
        file.write_text(json.dumps(known))
        check("nobody/knows#1", log=False, **UNATTENDED)
        assert github.asked() == asked


@pytest.mark.parametrize("when", [None, "yesterday", True, [1]])
def test_an_odd_cache_entry_is_no_answer(env, github, when):
    file = s.cache_dir() / "companions.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"o/r": {"exists": False, "checked_at": when}}))
    assert check("Fixed.", log=False, **UNATTENDED).decision == "pass"
    assert check("o/r#1", log=False, **UNATTENDED).decision == "pass"
    assert github.asked() == ["o/r"]


def test_the_lookups_leave_the_scanner_its_time(env, github):
    budget = s.Budget(d.SCANNER_TIMEOUT + 1)
    started = time.monotonic()
    left = s.look_up_named(["o/slow#1"], {}, budget=budget, reserve=d.SCANNER_TIMEOUT)
    assert left == ([], 1)
    assert time.monotonic() - started < 2.5
    assert budget.left(60) > d.SCANNER_TIMEOUT - 1.5
    (env.root / "config.toml").write_text(CONFIG + '\ncredential_scanner = "scan"\n')
    seen = []
    kw = dict(detectors=[lambda text, ctx: seen.append(ctx["budget"].left(60)) or []])
    check("o/slow#1", budget=d.SCANNER_TIMEOUT + 1, log=False, **kw, **UNATTENDED)
    assert seen[0] > d.SCANNER_TIMEOUT - 1.5


def test_a_change_is_looked_up_once_and_not_file_by_file(env, github, monkeypatch):
    texts = {f"dir{i}/file{i}.txt": [f"o{i}/p{i}", "octo/open"] for i in range(6)}
    texts["last.txt"] = ["see clientco/merger#3"]
    # nothing can be written: the answers reach the checks all the same
    monkeypatch.setattr(s, "write_private", lambda *a, **kw: None)
    found = check_texts(texts, repo=PUBLIC)
    assert [(f.where, f.categories) for f in found] == [("last.txt", ["private-ref"])]
    names = ["clientco/merger", *(f"o{i}/p{i}" for i in range(6)), "octo/open"]
    assert github.asked() == sorted([*names, PUBLIC])
    check_texts(texts, repo=PUBLIC, attended=True)
    assert github.asked() == []
    house = dict(repo=HOUSE_REPO, house=True, house_owners=["octo", "clientco"])
    assert check_texts(texts, **house) == []
    assert github.asked() == sorted(f"o{i}/p{i}" for i in range(6))


def test_a_change_to_a_private_repository_looks_nothing_up(env, github, monkeypatch):
    monkeypatch.setattr("pubcheck.diff.gh_repo_view", lambda *a, **kw: True)
    assert check_texts({"a.txt": ["see clientco/merger#3"]}, repo="acme/new") == []
    assert github.asked() == []


def test_a_change_has_its_own_limits(env, github, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        "pubcheck.diff.look_up_named", lambda *a, **kw: seen.update(kw) or ([], 2)
    )
    assert check_texts({"a.txt": ["Fixed."]}, repo=PUBLIC, log=True) == []
    assert (seen["limit"], seen["seconds"], seen["owners"]) == (20, 8.0, ["octo"])
    gaps = [e for e in env.events() if e.get("event") == "named_lookup_gap"]
    assert [(e["surface"], e["unanswered"]) for e in gaps] == [("diff", 2)]


DAMAGED = {
    "huge": '{"slug": "o/r", "is_private": true, "checked_at": 1' + "0" * 400 + "}",
    "nan": '{"slug": "o/r", "is_private": true, "checked_at": NaN}',
    "deep": "[" * 100_000,
    "list": "[1]",
    "text": '"o/r"',
    "number slug": '{"slug": 3, "is_private": true, "checked_at": 1}',
    "number remote": '{"remote": 3, "is_private": true, "checked_at": 1}',
    "bytes": "\udcff",
    "true": '{"slug": "o/r", "is_private": true, "checked_at": true}',
}


@pytest.mark.parametrize("kind", DAMAGED)
def test_a_damaged_file_in_the_visibility_cache_is_passed_over(env, github, kind):
    text = DAMAGED[kind].replace('"checked_at": 1}', f'"checked_at": {time.time()}}}')
    (env.root / "vis" / "odd.json").write_bytes(text.encode(errors="surrogateescape"))
    env.set_visibility("acme/vault", True)
    known = s.cached_visibility()
    assert known["acme/vault"] is True and "o/r" not in known
    assert check("Fixed.", log=False, **UNATTENDED).decision == "pass"
    assert check("see acme/vault#1", log=False, **UNATTENDED).decision != "pass"


def test_a_lookup_that_fails_is_reported_by_each_check(env, github, monkeypatch):
    def fails():
        raise OSError("no such disk")

    for module in ("diff", "core"):
        monkeypatch.setattr(f"pubcheck.{module}.cached_visibility", fails)
    found = check_texts({"a.txt": ["Fixed."], "b.txt": ["Done."]}, repo=PUBLIC)
    assert [(f.where, f.decision) for f in found] == [
        ("a.txt", "unavailable"),
        ("b.txt", "unavailable"),
    ]


def test_what_a_text_names_changes_no_other_check(env, github):
    assert check("clientco/merger#1", log=False, **UNATTENDED).findings == FOUND
    # not a later post to it, once opened: a cached "private" would let that pass unread
    script = env.bin / "gh"
    opened = "clientco/merger) echo false"
    script.write_text(script.read_text().replace("clientco/merger) echo true", opened))
    later = check("As the operator stated.", repo="clientco/merger", log=False)
    assert later.decision == "flag"
    # nor one that uses its bare name, nor does this text's own use of it count
    both = check("quibblers, as in clientco/quibblers", log=False, **UNATTENDED)
    assert both.findings == [("private-ref", "clientco/quibblers")]
    assert check("The quibblers.", log=False, **UNATTENDED).decision == "pass"


def test_a_private_repository_is_asked_about_each_time(env, github):
    text = "Announcing clientco/merger."
    assert check(text, log=False, **UNATTENDED).findings == FOUND
    script = env.bin / "gh"
    answers = script.read_text()
    script.write_text(
        answers.replace("clientco/merger) echo true", "clientco/merger) exit 1")
    )
    assert (
        check(text, log=False, **UNATTENDED).findings == FOUND
    )  # no answer: as last known
    script.write_text(
        answers.replace("clientco/merger) echo true", "clientco/merger) echo false")
    )
    assert check(text, log=False, **UNATTENDED).decision == "pass"  # it was opened
    github.asked()
    assert check(text, log=False, **UNATTENDED).decision == "pass"
    assert github.asked() == []


def test_nothing_of_a_key_or_a_checksum_leaves(env, github):
    head = "-----BEGIN RSA " + "PRIVATE KEY" + "-----"  # in pieces: it is made up
    key = f"{head}\n" + "miia/cdefgh\n" * 3
    assert check(key, log=False, **UNATTENDED).decision == "flag"
    secret = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    lock = '"integrity": "sha512-abc1/def+ghi/jkl/mnoP+qr/st=="'
    check(f"key = {secret}\n{lock}\nab/{'c1' * 25}", log=False, **UNATTENDED)
    assert github.asked() == []


@pytest.mark.parametrize(
    "text",
    ["sha512-abc/def", "abc/def==", "ab+cd/ef", "cd/ef+gh", "wJalrXUtnFEMI/K7MDENG"],
)
def test_a_piece_of_encoded_text_is_not_offered(env, text):
    assert named_slugs([text, f'"{text}"', f"x={text}"]) == []


@pytest.mark.parametrize("known", ["private_owner", "cache"])
def test_an_owner_already_known_goes_first(env, github, known):
    owner = "octo" if known == "private_owner" else "corp"
    for file in (env.root / "vis").iterdir():
        file.write_text("{}")
    if known == "cache":
        env.set_visibility("corp/site", False)
    text = " ".join(f"o{i}/p{i}" for i in range(6)) + f" {owner}/other/x.py"
    check(text, log=False, **UNATTENDED)
    assert f"{owner}/other" in github.asked()


def test_what_a_named_lookup_may_take_by_default():
    defaults = s.look_up_named.__kwdefaults__
    assert (defaults["limit"], defaults["seconds"]) == (5, 4.0)


def test_an_answer_is_remembered_a_day(env, github):
    check("octo/open#1", log=False, **UNATTENDED)
    file = s.cache_dir() / "companions.json"
    for hours, asked in ((23, []), (25, ["octo/open"])):
        github.asked()
        known = json.loads(file.read_text())
        known["octo/open"]["checked_at"] = time.time() - hours * 3600
        file.write_text(json.dumps(known))
        check("octo/open#1", log=False, **UNATTENDED)
        assert github.asked() == asked


@pytest.mark.parametrize(
    "piece",
    ["a/", "$/", "a/b ", "@", "_/", "x.y/", "//", "gh/"]
    + ["://", "://a:", "://a.b", "a@", "password:", "password: x"],
)
def test_a_long_odd_text_is_read_quickly(env, piece):
    started = time.monotonic()
    named_slugs([piece * (70_000 // len(piece))])
    assert time.monotonic() - started < 1


# ---- forms the lookup missed, and edge cases (#30) ----


@pytest.mark.parametrize(
    "text, name",
    [
        (
            "https://github.com/clientco/merger-api-v2-2026Q1/pull/3",
            "clientco/merger-api-v2-2026Q1",
        ),
        ("in acme/ISO27001-SOC2-GDPR.", "acme/ISO27001-SOC2-GDPR"),
        ("https://github.com/x1/aB3dE5gH7jK9mN1p", "x1/aB3dE5gH7jK9mN1p"),
        ("gh api repos/x1/aB3dE5gH7jK9mN1p/pulls", "x1/aB3dE5gH7jK9mN1p"),
        ("x1/aB3dE5gH7jK9mN1p#12", "x1/aB3dE5gH7jK9mN1p"),
        ("x1/aB3dE5gH7jK9mN1p/issues/12", "x1/aB3dE5gH7jK9mN1p"),
        ("clientco/merger/src/Api2Client/testV2B3.py", "clientco/merger"),
        (f"clientco/merger@{'3f2a9c1d' * 5}", "clientco/merger"),
        (f"clientco/merger/tree/{'3f2a9c1d' * 5}/src", "clientco/merger"),
        ("git+https://github.com/clientco/merger", "clientco/merger"),
        ("pip install git+https://github.com/clientco/merger@v1", "clientco/merger"),
        ("git+ssh://git@github.com/clientco/merger.git#egg=x", "clientco/merger"),
        ("https://github.com/clientco/merger==", "clientco/merger"),
        ("clientco/merger==1.0", "clientco/merger"),
        ("_see clientco/merger_", "clientco/merger"),
        ("~~see clientco/merger~~", "clientco/merger"),
    ],
)
def test_a_form_the_lookup_missed_is_offered(env, text, name):
    assert named_slugs([text])[0] == name


def test_the_versions_of_a_browser_come_last(env):
    agent = "Mozilla/5.0 AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    assert named_slugs([f"{agent} src/a.py clientco/merger"])[0] == "clientco/merger"
    assert named_slugs(["src/a.py clientco/2.0"])[0] == "clientco/2.0"


@pytest.mark.parametrize(
    "form", ["_see o{0}/p{0}_", "o{0}/__p__", "o{0}/p{0}==1", "o{0}/p{0}~"]
)
def test_the_new_forms_take_no_other_name_s_place(env, form):
    text = " ".join(form.format(i) for i in range(4))
    assert "clientco/merger" in named_slugs([f"{text} clientco/merger"])[:5]


def test_a_name_that_ends_with_an_underscore_is_offered_too(env):
    assert named_slugs(["see clientco/merger_"]) == [
        "clientco/merger",
        "clientco/merger_",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "_clientco/merger_",
        "__clientco/merger__",
        "_see clientco/merger_",
        "_in clientco/merger._",
        "_https://github.com/clientco/merger.git_",
        "_see https://github.com/clientco/merger.git_",
        "_clientco/merger#12_",
        "~~see clientco/merger~~",
        "git+https://github.com/clientco/merger",
        "clientco/merger==1.0",
    ],
)
def test_a_private_repository_in_a_missed_form_is_held(env, github, text):
    assert check(text, log=False, **UNATTENDED).findings == FOUND


def test_a_private_companion_in_emphasis_is_held(env):
    for text in ("_octo/_notes_", "__see octo/_notes__", "octo/_notes"):
        assert check(text, repo=PUBLIC, public=True, log=False).decision == "flag"


def test_a_longer_name_is_not_the_private_one(env, github):
    env.set_visibility("clientco/merger", True)
    for text in (
        "clientco/merger_x",
        "clientco/merger-x",
        "clientco/merger.git_x",
        "x-clientco/merger",
    ):
        assert check(text, repo=PUBLIC, public=True, log=False).decision == "pass"


PASSWORDS = [
    "postgres://ada:s3cr/etPass@db.example.org/app",
    "postgres://ada:1234/etPass@db.example.org:5432/app",
    "postgres://ada:s3!cr/et+Pa/ss@localhost/app",
    "postgres://ada:s3cr/etPass@localhost:5432/app",
    "redis://:s3cr/etPass@cache:6379/0",
    "mysql://ada:s3cr/et",
    "https://ada@git.example.org/etc/pass",
    "password: s3cr/etPass",
    "DB_PASSWORD=s3cr/etPass",
    '{"password": "s3cr/etPass"}',
    "**Password:** `s3cr/etPass`",
    "passphrase = s3cr/etPass",
    "DB_PASS=s3cr/etPass",
    "password1: s3cr/etPass",
    "PASSWORD_DB=s3cr/etPass",
    "password := s3cr/etPass",
    "'password' => 's3 cr/etPass'",
    "tool --password s3cr/etPass",
    "password: s3cr/etPass|",
    "password: s3cr/etPass#1r3",
    "postgres://ada:1234/etPass?x=s3/cr@db/app",
    "http://ada:1234/etPass@db/app",
    "http://ada:123456/etPass?x=s3/cr@db/app",
    "http://ada:portal/etPass@db/app",
    "http://ada:1234/etPass?x=s3/cr@db/app",
    "http://ada:1234/etPass?x=s3/cr@db.example.org",
    "http://web:8080/login?dsn=ada:s3cr/etPass@db/app",
    "https://example.org:PORT/cb?dsn=ada:s3cr/etPass@db/app",
    "postgres://ada:PORT/etPass@db/app",
    "https://git@corp:s3cr/etPass@db/app",
    "https://git@corp:s3cr/etPass",
    "postgres://git@corp:s3cr/etPass@db/app",
    "ssh://git@corp:s3cr/etPass@db/app",
    "ssh://git@corp:s3cr/etPass@db",
    *(
        f"http://web:8080/login?dsn=ada:s3cr/etPass@{host}/app"
        for host in ("$DB_HOST", "${DB_HOST}", "{host}", "<host>", "[::1]")
    ),
    "https://example.org:PORT/cb?dsn=ada:s3cr/etPass@$DB_HOST/app",
    "http://ada:1234/x?y=s3cr/etPass@$DB_HOST/app",
    "http://web:8080/login?dsn=ada:s3cr/etPass@db",
    "http://web:8080/login?dsn=ada:s3cr/etPass@db?ssl=1",
    "http://web:8080/login?dsn=ada:s3cr/etPass@db&next=1",
    "http://web:8080/login?dsn=ada:s3cr/et@Pass@db",
]


@pytest.mark.parametrize("text", PASSWORDS)
def test_nothing_of_a_password_leaves(env, github, text):
    assert named_slugs([text]) == []
    # and the repository beside it is still found
    verdict = check(f"{text} , clientco/merger", log=False, **UNATTENDED)
    assert ("private-ref", "clientco/merger") in verdict.findings
    assert github.asked() == ["clientco/merger"]


@pytest.mark.parametrize(
    "text",
    [
        "https://ada:s3cr/etPass@github.com/clientco/merger",
        "https://example.org,https://github.com/clientco/merger",
        "ssh://github.com:clientco/merger",
        "Reset your password: https://github.com/clientco/merger/wiki",
        '{"db":"postgres://ada:s3/cr@db/x","repo":"clientco/merger"}',
        "password=s3/cr&repo=clientco/merger",
        "[app](http://localhost:3000),[repo](https://github.com/clientco/merger)",
        "|[app](http://localhost:3000)|[repo](https://github.com/clientco/merger)|",
        "http://localhost:8080,https://github.com/clientco/merger",
        "redis://cache:6379,https://github.com/clientco/merger",
        "[a](https://ada@db.org/x)[b](https://github.com/clientco/merger@main)",
        "https://ada@db.org/x,https://github.com/clientco/merger,ada@example.org",
        "https://ada:p@proxy.org/https://github.com/clientco/merger",
        "https://ada:p@proxy.org/github.com/clientco/merger@v1",
        "https://ada:s3cr/et@github.com/clientco/merger@v1",
        "https://ada:s3cr@GitHub.com/clientco/merger.git",
        "ssh://git@Github.com:22/clientco/merger.git",
        "https://gitpod.io#https://github.com/clientco/merger",
        "https://example.org?a:b=x&repo=clientco/merger",
        "https://example.org?repo=https://github.com/clientco/merger",
        "password_store_repo: clientco/merger/tree/main",
        "PASSWORD_MANAGER_REPO=clientco/merger",
        "passwordless: clientco/merger",
        "1password: clientco/merger",
        "2nd_pass: clientco/merger",
        "password: 'see clientco/merger and the wiki'",
        "{app:http://localhost:3000,repo:clientco/merger}",
        "http://localhost:3000,clientco/merger,@ada",
        "Fix lost password: clientco/merger#12",
        "password: repos/clientco/merger/pulls",
        "password: https://ghcr.io/clientco/merger",
        "password: https://img.shields.io/github/stars/clientco/merger",
        "docker run -v $PWD:/clientco/merger x",
        "password=x|clientco/merger",
        "password=x(clientco/merger)",
        "password=x,clientco/merger",
        "clientco/merger/commit/3F2A9C1D",
        "clientco/merger/releases/V1R2B3Q4",
        "clientco/merger/tree/V2Q3R4b1",
        "Forgot the password:\nclientco/merger",
        "https://pkg.go.dev/github.com/clientco/merger@v1.2",
    ],
)
def test_a_repository_by_a_password_or_an_address_is_offered(env, text):
    assert named_slugs([text]) == ["clientco/merger"]


@pytest.mark.parametrize(
    "query", ["repo=clientco/merger@main", "repo=clientco/merger&user=ada@example.org"]
)
def test_a_repository_in_the_query_of_a_local_address_is_offered(env, query):
    assert "clientco/merger" in named_slugs([f"curl 'http://localhost:8080/api?{query}'"])


@pytest.mark.parametrize(
    "text",
    [
        "http://web:8080/api?repo=clientco/merger@main",
        "https://web:443/api/v1?a=b&repo=clientco/merger@main",
        "https://example.org:PORT/api?repo=clientco/merger",
        "https://example.org:PORT/api?repo=clientco/merger@main",
        "ssh://git@github-work:clientco/merger.git",
        "git clone ssh://git@work:clientco/merger",
    ],
)
def test_a_rare_address_that_names_a_repository_is_offered(env, text):
    assert "clientco/merger" in named_slugs([text])


def test_a_host_with_a_port_after_a_user_name_is_no_owner(env):
    assert named_slugs(["ssh://git@gitlab:2222/clientco/merger.git"]) == []
    assert named_slugs(["ssh://git@gitlab:PORT/clientco/merger.git"]) == []
    assert named_slugs(["ssh://ada@work:s3cr/etPass"]) == []


def test_few_random_keys_are_offered(env):
    rng = random.Random(30)
    characters = string.ascii_letters + string.digits + "+/"
    keys = ["".join(rng.choices(characters, k=40)) for _ in range(4000)]
    assert sum(bool(named_slugs([f"key = {key}"])) for key in keys) < 20  # 0.5%


def test_a_former_name_of_the_target_holds_nothing(env, github):
    script = env.bin / "gh"
    renamed = 'heron/old) echo "true Heron/App" ;;\n  clientco/merger) echo "true x/y"'
    script.write_text(script.read_text().replace("clientco/merger) echo true", renamed))
    shared = dict(repo="heron/app", shared=True, unattended=True, log=False)
    for _ in range(2):
        assert check("moved from heron/old#3", **shared).decision == "pass"
    assert "heron/old" not in s._existence()  # to another target, it is a finding
    elsewhere = check("see heron/old#3", log=False, **UNATTENDED)
    assert elsewhere.findings == [("private-ref", "heron/old")]
    assert check("see clientco/merger", **shared).findings == FOUND  # renamed, not to it


def test_what_is_asked_of_github_about_a_repository(env):
    script = env.bin / "gh"
    script.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > {env.root}/argv\necho "false o/r"\n'
    )
    script.chmod(0o755)
    assert s.gh_repo_view("o/r", budget=s.Budget(5)) is False
    argv = (env.root / "argv").read_text().splitlines()
    assert argv == [
        *("repo", "view", "o/r", "--json", "isPrivate,nameWithOwner", "-q"),
        r'"\(.isPrivate) \(.nameWithOwner)"',
    ]


@pytest.mark.parametrize(
    "damaged",
    [
        '{"o/r": {"exists": false, "checked_at": 1%s}}' % ("0" * 400),
        '{"o/r": {"exists": false, "checked_at": -1%s}}' % ("0" * 400),
        '{"o/r": %s1%s}' % ("[" * 100_000, "]" * 100_000),
        "[" * 100_000,
    ],
)
def test_a_damaged_memory_of_answers_holds_nothing(env, github, damaged):
    file = s.cache_dir() / "companions.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(damaged)
    assert check("o/r#1", log=False, **UNATTENDED).decision == "pass"
    assert github.asked() == ["o/r"]
    assert s._existence()["o/r"]["exists"] is False  # and is written anew


@pytest.mark.parametrize("age", [60, 2 * 3600, 6 * 86400])
def test_a_copy_that_does_not_say_it_is_whole_is_no_registry(env, acquaint, age):
    """An earlier version kept partial answers: their names count, their silence does not."""
    cached = env.root / "cache" / "vocabulary.json"
    cached.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"term": "Wren Tarn", "entity": "person:wren"}]
    old = {"checked_at": time.time() - age, "vocabulary": rows}
    cached.write_text(json.dumps(old))
    acquaint.mode("unreadable")
    kw = dict(repo=PUBLIC, unattended=True, log=False)
    assert check("Fixed.", **kw).decision == "unavailable"
    assert check("Wren Tarn asked", **kw).categories == ["registry"]
    acquaint.mode("")
    assert check("Fixed.", **kw).decision == "pass"  # a whole one takes its place
    assert json.loads(cached.read_text())["whole"] is True


def test_an_answer_that_does_not_say_what_it_could_not_read(env, acquaint):
    """It is not taken for a whole one."""
    acquaint.mode("no-gaps")
    assert check("Fixed.", repo=PUBLIC, unattended=True, log=False).decision == (
        "unavailable"
    )


@pytest.mark.parametrize(
    "target, under_test, why",
    [
        ("github:example/app#12", True, "placeholder"),
        ("repo:Example-Org/app", True, "placeholder"),
        ("github:octo/app#1", False, "test run"),
    ],
)
def test_a_trial_opens_no_desk_item_and_is_still_recorded(env, monkeypatch, target, under_test, why):
    from pubcheck.hold import _ledger_read, desk

    if not under_test:
        monkeypatch.delenv("PUBCHECK_HOLD_UNDER_TEST")
    asked = []
    monkeypatch.setattr(desk, "gh_repo_view", lambda *a, **k: asked.append(a) or True)
    v = check("Ada Quill asked", repo=PUBLIC, unattended=True)
    got = file_hold(v, target=target, text="Ada Quill asked", config={"hold_repo": "octo/_desk"})
    assert not got["filed"] and why in got["reason"] and not asked
    assert _ledger_read(desk.hold_key(v, target))["text"] == "Ada Quill asked"


@pytest.mark.parametrize(
    "target",
    [
        "github:octo/app#1",
        "github:examplecorp/app",
        "github:octo/vim.test#1",
        "github:octo/example.com#1",
        "email:pat.test@client.org",
        "email:pat@example.com",  # a copy may go to someone real
    ],
)
def test_a_real_target_is_not_taken_for_a_trial(env, target):
    from pubcheck.hold import desk

    assert desk.trial_reason(target) is None


def test_a_hold_with_no_desk_item_can_still_be_dropped(env):
    from pubcheck.hold import _ledger_read, desk, resolve_hold

    v = check("Ada Quill asked", repo=PUBLIC, unattended=True)
    file_hold(v, target="repo:example/app", text="Ada Quill asked", config={"hold_repo": "octo/_desk"})
    key = desk.hold_key(v, "repo:example/app")
    assert resolve_hold(key, "ignored") == {"resolved": True} and "text" not in _ledger_read(key)


def test_a_hold_whose_item_may_exist_is_not_called_resolved(env):
    from pubcheck.hold import _ledger_read, desk, resolve_hold

    desk._ledger_write("k", target="github:octo/app#1", text="x")  # filing was tried, no url
    assert not resolve_hold("k", "ignored")["resolved"]
    assert _ledger_read("k")["text"] == "x"
