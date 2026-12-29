# Contributing

Bug reports, translations and pull requests are welcome.

## Reporting a bug

[Open an issue](https://github.com/kedube/ha-wine-cellar-manager/issues) with:

- the versions of Wine Cellar Manager and Home Assistant;
- the browser or app you use, if the problem is in the card;
- what you did, what you expected and what happened;
- the related lines of the Home Assistant log (see [Troubleshooting](README.md#troubleshooting) for debug logging). Remove API keys and other private details first.

## How the code is organized

The integration is in `custom_components/wine_cellar_manager/`:

| File | Purpose |
| --- | --- |
| `__init__.py` | Setup: loads the data, serves the card, moves the label photos of older versions, cleans up unused photos daily |
| `storage.py` | The data: loading, validating, changing and saving cellars, bottles, journal, wish list and label photos |
| `drinking.py` | The drinking stage of a bottle, and which bottles are the same wine |
| `recommend.py` | What to open: the pairing rules, and the question for the AI |
| `transfer.py`, `export_view.py` | Reading and writing CSV files, and the download |
| `websocket_api.py` | The commands the card calls, and the clean-up of the AI's answers |
| `label_analysis.py` | The prompts and answer formats for the AI, shared by the two modules below |
| `ai_task_vision.py` | Asks an AI Task entity of Home Assistant |
| `gemini_vision.py` | Asks Google Gemini with the user's own API key |
| `lookup_site.py` | The website where a barcode lookup starts |
| `picture_search.py` | Downloads label pictures from the web pages an AI named; only opens public addresses |
| `label_view.py` | Hands out the label photos, only to users who are logged in |
| `media_source.py` | Lists the label photos in the media browser, and hands them to AI Task |
| `config_flow.py`, `options_flow.py` | The setup and options screens |
| `entity.py`, `sensor.py`, `binary_sensor.py`, `calendar.py`, `todo.py` | The entities, and the devices they belong to |
| `climate_watch.py`, `reminders.py` | Whether a cellar's climate is right, and the messages |
| `services.py`, `services.yaml` | The actions |
| `llm.py` | Lets an AI voice assistant look up the bottles; loaded by Home Assistant 2026.8 or newer |
| `strings.json`, `translations/` | The texts of the setup screens, entities, actions and messages |
| `frontend/wine-cellar-card.js` | The dashboard card: one plain JavaScript file, without a build step |

`dist/` holds a copy of `frontend/`.

The card loads all the data with one websocket command and works out statuses and statistics itself. Every change goes through a method of `WineCellarStore` in `storage.py`, which saves the data and then notifies the sensors, the open cards and the event bus.

## Setting up

The tests need Python 3.14, the version required by the Home Assistant release pinned in `requirements_test.txt`. From the root of the repository:

```sh
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements_test.txt
pip install $(python scripts/ai_task_requirements.py)  # after the line above
```

To try your changes, copy `custom_components/wine_cellar_manager/` to the `custom_components/` folder of a test Home Assistant. Restart it after changing Python files; after changing only the card, reload the page without the browser cache.

## Before you push

```sh
uvx ruff@0.16.8 check
python scripts/check_translations.py
node --check custom_components/wine_cellar_manager/frontend/wine-cellar-card.js
python -m pytest
```

If you changed anything in `frontend/`, update the copy in `dist/`, or CI fails:

```sh
cp custom_components/wine_cellar_manager/frontend/* dist/
```

## Changelog

If users will notice your change, add it to [CHANGELOG.md](CHANGELOG.md) under **Unreleased**. Say what they can do now or what works better, not how the code changed. A release publishes this section as its highlights, and HACS shows it to users with the update.

- Keep each entry on one line: release pages show every line break.
- Link to files by their path, such as `docs/user-guide.md#journal`. The release notes turn these into full links.

Leave out changes to tests, CI and documentation; the release notes list every commit anyway.

## Translations

Texts are in two places:

- **The card**: `WCM_TRANSLATIONS`, at the top of `wine-cellar-card.js`. Its language codes are lowercase (`zh-hans`). A missing text falls back to English. Keep placeholders such as `{name}` as they are. Texts with a count have one key per plural form: `_one` and `_other`, plus `_few` and `_many` in languages that need them, such as Polish.
- **Setup screens, entities, actions and messages**: `strings.json` holds the English source, and `translations/<language>.json` the translations. Every file needs exactly the same keys as `strings.json`, and `en.json` the same texts; `check_translations.py` checks the keys.

To add a language, add it in both places and to the list in the [README](README.md#features).

## Continuous integration

The [CI workflow](.github/workflows/ci.yml) runs on every pull request, on every push to `main`, and weekly:

| Job | What it checks |
| --- | --- |
| Hassfest | Home Assistant's validation of the manifest, translations and services |
| HACS validation | The requirements of HACS |
| Python lint | [Ruff](https://docs.astral.sh/ruff/) with the rules in `ruff.toml`, that the Python files compile, and the translation keys |
| Tests | `tests/`, against the Home Assistant version pinned in `requirements_test.txt` |
| Tests (oldest supported Home Assistant) | The same tests, against the oldest versions of Home Assistant and `google-genai` that are supported |
| Dashboard card | The JavaScript syntax, and that `dist/` matches `frontend/` |

Dependabot proposes new versions for the main tests. The oldest supported versions are changed by hand, together, in three places: `hacs.json`, `manifest.json` and the `tests-minimum` job in `ci.yml`.

## Releases

*For maintainers.* Releases are made by hand; pushing to `main` only runs CI. On GitHub, open **Actions** > **Release** > **Run workflow**, keep the `main` branch, and pick the version bump (patch, minor or major). Or use the GitHub CLI:

```sh
gh workflow run release_app.yml -f bump=patch
```

The workflow runs CI and, if it passes:

1. works out the new version from the latest tag;
2. writes it to `manifest.json`, and moves the **Unreleased** entries of [CHANGELOG.md](CHANGELOG.md) to a section for that version;
3. commits both to `main`, and tags that commit;
4. publishes a GitHub release with `wine_cellar_manager.zip` attached. Its text is that section of the changelog, the list of commits, and a link that compares it with the last release.

Read the **Unreleased** section before you start. If it is empty, the workflow fills the version's section with the titles of the commits.

It stops without releasing anything when:

- nothing in `custom_components/` or `hacs.json` has changed since the last release;
- something was pushed to `main` while it ran. Run it again.

Each release adds a commit to `main`, so pull before you push again.
