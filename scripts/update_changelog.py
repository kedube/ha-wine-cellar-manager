#!/usr/bin/env python3
"""Turn the "Unreleased" section of CHANGELOG.md into the section of a release.

Run by .github/workflows/release_app.yml: update_changelog.py <version>

- With entries under "## Unreleased", that heading becomes "## <version> — <date>".
- Without any, the section is written from the commit subjects since the last
  release, so that no release is missing from the changelog.

Either way, an empty "## Unreleased" stays at the top for the next change.
Prints "rotated", "generated", or "kept" when the version has a section already.
"""

from __future__ import annotations

import datetime
import re
import subprocess
import sys
from pathlib import Path

RELEASE_TAG = re.compile(r"\d+\.\d+\.\d+")
# The commits the release workflow makes itself.
RELEASE_COMMIT = re.compile(r"Release \d+\.\d+\.\d+( \[skip release\])?")
# Only the heading on a line of its own, not a text that mentions it.
UNRELEASED = re.compile(r"^## Unreleased[ \t]*\n(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
FIRST_SECTION = re.compile(r"^## ", re.MULTILINE)
NO_CHANGES = "- No changes to the integration itself."


def rotate_changelog(
    text: str, version: str, today: str, commit_subjects: list[str]
) -> tuple[str, str]:
    """Return the changelog with a section for the version, and how it was made.

    The commit subjects are used only when nothing is under Unreleased.
    """
    if re.search(rf"^## {re.escape(version)}(?![\d.])", text, re.MULTILINE):
        # An earlier run got as far as this.
        return text, "kept"
    match = UNRELEASED.search(text)
    if match and match[1].strip():
        body, outcome = match[1].strip("\n"), "rotated"
    else:
        body = "\n".join(f"- {subject}" for subject in commit_subjects) or NO_CHANGES
        outcome = "generated"

    section = f"## Unreleased\n\n## {version} — {today}\n\n{body}\n\n"
    if match:
        return text[: match.start()] + section + text[match.end() :], outcome
    if first := FIRST_SECTION.search(text):
        return text[: first.start()] + section + text[first.start() :], outcome
    return f"{text.rstrip()}\n\n{section.rstrip()}\n", outcome


def git(*args: str) -> str:
    """Return what a git command prints."""
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def previous_release(version: str) -> str | None:
    """Return the tag of the latest release other than this version."""
    tags = git("tag", "--sort=-v:refname").splitlines()
    return next((tag for tag in tags if RELEASE_TAG.fullmatch(tag) and tag != version), None)


def commits_since(tag: str | None) -> list[tuple[str, str]]:
    """Return the (short hash, subject) of each commit since a tag, the newest first.

    Merges and the release workflow's own commits are left out.
    """
    log = git("log", "--no-merges", "--format=%h %s", f"{tag}..HEAD" if tag else "HEAD")
    commits = [tuple(line.split(" ", 1)) for line in log.splitlines() if " " in line]
    return [(sha, subject) for sha, subject in commits if not RELEASE_COMMIT.fullmatch(subject)]


def main() -> int:
    """Update the changelog in the current directory."""
    if len(sys.argv) != 2 or not RELEASE_TAG.fullmatch(sys.argv[1]):
        raise SystemExit("usage: update_changelog.py <major.minor.patch>")
    version = sys.argv[1]
    path = Path("CHANGELOG.md")
    subjects = [subject for _, subject in commits_since(previous_release(version))]
    text, outcome = rotate_changelog(
        path.read_text(encoding="utf-8"), version, datetime.date.today().isoformat(), subjects
    )
    path.write_text(text, encoding="utf-8")
    print(outcome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
