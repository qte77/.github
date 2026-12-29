#!/usr/bin/env python3
"""Find email addresses and phone numbers in new commits: author, committer, message, added lines, file names.

Reads BASE, HEAD, EXCLUDE and BRANCH from the environment and checks the repo in the working directory.
The title and description of a pull request come from the event file, because the log shows the environment.
Standard library only. Messages say where the text is, never what it is: CI logs are public.
"""

import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import unquote

# Bounded, and started only at a word start, so that a very long word stays cheap.
EMAIL = re.compile(r"(?<![\w.+\[\]-])[\w.+\[\]-]{1,64}@(?:[\w-]{1,63}\.){1,8}[A-Za-z]{2,24}")
# Not a person's address: placeholders, bots, GitHub's private-address domain, SSH URLs, local hosts, file names.
ALLOWED = re.compile(
    r"(?:.*@(?:.+\.)?example\.(?:com|org|net)|(?:.*\+)?no-?reply@.+"
    r"|.+@users\.noreply\.github\.com|(?:support|action|github-actions)@github\.com|.+@qte77\.gha"
    r"|git@.+|.+\.(?:test|invalid|local|localdomain|internal)"
    r"|.+\.(?:png|jpe?g|svg|gif|webp|avif|ico|pdf|js|css|json|tgz|zip))",
    re.IGNORECASE,
)
_GAP = r"[ \u00a0\u202f./()\u2010-\u2013-]"
_SEP = r"[ \u00a0\u202f.'\u2019\u2010-\u2013-]"  # no slash: 013/014/015 is a list
_CUT = rf"(?: ?[/\u2010-\u2013-] ?|{_SEP})"  # after the area code
_WORD = (
    r"(?<![^\W_])(?:tel|tlf|(?:tele)?phone|telefoo?n|tel[e\u00e9]fono|t[e\u00e9]l[e\u00e9]phone|mobile?|m[o\u00f3]vil"
    r"|handy|cell|fax|gsm|whatsapp)(?:[ _-]?(?:no|nr|number|nummer))?"
)
PHONE = re.compile(
    r"(?:(?<![\w+])\+|(?<![\w+./=-])00)(?=[1-9])"  # any country code, after + or 00
    rf"(?!\d{{1,3}}{_GAP}{{1,2}}\d{{4}}-\d\d-\d\d)"  # not a count before a date
    rf"\d{{1,3}}{_GAP}{{0,3}}\d(?:{_GAP}{{0,2}}\d){{6,12}}(?![\w-])"
    r"|(?<![\w+./=-])(?:"
    r"\(?0[1-9]\d{0,3}\)?(?: ?[/-] ?| )\d{6,8}"  # 0170/...
    r"|0[1-9]\d{1,2} \d{3,4} (?:\d{4}|\d\d \d\d)"  # 079 ... .. ..
    rf"|01[567]\d{_CUT}(?=(?:\d{_SEP}?){{8}}(?!{_SEP}?\d))\d{{2,4}}(?:{_SEP}\d{{2,4}}){{1,3}}(?![.,:/]\d)"  # 0151 ...
    r"|01[567]\d{8,9}|(?!0123456789|[01]+\b)0[1-9]\d{8,9}"  # without gaps
    # Any country's own format, in groups: 9 to 11 digits that start with one zero, or an area code in brackets.
    r"|(?!\d\d(?P<date>[./-])\d\d(?P=date)(?:19|20)\d\d)"  # not a date
    rf"(?<!\b0\d )(?=(?:\d{_CUT}?){{9,11}}(?!{_SEP}?\d))"
    rf"0[1-9]\d{{0,3}}{_CUT}\d{{2,4}}(?:{_SEP}\d{{2,4}}){{1,4}}(?![.,:/]\d)"
    rf"|\(0?\d{{2,4}}\) ?(?=(?:\d{_SEP}?){{5,8}}(?!{_SEP}?\d))\d{{2,4}}(?:{_SEP}\d{{2,4}}){{1,3}}(?![.,:/]\d)"
    r"|\(\d{3}\) ?\d{3}-?\d{4}|\d{3}/\d{3}-\d{4}|(?:1[-. ])?\d{3}(?P<gap>[-. ])\d{3}(?P=gap)\d{4}"  # (415) 555-...
    r")(?![\w-])"
    # Most of Europe writes numbers that look like any other number: they need a word for phone before them.
    rf"|(?i:{_WORD})(?!-\d)[^\w\n/]{{1,6}}"
    r"(?!(?:19|20)\d\d[./-]\d\d[./-]\d\d(?!\d)|\d\d?[./-]\d\d?[./-](?:19|20)\d\d(?!\d)|\d+/\d+/|(?:10|127|172|192)(?:\.\d{1,3}){3}(?!\d))"
    rf"\(?\d(?:{_GAP}{{0,2}}\d){{6,12}}(?![\w-])"
)
# File names go to the log only when they can't hold contact data or a workflow command:
# plain characters, and no nine digits without a letter between them, except a leading date and time.
PLAIN_NAME = re.compile(r"(?!.*(?:\d[^A-Za-z\d]*){9})[\w./ ()\[\]-]+", re.ASCII)
STAMP = re.compile(r"(?:^|(?<=/))20\d\d-?[01]\d-?[0-3]\d[_-][0-2]\d[0-5]\d(?:[0-5]\d)?[_-](?=[a-z])", re.ASCII)
# After an @ in a name, .md or .service is a file extension: the last part counts only when it is one of these.
DOMAIN_END = re.compile(r".+\.(?:com|org|net|io|co|dev|eu|uk|us|de|at|ch|fr|it|es|nl)", re.IGNORECASE)
# A date in a name, but not the last digits of a phone number.
NAME_DATE = re.compile(r"(?<!\d)(?<!\d[ _.-])20\d\d([ _.-]?)(?:0[1-9]|1[0-2])\1(?:0[1-9]|[12]\d|3[01])(?!\d)", re.ASCII)
SKIP = (":(exclude)*.lock", ":(exclude)vendor/*", ":(exclude)*/vendor/*")
# Read every file as text: a .gitattributes in the pull request could otherwise hide one as binary.
AS_TEXT = ("--text", "--no-textconv", "--no-ext-diff", "--no-color", "--no-prefix")


