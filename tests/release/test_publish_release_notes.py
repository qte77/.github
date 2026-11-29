"""Notes extraction in publish-release.yml, run on fixture CHANGELOGs.

The awk program is read from the workflow file itself, so the test covers the code that runs. The
workflow publishes generated notes when the extracted text is empty, so "" below means "fall back".
"""

import pathlib
import re
import subprocess

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "publish-release.yml"
AWK_PROGRAM = re.compile(r"NOTES=\$\(awk -v v=\"\$VERSION\" '\n(.*?)\n\s*' \"\$CHANGELOG_PATH\"", re.S)

# Versions closed by `---` separators, an entry-less version, and a last block without a separator.
SEPARATED = """# Changelog

## [Unreleased]

---

## [0.3.2] - 2026-12-01

---

## [0.3.1] - 2026-11-29

### Fixed

- a fix

---

## [0.3.0] - 2026-03-29

### Added

- first
"""


def notes(version: str, changelog: str, tmp_path: pathlib.Path) -> str:
    match = AWK_PROGRAM.search(WORKFLOW.read_text(encoding="utf-8"))
    assert match, "notes awk program not found in publish-release.yml"
    path = tmp_path / "CHANGELOG.md"
    path.write_text(changelog, encoding="utf-8")
    result = subprocess.run(
        ["awk", "-v", f"v={version}", match.group(1), str(path)], capture_output=True, text=True, check=True
    )
    return result.stdout.rstrip("\n")  # Reason: the workflow's $(...) drops trailing newlines too.


def test_entries_drop_the_trailing_separator(tmp_path):
    assert notes("0.3.1", SEPARATED, tmp_path) == "\n### Fixed\n\n- a fix"


def test_entry_less_version_falls_back(tmp_path):
    assert notes("0.3.2", SEPARATED, tmp_path) == ""


def test_missing_heading_falls_back(tmp_path):
    assert notes("9.9.9", SEPARATED, tmp_path) == ""


def test_last_block_without_separator(tmp_path):
    assert notes("0.3.0", SEPARATED, tmp_path) == "\n### Added\n\n- first"


def test_changelog_without_separators(tmp_path):
    changelog = "## [1.1.0] - 2026-02-01\n\n- b\n\n## [1.0.0] - 2026-01-01\n\n- a\n"
    assert notes("1.1.0", changelog, tmp_path) == "\n- b"


def test_separator_inside_a_block_is_kept(tmp_path):
    changelog = "## [2.0.0] - 2026-03-01\n\n- a\n\n---\n\n- b\n\n---\n\n## [1.0.0] - 2026-01-01\n\n- c\n"
    assert notes("2.0.0", changelog, tmp_path) == "\n- a\n\n---\n\n- b"


def test_separator_with_trailing_space_is_dropped(tmp_path):
    changelog = "## [2.0.0] - 2026-03-01\n\n- a\n\n--- \n\n## [1.0.0] - 2026-01-01\n\n- c\n"
    assert notes("2.0.0", changelog, tmp_path) == "\n- a"


def test_crlf_separator_is_dropped(tmp_path):
    changelog = "## [2.0.0] - 2026-03-01\r\n\r\n- a\r\n\r\n---\r\n\r\n## [1.0.0] - 2026-01-01\r\n\r\n- c\r\n"
    assert notes("2.0.0", changelog, tmp_path).replace("\r", "") == "\n- a"
