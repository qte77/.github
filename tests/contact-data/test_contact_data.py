"""actions/contact-data/check.py on small real repos. Contact data is put together here so no file holds it."""

import json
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


def commit(message, author=OK, committer=OK, name="j"):
    git("add", "-A")
    who = ("-c", "user.name=j", "-c", "commit.gpgsign=false", "-c", f"author.name={name}")
    who += ("-c", f"author.email={author}", "-c", f"committer.email={committer}")
    git(*who, "commit", "-q", "--allow-empty", "-m", message)
    return git("rev-parse", "HEAD")


def run(capsys, base, exclude="", branch="", event=""):
    env = {"BASE": base, "HEAD": "HEAD", "EXCLUDE": exclude, "BRANCH": branch, "GITHUB_EVENT_PATH": str(event)}
    code = main(env)
    out = capsys.readouterr().out
    assert BAD not in out and PHONE not in out
    return code, out


def test_clean_commits_pass(repo, capsys):
    base = git("rev-parse", "HEAD")
    (repo / "a.md").write_text("write to me@example.org or git@github.com:o/r.git")
    commit("x\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    assert run(capsys, base) == (0, "contact-data: 1 commit(s) checked\n")


@pytest.mark.parametrize(
    ("data", "place"),
    [
        ({"message": "x", "author": BAD}, "author or committer"),
        ({"message": "x", "committer": BAD}, "author or committer"),
        ({"message": "x", "name": BAD}, "author or committer"),
        ({"message": f"title\n\nBy <{BAD}>"}, "message"),
    ],
)
def test_address_in_commit_data(repo, capsys, data, place):
    base = git("rev-parse", "HEAD")
    commit(**data)
    code, out = run(capsys, base, exclude="*")
    assert code == 1 and f"email address in {place}" in out


@pytest.mark.parametrize("attributes", ["*.md -diff", "* binary", ""])
def test_file_that_git_calls_binary(repo, capsys, attributes):
    base = git("rev-parse", "HEAD")
    (repo / ".gitattributes").write_text(attributes)
    (repo / "a.md").write_text(BAD if attributes else "\0\n" + BAD)
    commit("x")
    code, out = run(capsys, base)
    assert code == 1 and "email address in added text" in out


@pytest.mark.parametrize("before", ["x\r", "x\rdiff --\n", "x\r@@\r\n"])
def test_text_after_a_bare_carriage_return(repo, capsys, before):
    base = git("rev-parse", "HEAD")
    (repo / "a.md").write_bytes((before + BAD).encode())
    commit("x")
    assert run(capsys, base)[0] == 1


@pytest.mark.parametrize(("resolution", "code"), [("+49 170 " + "1234567", 1), ("git@github.com:o/r.git", 0)])
def test_text_added_while_resolving_a_merge(repo, capsys, resolution, code):
    main_branch = git("branch", "--show-current")
    git("checkout", "-q", "-b", "side")
    (repo / "a.md").write_text("side\n")
    commit("side")
    git("checkout", "-q", main_branch)
    (repo / "a.md").write_text("main\n")
    commit("main")
    subprocess.run(["git", "merge", "-q", "--no-commit", "side"], capture_output=True, check=False)
    (repo / "a.md").write_text(resolution + "\n")
    base = git("rev-parse", "HEAD")
    commit("merge")
    assert run(capsys, base)[0] == code


HIDDEN = "a file whose name is not shown"


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("docs/a b.md", "docs/a b.md"),
        ("docs/2026-12-27-[id] (1).md", "docs/2026-12-27-[id] (1).md"),
        ("docs/20261227_235959_a_1.md", "docs/20261227_235959_a_1.md"),
        (BAD + ".md", HIDDEN),
        (BAD + ".pdf", HIDDEN),  # passes as text, because it looks like an image or document name
        (BAD.replace("corp", "c\u00f6rp") + ".txt", HIDDEN),  # git writes the name with escapes
        ("docs/0170 " + "1234567.txt", HIDDEN),
        ("cv_0170_" + "1234567_x.txt", HIDDEN),
        ("mobile_" + "1234567.md", HIDDEN),
        (PHONE.replace(" ", "\u00a0") + ".txt", HIDDEN),
        ("a\n::error::x.md", HIDDEN),  # workflow commands
        ("##[error]x.md", HIDDEN),
    ],
)
def test_the_file_is_named_only_when_that_is_harmless(repo, capsys, name, shown):
    base = git("rev-parse", "HEAD")
    (repo / "docs").mkdir()
    (repo / "clean.md").write_text("a")
    (repo / name).write_text(BAD)
    commit("x")
    code, out = run(capsys, base)
    found = [line.split(": ", 2)[2] for line in out.splitlines() if ": commit " in line]
    assert code == 1 and f"email address in added text of {shown}" in found


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        (BAD, "email address"),
        (BAD + ".txt", "email address"),
        (BAD + ".pdf", "email address"),
        (BAD + "/a.md", "email address"),
        ("cv_" + BAD + "_x.md", "email address"),
        (BAD.replace("corp", "c\u00f6rp") + ".txt", "email address"),  # git writes the name with escapes
        ("docs/0170 " + "1234567.txt", "phone number"),
        ("cv_0170_" + "1234567_x.txt", "phone number"),
        (PHONE + ".txt", "phone number"),
        (PHONE.replace(" ", "."), "phone number"),
        ("mobile_" + "1234567.md", "phone number"),
        ("+49_170_" + "20261229.txt", "phone number"),  # the end only looks like a date
        ("jane" + "@" + "corp-mail.io/a.md", "email address"),
    ],
)
def test_contact_data_in_a_file_name(repo, capsys, name, kind):
    base = git("rev-parse", "HEAD")
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text("a")
    commit("x")
    code, out = run(capsys, base)
    found = [line.split(": ", 2)[2] for line in out.splitlines() if ": commit " in line]
    assert code == 1 and found == [f"{kind} in a file name"]
    assert run(capsys, base, exclude="*")[0] == 0


