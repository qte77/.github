"""The two scripts in agent-blocked-issue.yml, run with a fake `gh` that only records its calls.

The scripts are read from the workflow file itself, so the tests cover the code that runs.
All names and references below are made up.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import textwrap

import pytest

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "agent-blocked-issue.yml"
NAMES = "secret-repo-x\n\nOther-Secret\n"
ZWSP = "\u200b"
TITLE = "Agent blocked: feed-auth"

FAKE_GH = """#!{python}
import json, os, pathlib, sys

root = pathlib.Path(os.environ["FAKE_GH_DIR"])
args = sys.argv[1:]
stdin = sys.stdin.read() if "--body-file" in args else ""
with (root / "calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps({{"args": args, "stdin": stdin}}) + "\\n")
reply = root / ("api.json" if args[0] == "api" else f"{{args[0]}}-{{args[1]}}.json")
print(reply.read_text() if reply.exists() else "[]")
"""


def script(step: str) -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    pattern = rf"- name: {step}\n(?:(?!      - ).*\n)*?        run: \|\n((?:          .*\n|[ \t]*\n)+)"
    match = re.search(pattern, text)
    assert match, f"step {step!r} not found"
    return textwrap.dedent(match.group(1))


def run(step: str, tmp_path: pathlib.Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "step.py"
    path.write_text(script(step), encoding="utf-8")
    return subprocess.run([sys.executable, "-I", str(path)], env=env, capture_output=True, text=True)


def prepare(tmp_path, note="Blocked: the token is missing.\n", key="feed-auth", names=NAMES):
    note_dir = tmp_path / "note"
    note_dir.mkdir(exist_ok=True)
    if note is not None:
        (note_dir / "blocked-note.md").write_text(note, encoding="utf-8", newline="")
    output = tmp_path / "output"
    output.write_text("", encoding="utf-8")
    env = {"NOTE_DIR": str(note_dir), "BLOCKER_KEY": key, "RUN_ID": "42", "GITHUB_OUTPUT": str(output)}
    if names is not None:
        env["PRIVATE_NAMES"] = names
    result = run("Sanitise and scan the note", tmp_path, env)
    lines = output.read_text(encoding="utf-8").splitlines()
    return result, {name: json.loads(value) for name, value in (line.split("=", 1) for line in lines)}


def body_of(tmp_path, note: str) -> str:
    result, outputs = prepare(tmp_path, note=note)
    assert result.returncode == 0, result.stdout + result.stderr
    return outputs["body"]


def post(tmp_path, issues=(), labels=("agent-blocked",), title=TITLE, body="the body"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o755)
    (tmp_path / "label-list.json").write_text(json.dumps([{"name": name} for name in labels]))
    (tmp_path / "api.json").write_text(json.dumps([[], list(issues)]))  # two pages, as with --slurp
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_DIR": str(tmp_path),
        "TITLE_JSON": json.dumps(title) if title else "",
        "BODY_JSON": json.dumps(body) if body else "",
    }
    result = run("Open or update the issue", tmp_path, env)
    log = tmp_path / "calls.jsonl"
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return result, calls


def writes(calls):
    return [call for call in calls if call["args"][0] != "api" and call["args"][1] != "list"]


def test_note_becomes_a_fixed_title_and_a_fenced_body(tmp_path):
    result, outputs = prepare(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert outputs["title"] == TITLE
    assert "~~~text\nBlocked: the token is missing.\n~~~" in outputs["body"]


@pytest.mark.parametrize(
    "text",
    [
        "close #1",
        "Closes: #2",
        "CLOSED owner/repo#3",
        "fix #4",
        "Fixes GH-5",
        "fixed https://github.com/owner/repo/issues/6",
        "resolve #7",
        "resolves owner/repo#8",
        "Resolved:\n#9",
    ],
)
def test_closing_keyword_is_neutralised(tmp_path, text):
    body = body_of(tmp_path, text)
    assert not re.search(r"(?i)#\d|\bgh-\d|/issues/\d", body)
    assert text.replace(ZWSP, "") in body.replace(ZWSP, "")  # still readable


def test_mentions_and_html_comments_are_neutralised(tmp_path):
    body = body_of(tmp_path, "ping @someone and @org/team <!-- hidden -->")
    assert f"@{ZWSP}someone" in body and f"@{ZWSP}org/team" in body
    assert not re.search(r"@\w", body)
    assert "<!--" not in body


def test_note_cannot_end_the_code_fence(tmp_path):
    body = body_of(tmp_path, "~~~\n@someone\n~~~~~~\r~~~")
    assert re.findall(r"(?m)^ {0,3}~{3,}.*$", body) == ["~~~text", "~~~"]
    assert "\r" not in body


def test_long_note_is_capped_with_a_marker(tmp_path):
    body = body_of(tmp_path, "x" * 10_000)
    assert len(body) == 4000
    assert "[truncated]\n~~~" in body


@pytest.mark.parametrize("names", [None, "", "  \n\n\t\n", ZWSP])
def test_empty_or_missing_name_list_fails_closed(tmp_path, names):
    result, outputs = prepare(tmp_path, names=names)
    assert result.returncode != 0
    assert outputs == {}


@pytest.mark.parametrize(
    "note",
    [
        "see SECRET-REPO-X for details",
        "see other-secret",
        f"see secret-{ZWSP}repo-x",
        "see secret-\u00adrepo-x",
        "see \uff53ecret-repo-x",
        "a" * 9000 + " secret-repo-x",
        "a" * 3820 + "secret-repo-x" + "a" * 500,
    ],
)
def test_private_name_in_note_fails_without_output_or_echo(tmp_path, note):
    result, outputs = prepare(tmp_path, note=note)
    assert result.returncode != 0
    assert outputs == {}
    log = (result.stdout + result.stderr).casefold()
    assert "secret-repo" not in log and "other-secret" not in log


def test_private_name_in_title_fails(tmp_path):
    result, outputs = prepare(tmp_path, key="secret-repo-x")
    assert result.returncode != 0
    assert outputs == {}
    assert "secret-repo" not in result.stdout + result.stderr


@pytest.mark.parametrize("key", ["", "Upper", "has space", "semi;colon", "a" * 65, "trailing\n", "../x", "\u00e9"])
def test_bad_blocker_key_is_rejected(tmp_path, key):
    result, outputs = prepare(tmp_path, key=key)
    assert result.returncode != 0
    assert outputs == {}


@pytest.mark.parametrize("note", [None, "", " \n\n", "x" * 1_100_000])
def test_missing_empty_or_oversized_note_fails(tmp_path, note):
    result, outputs = prepare(tmp_path, note=note)
    assert result.returncode != 0
    assert outputs == {}


def test_symlinked_note_fails(tmp_path):
    (tmp_path / "note").mkdir()
    (tmp_path / "other").write_text("not the note")
    (tmp_path / "note" / "blocked-note.md").symlink_to(tmp_path / "other")
    result, outputs = prepare(tmp_path, note=None)
    assert result.returncode != 0
    assert outputs == {}


def test_no_open_issue_creates_one(tmp_path):
    result, calls = post(tmp_path, issues=[{"number": 3, "title": "Agent blocked: feed-auth-2"}])
    assert result.returncode == 0, result.stdout + result.stderr
    assert writes(calls) == [
        {
            "args": ["issue", "create", "--title", TITLE, "--label", "agent-blocked", "--body-file", "-"],
            "stdin": "the body",
        }
    ]


def test_open_issue_with_the_same_title_gets_a_comment(tmp_path):
    result, calls = post(tmp_path, issues=[{"number": 9, "title": TITLE}, {"number": 7, "title": TITLE}])
    assert result.returncode == 0, result.stdout + result.stderr
    assert writes(calls) == [{"args": ["issue", "comment", "7", "--body-file", "-"], "stdin": "the body"}]
    listing = next(call["args"] for call in calls if call["args"][0] == "api")
    # The REST list, not `gh issue list --label`: that one searches, and the index lags behind a new issue.
    endpoint = "repos/{owner}/{repo}/issues?state=open&labels=agent-blocked&per_page=100"
    assert listing == ["api", "--paginate", "--slurp", endpoint]


def test_pull_request_with_the_same_title_is_ignored(tmp_path):
    result, calls = post(tmp_path, issues=[{"number": 4, "title": TITLE, "pull_request": {}}])
    assert result.returncode == 0, result.stdout + result.stderr
    assert writes(calls)[0]["args"][:2] == ["issue", "create"]


def test_missing_label_fails_without_writing(tmp_path):
    result, calls = post(tmp_path, labels=("agent-blocked-old",))
    assert result.returncode != 0
    assert "agent-blocked" in result.stdout
    assert writes(calls) == []


@pytest.mark.parametrize("missing", ["title", "body"])
def test_empty_output_from_the_first_job_posts_nothing(tmp_path, missing):
    result, calls = post(tmp_path, **{missing: ""})
    assert result.returncode != 0
    assert calls == []


@pytest.mark.parametrize("breaks", ["\r", "\r\n", "\n", "\u2028"])
def test_name_list_splits_on_any_line_break(tmp_path, breaks):
    result, outputs = prepare(tmp_path, note="see secret-repo-x", names=f"first{breaks}secret-repo-x{breaks}")
    assert result.returncode != 0
    assert outputs == {}


@pytest.mark.parametrize("dash", [*map(chr, range(0x2010, 0x2016)), "\u2212", "\ufe58", "\ufe63", "\uff0d"])
def test_dash_variants_do_not_hide_a_name(tmp_path, dash):
    for note, names in ((f"see secret{dash}repo-x", NAMES), ("see secret-repo-x", f"secret{dash}repo-x")):
        result, outputs = prepare(tmp_path, note=note, names=names)
        assert result.returncode != 0
        assert outputs == {}


@pytest.mark.parametrize(
    "bad",
    [{"body": "x" * 4001}, {"title": "Agent blocked: " + "a" * 65}, {"title": "Something else"}],
)
def test_post_rechecks_title_and_body_before_calling_gh(tmp_path, bad):
    result, calls = post(tmp_path, **bad)
    assert result.returncode != 0
    assert calls == []


def test_post_accepts_a_body_and_title_at_the_cap(tmp_path):
    result, calls = post(tmp_path, title="Agent blocked: " + "a" * 64, body="x" * 4000)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(writes(calls)) == 1


def test_scripts_run_in_isolated_mode():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.findall(r"(?m)^ +shell: (.*)$", text) == ["python3 -I {0}"] * 2


def test_only_the_post_job_may_write_issues():
    text = WORKFLOW.read_text(encoding="utf-8")
    prepare_job, post_job = text.split("\n  prepare:\n")[1].split("\n  post:\n")
    assert "permissions: {}\n\njobs:" in text
    assert "    permissions:\n      contents: read\n" in prepare_job and ": write" not in prepare_job
    assert "    permissions:\n      issues: write\n    steps:" in post_job
    assert "PRIVATE_NAMES" not in post_job and "download-artifact" not in post_job


def test_no_expression_is_interpolated_into_a_script():
    for step in ("Sanitise and scan the note", "Open or update the issue"):
        assert "${{" not in script(step)
