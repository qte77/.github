"""actions/contact-data/check.py on small real repos. Contact data is put together here so no file holds it."""

import subprocess
from pathlib import Path

import pytest
from check import findings, main

BAD = "jane" + "@" + "corp-mail.test.de"
OK = "1+jane@users.noreply.github.com"
PHONE = "+49 170 " + "1234567"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL", "GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.delenv(name, raising=False)
    git("init", "-q")
    commit("start")
    return tmp_path


def git(*args):
    done = subprocess.run(["git", *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(message, mail=OK):
    git("add", "-A")
    who = ("-c", "user.name=j", "-c", f"user.email={mail}", "-c", "commit.gpgsign=false")
    git(*who, "commit", "-q", "--allow-empty", "-m", message)
    return git("rev-parse", "HEAD")


def run(capsys, base, exclude=""):
    code = main({"BASE": base, "HEAD": "HEAD", "EXCLUDE": exclude})
    out = capsys.readouterr().out
    assert BAD not in out and PHONE not in out
    return code, out


def test_clean_commits_pass(repo, capsys):
    base = git("rev-parse", "HEAD")
    (repo / "a.md").write_text("write to me@example.org or git@github.com:o/r.git")
    commit("x\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    assert run(capsys, base) == (0, "")


@pytest.mark.parametrize(
    ("mail", "message", "place"), [(BAD, "x", "author or committer"), (OK, f"By <{BAD}>", "message")]
)
def test_address_in_commit_data(repo, capsys, mail, message, place):
    base = git("rev-parse", "HEAD")
    commit(message, mail)
    code, out = run(capsys, base, exclude="*")
    assert code == 1 and f"email address in {place}" in out


def test_text_removed_again_is_still_found(repo, capsys):
    base = git("rev-parse", "HEAD")
    (repo / "a.md").write_text(PHONE)
    commit("add")
    (repo / "a.md").unlink()
    commit("remove")
    code, out = run(capsys, base)
    assert code == 1 and "phone number in added text" in out


def test_excluded_paths_and_old_commits_are_ignored(repo, capsys):
    base = commit("old", BAD)
    (repo / "tests").mkdir()
    (repo / "tests" / "a.py").write_text(BAD)
    commit("fixture")
    assert run(capsys, base)[0] == 1
    assert run(capsys, base, exclude="\ntests/\n")[0] == 0


@pytest.mark.parametrize("base", ["", "0" * 40])
def test_without_a_base_only_the_head_commit_counts(repo, capsys, base):
    commit("old", BAD)
    assert run(capsys, base)[0] == 1
    commit("new")
    assert run(capsys, base)[0] == 0


def test_file_that_is_not_utf8(repo, capsys):
    base = git("rev-parse", "HEAD")
    Path("a.txt").write_bytes(b"caf\xe9 " + BAD.encode())
    commit("latin-1")
    assert run(capsys, base)[0] == 1


def test_missing_base_fails(repo):
    with pytest.raises(subprocess.CalledProcessError):
        main({"BASE": "1" * 40, "HEAD": "HEAD"})


def test_address_written_as_a_link():
    assert findings("mailto:" + BAD.replace("@", "%40")) == {"email address"}