@pytest.mark.parametrize(
    "name",
    [
        "getty@tty1.service",
        "logo@2x.png",
        "left-pad@1.2.3.md",
        "notes@v2.md",
        "docs/20261227_235959_a_1.md",
        "docs/2026-12-27-10-11-12.md",
        "IMG_20261227_101112.jpg",
        "mobile_20261229.png",
        "fax_20261229",
        "handy_2026_12_29.md",
    ],
)
def test_harmless_file_names(repo, capsys, name):
    base = git("rev-parse", "HEAD")
    (repo / "docs").mkdir()
    (repo / name).write_text("a")
    commit("x")
    assert run(capsys, base)[0] == 0


def test_only_new_file_names_count(repo, capsys):
    (repo / (BAD + ".txt")).write_text("a\nb\nc\n")
    base = commit("old")
    (repo / (BAD + ".txt")).write_text("a\nb\nc\nd\n")
    commit("change")
    assert run(capsys, base)[0] == 0
    (repo / (BAD + ".txt")).rename(repo / "a.txt")
    base = commit("rename away")
    assert run(capsys, f"{base}~1")[0] == 0
    (repo / "a.txt").rename(repo / (BAD + ".md"))
    commit("rename back")
    assert run(capsys, base)[0] == 1


@pytest.mark.parametrize(
    ("branch", "code"),
    [
        ("fix/" + BAD, 1),
        ("0170_" + "1234567", 1),
        ("dependabot/npm_and_yarn/a-1.2.3", 0),
        ("mobile_2026_12_29", 0),
        ("main", 0),
        ("", 0),
    ],
)
def test_branch_name(repo, capsys, branch, code):
    base = git("rev-parse", "HEAD")
    commit("x")
    got, out = run(capsys, base, branch=branch)
    assert got == code and ("in the branch name" in out) == bool(code)


def test_skipped_paths_do_not_count(repo, capsys):
    base = git("rev-parse", "HEAD")
    (repo / "uv.lock").write_text(BAD)
    for folder in ("vendor", "ui/vendor"):
        (repo / folder).mkdir(parents=True)
        (repo / folder / "a.txt").write_text(BAD)
    commit("x")
    assert run(capsys, base)[0] == 0


def test_only_added_lines_count(repo, capsys):
    (repo / "a.md").write_text(f"{BAD}\nkeep\n")
    base = commit("old")
    (repo / "a.md").write_text("keep\n")
    commit("remove")
    assert run(capsys, base)[0] == 0
    (repo / "a.md").write_text(f"keep\n++ {BAD}\n")
    commit("add a line that looks like a diff header")
    assert run(capsys, base)[0] == 1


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


def test_missing_base_fails_with_gits_reason(repo, capsys):
    assert main({"BASE": "1" * 40, "HEAD": "HEAD"}) == 2
    assert "contact-data: git" in capsys.readouterr().out


def test_address_written_as_a_link():
    assert findings("mailto:" + BAD.replace("@", "%40")) == {"email address"}


