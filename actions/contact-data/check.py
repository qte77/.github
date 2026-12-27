#!/usr/bin/env python3
"""Find email addresses and phone numbers in new commits: author, committer, message, added lines.

Reads BASE, HEAD and EXCLUDE from the environment and checks the repo in the working directory.
Standard library only. Messages say where the text is, never what it is: CI logs are public.
"""

import os
import re
import subprocess
import sys
from collections.abc import Mapping
from urllib.parse import unquote

# Bounded, and started only at a word start, so that a very long word stays cheap.
EMAIL = re.compile(r"(?<![\w.+\[\]-])[\w.+\[\]-]{1,64}@(?:[\w-]{1,63}\.){1,8}[A-Za-z]{2,24}")
# Not a person's address: placeholders, bots, GitHub's private-address domain, SSH URLs, file names.
ALLOWED = re.compile(
    r"(?:.*@(?:.+\.)?example\.(?:com|org|net)|(?:.*\+)?no-?reply@.+"
    r"|.+@users\.noreply\.github\.com|support@github\.com|.+@qte77\.gha"
    r"|git@.+|.+\.(?:png|jpe?g|svg|gif|webp|js|css|json|tgz|zip))",
    re.IGNORECASE,
)
_GAP = r"[ \u00a0\u202f./()\u2010-\u2013-]"
PHONE = re.compile(
    r"(?:(?<![\w+])\+|(?<![\w+./=-])00)(?=[1-9])"  # +49 170 ..., 0049 170 ...
    rf"(?!\d{{1,3}}{_GAP}{{1,2}}\d{{4}}-\d\d-\d\d)"  # not a count before a date
    rf"\d{{1,3}}{_GAP}{{0,3}}\d(?:{_GAP}{{0,2}}\d){{6,12}}(?![\w-])"
    r"|(?<![\w+./=-])(?:"
    r"\(?0[1-9]\d{1,3}\)?[ /-]\d{6,8}"  # 0170/...
    r"|0[1-9]\d{1,2} \d{3,4} (?:\d{4}|\d\d \d\d)"  # 079 ... .. ..
    r"|01[567]\d{8,9}"  # German mobile without gaps
    r"|\(\d{3}\) ?\d{3}-\d{4}|\d{3}([-. ])\d{3}\1\d{4}"  # (415) 555-...
    r")(?![\w-])"
)
SKIP = (":(exclude)*.lock", ":(exclude)*/vendor/*")


def findings(text: str) -> set[str]:
    """Return the kinds of contact data in one line."""
    text = unquote(text)  # %40 in links
    mail = any(not ALLOWED.fullmatch(m.group()) for m in EMAIL.finditer(text))
    return ({"email address"} if mail else set()) | ({"phone number"} if PHONE.search(text) else set())


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, encoding="utf-8", errors="replace").stdout


def scan(base: str, head: str, exclude: list[str]) -> list[str]:
    """Check each commit in base..head, or only head when there is no base (manual run, new branch).

    Text added in one commit and removed in the next stays public, so the end result is not enough.
    """
    commits = [f"{base}..{head}"] if base.strip("0") else ["-n", "1", head]
    paths = [*SKIP, *(f":(exclude){path}" for path in exclude)]
    found: list[str] = []
    for sha in _git("rev-list", "--abbrev-commit", *commits, "--").split():
        places = {"author or committer": _git("show", "-s", "--format=%an%n%ae%n%cn%n%ce", sha).split("\n")}
        places["message"] = _git("show", "-s", "--format=%B", sha).split("\n")
        diff = _git("show", "--format=", "--unified=0", sha, "--", ".", *paths)
        places["added text"] = [line[1:] for line in diff.split("\n") if line.startswith("+")]
        for place, lines in places.items():
            kinds = {kind for line in lines for kind in findings(line)}
            found += [f"commit {sha}: {kind} in {place}" for kind in sorted(kinds)]
    return found


def main(env: Mapping[str, str]) -> int:
    """Print every finding; return 1 if there is one."""
    exclude = [line.strip() for line in env.get("EXCLUDE", "").splitlines() if line.strip()]
    found = scan(env.get("BASE", ""), env.get("HEAD") or "HEAD", exclude)
    for line in found:
        print(f"contact-data: {line}")
    if found:
        print("Remove it from the commit, or use an example.org address or your GitHub noreply address.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(os.environ))
