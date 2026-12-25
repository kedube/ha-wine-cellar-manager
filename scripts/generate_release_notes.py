#!/usr/bin/env python3
"""Write the text of a GitHub release.

Run by .github/workflows/release_app.yml, after update_changelog.py:
generate_release_notes.py <version> [output file]

The text has the version's section of CHANGELOG.md as its highlights, the commits
since the last release, and a link that compares the two.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from update_changelog import commits_since, previous_release

# A link to a file of the repository, such as docs/user-guide.md#journal.
RELATIVE_LINK = re.compile(r"\]\((?!https?://|mailto:|#)(?:\./)?([^)\s]+)\)")


def changelog_section(text: str, version: str) -> str:
    """Return what the changelog says about a version, without its heading."""
    match = re.search(
        rf"^## {re.escape(version)}(?![\d.])[^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    return match[1].strip() if match else ""


def absolute_links(markdown: str, repo: str, version: str) -> str:
    """Point links at the files as they were in that release.

    A relative link works in the changelog, but leads nowhere on a release page.
    """
    return RELATIVE_LINK.sub(rf"](https://github.com/{repo}/blob/{version}/\1)", markdown)


def release_notes(
    changelog: str, version: str, repo: str, previous: str | None, commits: list[tuple[str, str]]
) -> str:
    """Return the text of the release, in Markdown."""
    parts = []
    if highlights := absolute_links(changelog_section(changelog, version), repo, version):
        parts.append(f"## Highlights\n\n{highlights}")
    if commits:
        parts.append("## Commits\n\n" + "\n".join(f"- {subject} ({sha})" for sha, subject in commits))
    if previous:
        parts.append(f"**Full Changelog**: https://github.com/{repo}/compare/{previous}...{version}")
    return "\n\n".join(parts or [f"Release {version}."]) + "\n"


def main() -> int:
    """Write the notes for the version given on the command line."""
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: generate_release_notes.py <version> [output file]")
    version = sys.argv[1]
    previous = previous_release(version)
    notes = release_notes(
        Path("CHANGELOG.md").read_text(encoding="utf-8"),
        version,
        os.environ.get("GITHUB_REPOSITORY", "kedube/ha-wine-cellar-manager"),
        previous,
        commits_since(previous),
    )
    Path(sys.argv[2] if len(sys.argv) == 3 else "release_notes.md").write_text(notes, encoding="utf-8")
    print(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
