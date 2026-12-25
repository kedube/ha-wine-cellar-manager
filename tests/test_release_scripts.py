"""The changelog, and the scripts that publish it with a release."""

import json
import subprocess
import sys
from pathlib import Path

import generate_release_notes
import pytest
import update_changelog

ROOT = Path(__file__).parent.parent
INTRO = "# Changelog\n\nAdd entries under **Unreleased**, not ## Unreleased.\n\n"
OLD = "## 1.2.0 — 2026-01-01\n\n- Old.\n"


def test_unreleased_becomes_the_release() -> None:
    text = f"{INTRO}## Unreleased\n\n### New\n\n- **A thing.**\n\n{OLD}"
    updated, outcome = update_changelog.rotate_changelog(text, "1.3.0", "2026-02-03", ["Unused"])
    assert outcome == "rotated"
    assert updated == (
        f"{INTRO}## Unreleased\n\n## 1.3.0 — 2026-02-03\n\n### New\n\n- **A thing.**\n\n{OLD}"
    )
    # Running it again changes nothing.
    assert update_changelog.rotate_changelog(updated, "1.3.0", "2026-02-04", []) == (updated, "kept")


@pytest.mark.parametrize("unreleased", ["", "## Unreleased\n\n"])
@pytest.mark.parametrize(("subjects", "body"), [
    (["Fix it", "Update CI"], "- Fix it\n- Update CI"),
    ([], update_changelog.NO_CHANGES),
])
def test_without_entries_the_commits_are_listed(unreleased: str, subjects: list[str], body: str) -> None:
    updated, outcome = update_changelog.rotate_changelog(
        INTRO + unreleased + OLD, "1.3.0", "2026-02-03", subjects)
    assert outcome == "generated"
    assert updated == f"{INTRO}## Unreleased\n\n## 1.3.0 — 2026-02-03\n\n{body}\n\n{OLD}"


def test_first_release_of_a_changelog() -> None:
    updated, _ = update_changelog.rotate_changelog("# Changelog\n", "1.0.0", "2026-01-01", ["Start"])
    assert updated == "# Changelog\n\n## Unreleased\n\n## 1.0.0 — 2026-01-01\n\n- Start\n"


def test_release_notes() -> None:
    changelog = (
        "## 1.3.0 — 2026-02-03\n\n- See [the guide](docs/user-guide.md#journal), [this](./README.md), "
        "[a site](https://example.com) and [below](#x).\n\n" + OLD
    )
    notes = generate_release_notes.release_notes(changelog, "1.3.0", "o/r", "1.2.0", [("abc1234", "Fix it")])
    assert notes == (
        "## Highlights\n\n"
        "- See [the guide](https://github.com/o/r/blob/1.3.0/docs/user-guide.md#journal), "
        "[this](https://github.com/o/r/blob/1.3.0/README.md), [a site](https://example.com) and [below](#x).\n\n"
        "## Commits\n\n- Fix it (abc1234)\n\n"
        "**Full Changelog**: https://github.com/o/r/compare/1.2.0...1.3.0\n"
    )
    assert generate_release_notes.changelog_section(changelog, "1.2") == ""
    assert generate_release_notes.release_notes("", "1.0.0", "o/r", None, []) == "Release 1.0.0.\n"


def test_a_release_from_start_to_end(tmp_path: Path) -> None:
    """What the release workflow runs, in a repository of its own."""
    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
            cwd=tmp_path, check=True, capture_output=True)

    def script(name: str, *args: str) -> str:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / name), *args],
            cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(f"{INTRO}## Unreleased\n\n- **A thing.**\n\n{OLD}", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "Release 1.9.0 [skip release]")
    git("tag", "1.9.0")
    git("tag", "1.10.0")
    git("tag", "nightly")
    git("commit", "-q", "--allow-empty", "-m", "Add a thing")

    assert script("update_changelog.py", "1.11.0") == "rotated"
    git("commit", "-qam", "Release 1.11.0")
    git("tag", "1.11.0")
    script("generate_release_notes.py", "1.11.0", "notes.md")
    notes = (tmp_path / "notes.md").read_text(encoding="utf-8")
    assert notes.startswith("## Highlights\n\n- **A thing.**\n\n## Commits\n\n- Add a thing (")
    assert "Release 1." not in notes
    assert notes.rstrip().endswith("/compare/1.10.0...1.11.0")


def test_the_changelog_is_ready_for_a_release() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    manifest = json.loads(
        (ROOT / "custom_components/wine_cellar_manager/manifest.json").read_text(encoding="utf-8"))
    assert update_changelog.UNRELEASED.search(changelog)
    assert generate_release_notes.changelog_section(changelog, manifest["version"])