@pytest.mark.parametrize(
    "text",
    [
        "0049 170 " + "1234567",
        "0170/" + "1234567",
        "079 123 " + "45 67",
        "0151" + "12345678",
        "(415) 555-" + "0100",
        # a leading zero, in groups or without gaps
        "079" + "0000000",
        "079/000" + " 00 00",
        "079.000" + ".00.00",
        "079-000" + "-00-00",
        "079'000" + "'00'00",
        "01 23 45 " + "67 89",
        "020 7946 " + "0000",
        # an area code in brackets
        "(044) 000 " + "00 00",
        "(0121) 000 " + "0000",
        "(22) 000 " + "00 00",
        # no zero and no bracket, but a word for phone before it
        "Tel. 612 34 " + "56 78",
        "phone: 21 234 " + "5678",
        "Tel\u00e9fono: 912 " + "345 678",
        "mobile_number = '512 " + "345 678'",
        '"home_phone": "415' + '5550100"',
        "Handy Nr. 32 12 " + "34 56",
        "06 12345678",
        "06-12345678",
        "030 / 123 45 67",
        "0171 - 1234567",
        "(415) 5550100",
        "415/555-0100",
        "1-800-555-0100",
        "0151 123 456 78",
        "0176 12 34 56 78",
        "0151 / 12 34 56 78",
        "Tel: 34-10-1234",
    ],
)
def test_phone_numbers(text):
    assert findings(text) == {"phone number"}


@pytest.mark.parametrize(
    "text",
    [
        "Co-authored-by: github-actions <github-actions@github.com>",
        "uses: actions/checkout@v7.0.1",
        "https://user:password@db.internal/x and root@localhost.localdomain and a@b.test",
        "logo@2x.avif",
        "+12 2026-12-27 10:00",
        "2026-12-27T10:00:00+01:00",
        "see plans 013/014/015 and minutes 05/15/25/35/45",
        "0123456789",
        "BITMAP: 0110011001,01100110011",
        "phone: 192.168.1.10",
        "mobile 29-12-2026",
        "mobile 2026.12.29",
        "class=cell-12345678",
        "00 00 01 00 00 00",
        "00000000: 01 02 03 04 05 06",
        "00 25 50 75 100",
        "from 01.02.2026 to 03.04.2026, 01.02.2026 10:30",
        "0.0123456789 and v0.10.20.30",
        "601 123 456 rows",
        "mobile 2026-12-29, mobile 29.12.2026, mobile: 320/375/414",
        "https://host.test/on-your-phone/123456789",
        "microphone 1234567, automobile 1234567",
    ],
)
def test_text_that_only_looks_like_contact_data(text):
    assert findings(text) == set()


def test_a_real_github_com_address_counts():
    assert findings("jane" + "@" + "github.com") == {"email address"}


@pytest.mark.parametrize(
    ("login", "title", "body", "places"),
    [
        ("jane", "x " + BAD, None, ["email address in the pull request title"]),
        ("jane", "x", "a\r\ncall " + PHONE + "\r\nb", ["phone number in the pull request description"]),
        ("jane", "x", "write to me@example.org", []),
        ("jane", "x", None, []),
        ("dependabot[bot]", "x", "Signed-off-by: J <" + BAD + ">", []),  # quotes release notes
        ("dependabot[bot]", "x " + BAD, "", ["email address in the pull request title"]),
        ("dependabot-jane", "x", BAD, ["email address in the pull request description"]),
    ],
)
def test_pull_request_text(repo, capsys, tmp_path_factory, login, title, body, places):
    base = git("rev-parse", "HEAD")
    commit("x")
    event = tmp_path_factory.mktemp("event") / "event.json"
    event.write_text(json.dumps({"pull_request": {"title": title, "body": body, "user": {"login": login}}}))
    code, out = run(capsys, base, event=event)
    assert code == bool(places) and out.splitlines()[1 : 1 + len(places)] == [f"contact-data: {p}" for p in places]
    assert ("close and reopen" in out) == bool(places)


def test_an_event_without_a_pull_request(repo, capsys, tmp_path_factory):
    base = git("rev-parse", "HEAD")
    commit("x")
    event = tmp_path_factory.mktemp("event") / "event.json"
    event.write_text(json.dumps({"before": base, "head_commit": {"message": BAD}}))
    assert run(capsys, base, event=event)[0] == 0


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])  # the first one with a byte order mark
@pytest.mark.parametrize("text", [BAD, "a\r\nb " + PHONE + "\r\nc", "\u65e5\u672c\n" + BAD])
def test_utf16_text(repo, capsys, encoding, text):
    base = git("rev-parse", "HEAD")
    (repo / "a.txt").write_bytes(text.encode(encoding))
    commit("x")
    assert "added text of a.txt" in run(capsys, base)[1]


def test_a_no_break_space_in_utf16_is_a_known_miss(repo, capsys):
    base = git("rev-parse", "HEAD")
    (repo / "a.txt").write_bytes(PHONE.replace(" ", "\u00a0").encode("utf-16"))
    commit("x")
    assert run(capsys, base)[0] == 0


@pytest.mark.parametrize("text", ["abc\0" + PHONE, "mobile\0" + "1234567", BAD + "\0" + "x" * 80])
def test_a_zero_byte_beside_contact_data(text):
    assert findings(text)