def findings(text: str) -> set[str]:
    """Return the kinds of contact data in one line."""
    kinds = set()
    for raw in {text, text.replace("\0", "")}:  # UTF-16 text has a zero byte in each plain character
        plain = unquote(raw)  # %40 in links
        if any(not ALLOWED.fullmatch(m.group()) for m in EMAIL.finditer(plain)):
            kinds.add("email address")
        if PHONE.search(plain):
            kinds.add("phone number")
    return kinds


def name_findings(name: str) -> set[str]:
    """Return the kinds of contact data in a file or branch name."""
    kinds: set[str] = set()
    for part in name.split("/"):
        stem = part if DOMAIN_END.fullmatch(part) else part.rpartition(".")[0] or part
        kinds |= findings(stem) & {"email address"}
        for text in (stem, part):  # 0170.12... has no file extension
            kinds |= findings(NAME_DATE.sub("x", text).replace("_", " ")) & {"phone number"}
    return kinds


def _git(*args: str) -> str:
    # Decoded here, because text mode would turn a bare carriage return in a file into a new diff line.
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout.decode("utf-8", "replace")


def added(diff: str) -> dict[str, list[str]]:
    """Return the added lines of a diff per file.

    A merge has one marker column per parent, and one @ more per parent in its @@@ line.
    """
    files: dict[str, list[str]] = {}
    name, columns = "", 0
    for line in diff.split("\n"):
        if line.startswith("diff --"):
            columns = 0
        elif line.startswith("@@"):
            columns = len(line) - len(line.lstrip("@")) - 1
        elif not columns and line.startswith("+++ "):
            name = line[4:].rstrip("\t")  # git ends a name that has a space with a tab
        elif "+" in line[:columns]:
            files.setdefault(name, []).append(line[columns:])
    return files


def scan(base: str, head: str, exclude: list[str]) -> tuple[int, list[str]]:
    """Check each commit in base..head, or only head when there is no base (manual run, new branch).

    Text added in one commit and removed in the next stays public, so the end result is not enough.
    """
    commits = [f"{base}..{head}"] if base.strip("0") else ["-n", "1", head]
    paths = [*SKIP, *(f":(exclude){path}" for path in exclude)]
    found: list[str] = []
    shas = _git("rev-list", "--abbrev-commit", *commits, "--").split()
    for sha in shas:
        places = {"author or committer": _git("show", "-s", "--format=%an%n%ae%n%cn%n%ce", sha).split("\n")}
        places["message"] = _git("show", "-s", "--format=%B", sha).split("\n")
        diff = _git("show", "--format=", "--unified=0", *AS_TEXT, sha, "--", ".", *paths)
        for name, lines in added(diff).items():
            plain = PLAIN_NAME.fullmatch(STAMP.sub("", name)) and not name_findings(name)
            shown = name if plain else "a file whose name is not shown"
            places.setdefault(f"added text of {shown}", []).extend(lines)
        for place, lines in places.items():
            kinds = {kind for line in lines for kind in findings(line)}
            found += [f"commit {sha}: {kind} in {place}" for kind in sorted(kinds)]
        new = _git("show", "--format=", "--name-only", "-z", "--no-renames", "--diff-filter=A", sha, "--", ".", *paths)
        kinds = {kind for name in new.split("\0") for kind in name_findings(name)}
        found += [f"commit {sha}: {kind} in a file name" for kind in sorted(kinds)]
    return len(shas), found


def pull_request_findings(path: str) -> list[str]:
    """Check title and description in the event file, but not Dependabot's description: it quotes release notes."""
    pull = json.loads(Path(path).read_text("utf-8")).get("pull_request") if path else None
    if not pull:
        return []
    texts = {"title": pull["title"]}
    if pull["user"]["login"] != "dependabot[bot]":  # no person's login can have brackets
        texts["description"] = pull["body"] or ""
    found = {(kind, place) for place, text in texts.items() for line in text.splitlines() for kind in findings(line)}
    return [f"{kind} in the pull request {place}" for kind, place in sorted(found)]


def main(env: Mapping[str, str]) -> int:
    """Print every finding; return 1 if there is one, 2 if git fails."""
    exclude = [line.strip() for line in env.get("EXCLUDE", "").splitlines() if line.strip()]
    try:
        count, found = scan(env.get("BASE", ""), env.get("HEAD") or "HEAD", exclude)
    except subprocess.CalledProcessError as error:  # for example the old tip after a force push
        print(f"contact-data: git {error.cmd[1]} failed: {error.stderr.decode('utf-8', 'replace').strip()}")
        return 2
    found += [f"{kind} in the branch name" for kind in sorted(name_findings(env.get("BRANCH", "")))]
    in_text = pull_request_findings(env.get("GITHUB_EVENT_PATH", ""))
    print(f"contact-data: {count} commit(s) checked")
    for line in found + in_text:
        print(f"contact-data: {line}")
    if in_text:
        print("Edit the title or description, then close and reopen the pull request to check it again.")
    if found:
        print("Remove it from the commit, or use an example.org address or your GitHub noreply address.")
    return 1 if found or in_text else 0


if __name__ == "__main__":
    sys.exit(main(os.environ))
