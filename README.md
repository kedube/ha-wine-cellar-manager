# Wine Cellar Manager

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![GitHub Release](https://img.shields.io/github/v/release/kedube/ha-wine-cellar-manager)](https://github.com/kedube/ha-wine-cellar-manager/releases)
[![CI](https://github.com/kedube/ha-wine-cellar-manager/actions/workflows/release_app.yml/badge.svg)](https://github.com/kedube/ha-wine-cellar-manager/actions/workflows/release_app.yml)
[![License](https://img.shields.io/github/license/kedube/ha-wine-cellar-manager)](LICENSE)

A Home Assistant integration and dashboard card for managing one or more wine cellars locally. Each cellar is drawn the way it is physically laid out, shelf by shelf and row by row, so you can find a bottle by where it sits. Optionally, an AI can read a label or barcode photo and fill in the bottle details for you: any AI you have set up in Home Assistant, or Google Gemini with your own API key.

![Wine Cellar](images/main_image.png)

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Adding the card](#adding-the-card)
- [Features](#features)
- [Views](#views)
- [Notes](#notes)
- [Known issues and to do](#known-issues-and-to-do)
- [Development](#development)
- [Credit](#credit)
- [License](#license)

## Requirements

- Home Assistant 2025.2.0 or newer (the first release whose dependencies the Gemini library can install alongside)
- [HACS](https://hacs.xyz/) (for the recommended installation method)
- Optional: an AI to read label and barcode photos, either one set up in Home Assistant (see [Using an AI from Home Assistant](#using-an-ai-from-home-assistant); needs Home Assistant 2025.8 or newer) or Google Gemini with your own API key (see [Obtaining a Gemini API key](#obtaining-a-gemini-api-key))

## Installation

### HACS (recommended)

This integration is not in the HACS default store, so add it as a custom repository.

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kedube&repository=ha-wine-cellar-manager&category=integration)

Or add it manually:

1. In Home Assistant, open **HACS**.
2. Open the three-dot menu in the top right corner and select **Custom repositories**.
3. Enter `https://github.com/kedube/ha-wine-cellar-manager` as the repository and select **Integration** as the type, then select **Add**.
4. Search for **Wine Cellar Manager** in HACS, open it, and select **Download**.
5. Restart Home Assistant.

### Manual

1. Download `wine_cellar_manager.zip` from the [latest release](https://github.com/kedube/ha-wine-cellar-manager/releases/latest).
2. Unzip it into your Home Assistant `config/custom_components/` folder, so that you end up with `config/custom_components/wine_cellar_manager/manifest.json`.
3. Restart Home Assistant.

## Configuration

### Add the integration

[![Open your Home Assistant instance and start setting up Wine Cellar Manager.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wine_cellar_manager)

Or add it manually:

1. Go to **Settings** > **Devices & services**.
2. Select **Add integration** and search for **Wine Cellar Manager**.
3. Enter a title for the integration (or keep the default) and select **Submit**.

The integration registers the dashboard card automatically, so there is no separate frontend resource to install. If you added `/wine-cellar-manager-frontend/wine-cellar-card.js` as a dashboard resource yourself (**Settings** > **Dashboards** > **Resources**), you can remove it. Leaving it in place does no harm.

### Options

To choose the AI that reads labels, go to **Settings** > **Devices & services** > **Wine Cellar Manager** and select **Configure**.

| Option | Default | Description |
| --- | --- | --- |
| AI for reading labels | *(empty)* | An AI Task entity of Home Assistant. Shown once Home Assistant has one that can read images. When it is empty, the Gemini API key is used. |
| Gemini API key | *(empty)* | Used for label and barcode analysis when no Home Assistant AI is selected. |
| Gemini model | `gemini-3.6-flash` | Gemini model used for analysis. Leave as is: the integration then uses the recommended model, and moves to a new one when an update changes the recommendation. A model you enter yourself is kept. |
| Website for barcode lookups | `saq.com` if Home Assistant's currency is CAD, otherwise `go-upc.com` | Where the AI starts looking for the wine behind a barcode, before the rest of the web. |

`gemini-3.6-flash` is the most robust model for this use, includes free daily tokens (enough to build a reasonable cellar), and works better than newer models whose free tiers are limited to their "lite" variants. The integration hasn't been tuned for other models.

### Using an AI from Home Assistant

Any integration that adds an [AI Task](https://www.home-assistant.io/integrations/ai_task/) entity able to read images works, such as OpenAI, Anthropic (Claude), Google Gemini, Ollama, OpenRouter, or Home Assistant Cloud:

1. Set up the AI's integration in **Settings** > **Devices & services**, and check that it has an AI Task entity (some integrations let you add one with **Add AI task**).
2. Open the Wine Cellar Manager [options](#options) and pick that entity under **AI for reading labels**.

The model, the API key, and any costs or limits are those of that integration. With Ollama, choose a model that supports images.

Looking up the wine behind a barcode needs an AI that searches the web. OpenAI and Anthropic have a web search setting on their AI Task; turn it on. An AI that cannot search (Ollama, or Google Gemini through Home Assistant, whose AI Task has no search setting) finds no wine for a barcode, but still reads labels. The Gemini API key option always searches with Google.

Photograph the label rather than the barcode when you can: it is faster, and it shows the vintage. The same barcode is often used for several vintages, so a barcode lookup leaves the vintage and the drinking window empty for you to fill in.

Reading a label takes a few seconds; a barcode lookup can take up to a minute, because the AI searches several pages. If either fails, the note in the sheet says why, and so does the Home Assistant log. If barcodes are often not found, raise the number of web searches your AI's integration allows per request.

### Obtaining a Gemini API key

You only need a key if you don't use an AI from Home Assistant.

A Gemini API key works with any model, though some models may require payment information. `gemini-3.6-flash` is free with daily limits, which is enough for Wine Cellar Manager. Like any AI, it can hallucinate or return wrong information, so review what it fills in.

Getting a key is free and takes a few minutes in Google AI Studio:

1. Go to [Google AI Studio](https://aistudio.google.com/welcome) and sign in with your Google account.
2. Accept the Terms of Service if this is your first time using the platform.
3. Select **Get API key** in the left-hand sidebar.
4. Select **Create API key**.
5. Select or create a Google Cloud project when prompted, then select **Create key**.
6. Copy the key, store it securely, and paste it into the integration [options](#options).

## Adding the card

The card works best on its own dashboard using the **Panel** layout (a single card that fills the view). In other views (sections, masonry) it takes the full width and scrolls with the page.

1. Create a new dashboard, then edit its view and set the view type to **Panel (single card)**.
2. Select **Add card** > **Manual**.
3. Paste the following and select **Save**:

```yaml
type: custom:wine-cellar-card
```

### Card options

| Option | Values | Default | Description |
| --- | --- | --- | --- |
| `background` | `wood` | Theme | By default the card follows your Home Assistant theme, light or dark. Set to `wood` to use a wood texture background instead. |
| `interior` | `theme` | Lit | By default every cabinet is drawn as a lit wine fridge (dark back wall, LED-lit shelves, wooden floor) in both light and dark themes. Set to `theme` to keep your Home Assistant theme colors inside the cabinets. |
| `empty_rows` | `condensed` | Full size | By default an empty position is a full-size outline in both rows, so every shelf keeps its shape. Set to `condensed` to draw a row that holds no bottles (front or back) as a strip of low "+" outlines, so shelves take less room. |

```yaml
type: custom:wine-cellar-card
background: wood
interior: theme
empty_rows: condensed
```

## Features

- **Unlimited cellars**, each with its own name and a cabinet frame finish (graphite, bordeaux lacquer, oak, olive, azure, slate, or brushed steel), so cellars are easy to tell apart. The cellar builder shows a live preview while you set up the shelves.

  ![Cellar builder](images/add_cellar.png)

- **Per-shelf layout**: each shelf can have a front and/or back row and its own number of bottles per row, and can be named individually. This matches cellars that have, for example, sliding racks at the top and fixed shelves at the bottom.

  ![Rows with different characteristics](images/different_rows.png)

- **Shared label images**: identical bottles (same name, producer, and vintage) share a single label image on disk, so cloning or adding similar wines doesn't duplicate files. Each vintage keeps its own label.

- **Detailed bottle records**. Only the name is required:
  - name
  - label image (JPG, PNG, WEBP, or GIF)
  - type (red, white, sparkling, rosé, orange, sweet, or other)
  - varietals (complex blends are shown as "Blend" in the Cellar view)
  - vintage
  - producer
  - region
  - country
  - start and end of the aging period
  - price
  - serving temperature
  - alcohol content
  - personal rating
  - personal notes
  - link (defaults to SAQ.com, but any URL can be used)

- **Four views**: Cellar, Compact, All Bottles, and Statistics.

- **Languages**: the card, setup screens, sensor names, and action follow your Home Assistant language and ship with English, German, French, Dutch, Spanish, Simplified Chinese, Italian, Polish, and Portuguese. Other languages fall back to English.

## Views

### Cellar view

![Cellar view](images/main_view.png)

This is the default view. It shows every cellar the way it is physically laid out, with useful information about each bottle. Each cellar is drawn as a lit wine fridge seen at eye level, with a frame in the cellar's finish. Its header shows how full it is (for example `28 / 40`), and the pencil button at the top right edits it.

Shelves appear in the order set within the cellar. Each shelf is a compartment with an LED strip, a wooden floor and a wooden lip at the front that carries the number of each front position.

- On shelves with two rows, the back row stands behind the front row, and both rows are drawn the same way: same size, in full view, with every detail. On a staggered shelf the back row sits half a position to the side, in the gaps between the front bottles, the way a real rack holds them.
- Empty positions are faint bottle outlines with their number, in both rows. Tap one to add a bottle there. To save room, the `empty_rows: condensed` [card option](#card-options) draws a row that holds no bottles, front or back, as a strip of low "+" outlines.
- On a phone, a cellar wider than the screen scrolls sideways. It starts at position 1 and remembers where you left it, and edge fades and "‹ n / n ›" chips show how many bottles are out of view.

Each bottle card shows the bottle drawn in its style (Bordeaux, Burgundy, Champagne, a tall Alsace/Riesling bottle, a half bottle for sweet wines, or a Port bottle) in the color of its type. With a label photo, the whole label is shown, never cropped, with a small bottle in the corner. Under it come a status chip with the drinking window, the name, the producer, the vintage and grape (or region for France), and the rating. Identical bottles show a ×N badge, and hovering a bottle outlines every other bottle of the same wine. A bottle with no type or details shows a dashed "?" bottle and a **Needs details** chip.

The status chip pairs a symbol with a color, so it never relies on color alone:

- **◷ Too young** (violet)
- **✓ Ready** (green)
- **★ At peak**: the current year is the last year of the aging period (amber)
- **! Past peak** (red)
- **– No window**: the aging period is not set

The status chips next to the search repeat these symbols with the number of bottles in each state, and filter by them (see [Filters](#filters)).

Individual cards can be dragged and dropped at will. Bottles can be moved to an empty slot or swapped; the slot under the pointer is highlighted before you let go. It also works in the Compact view.

![Moving a bottle](images/drag_drop.png)

A bottle can also be moved without dragging: tap **Move** in the Bottle view (in the "…" menu on phones, or when the buttons don't fit), long-press a bottle on a touch screen, or press M on a focused bottle. The bottle lifts, every free slot becomes a target, and a banner says "Tap an empty slot, or a bottle to swap". With the keyboard, the arrow keys go from slot to slot, Enter drops and Escape puts it back. After every move or swap, including one made by drag and drop, a toast offers **Undo**. It stays while you hover or focus it, and Ctrl/Cmd+Z (outside text fields) runs it.

![Bottle view](images/bottle.png)

Clicking on a card opens the Bottle view. Its header shows the wine's type, producer, name, vintage and origin, its drinking-window status and its rating. Below, the bottle is shown wearing its label next to the full label photo (tap it to open the photo), or with an **Add label photo** button when there is none.

The location block shows where the bottle is (cellar, shelf, front or back row, position), a small cabinet with the shelf highlighted, and a top view of that shelf. For a back-row bottle it names the bottle in front of it, for example "Behind Barolo (front, position 1) — move it first". It also says how many bottles of this wine you have, with **Find all** to search for every one of them. The drinking-window timeline and the remaining details follow.

- **Show in cellar** closes the view and brings the bottle into view in the Cellar view.

- **Delete** removes the bottle and all its information, after a confirmation inside the window (it cannot be undone).
- **Consume** removes the bottle from the cellar at once and keeps its information in the history, so it can be reused if a similar bottle is added later. A message offers **Undo** (Ctrl/Cmd+Z works too), which puts the same bottle back in its slot. Later, **Recently enjoyed** in Statistics can still put it back. If its slot has been filled since, the bottle stays in the history.
- **Edit** opens the edit window (see below).
- **Copy** temporarily keeps the bottle data in memory and closes the view. A banner confirms the copy and every empty slot pulses; clicking one copies all the fields into that slot, making it quick to add a second similar bottle. The copy can be cancelled from the banner, and expires after 10 minutes.

On phones, Show in cellar, Copy and Delete are in the "…" menu next to Consume and Edit.

![Add and edit sheet](images/edit_bottle.png)

**+ Bottle**, or a tap on an empty slot, opens the Add sheet. The sheet starts with the label: on a phone this is a step of its own (**Take photo**, **Choose from library**, **Type it instead** or **Scan barcode**); on a computer, upload a label photo or drop an image on it. The photo is shrunk in the browser (to about 1600 px) before it is uploaded. When an AI is set up, the label is read straight away: the fields it may fill shimmer while it reads, and you can keep typing, because only fields that are still empty get filled. Filled fields carry an "AI" mark, and a note offers Undo. Pressing Save while the photo is still uploading waits for it, so the bottle is saved with its picture. In the Home Assistant app for Android or iPhone, **Scan barcode** opens the app's own scanner, which reads the barcode on the spot, even when Home Assistant is on a plain `http://` address; it skips QR codes. In a browser it takes a photo of the barcode, which the AI reads for its digits. The AI then searches the web (starting with the [website you chose](#options)) for the wine sold under that barcode. Only a wine found on a web page fills the sheet; when none is found the sheet says so rather than guessing. A barcode photo is deleted afterwards to save storage.

The name, producer, vintage and type (color chips) come first. Region, country, grape, price, the drinking window (with a live timeline and status), rating (tap the stars), notes, serving temperature, alcohol, barcode and product link are under **More details**. Typing a name suggests wines already in your cellar or drunk before ("2 in cellar", "Had before"); picking one fills the empty fields and marks them "From cellar", with Undo. Only the name is required, and errors appear next to their field.

**Where it goes** is a small drawing of the cellar in its frame finish. Chips switch cellars and show how many slots are free. The next free slot is already chosen; tap any free slot to change it, and taken slots show which wine is there. On long rows the slots get smaller and the shelves scroll sideways inside the drawing. **How many bottles** adds several identical bottles at once: they fill the next free slots in order, numbered in the drawing, and the button reads "Save 3 bottles". If one of those slots is taken in the meantime, the next free one is used; if the cellar runs out of room, the sheet stays open for the bottles left. **Save & add another** saves and keeps the sheet open, cleared, on the next free slot. A toast confirms where the bottles went, with a View button, and the new bottles pulse on their shelf.

Editing a bottle uses the same sheet, with Replace, Rotate, Remove and Read label for the photo. Closing a sheet with changes (X, Cancel, Escape or a tap outside) asks first.

### Compact view

![Compact view](images/compact_view.png)

The Compact view has all the features of the Cellar view. The only difference is that each cellar is shown as if looking into an open wine fridge: every bottle is a glass bottle end on a wire rack, colored by wine type and circled by its aging status color, with the status symbol in the middle. Back-row bottles are smaller and darker, staggered behind the front ones. Hovering a bottle shows its name, producer, vintage, status and where it is. When a search finds only a few bottles, they pop forward. It is particularly useful on mobile or for a denser overview of several cellars. If the screen allows it, the card puts cellars side by side. This view is closer to what is typically seen in a cellar manager app.

### All Bottles

![All Bottles](images/all_bottles.png)

A list of all current bottles. Each row shows the label photo (or the bottle drawn in its style), the wine and its producer, where it is (cellar › shelf › row #position) with a button that shows it in the cellar, the vintage, region or grape, the rating, the drinking window with its status symbol, and the price.

- Click a column header to sort by name, producer, location, vintage, region or grape, rating, drinking window (most urgent first: past peak, at peak, ready, too young) or price. Bottles missing that value always go last.
- Rows are grouped by wine type. Sorted by location, they are grouped by cellar and listed in the order they sit on the shelves.
- The search and filters apply as you type, and the title says how many bottles match (for example "7 of 43 bottles").
- On phones and narrow panels, the rows become cards with a Sort menu and a direction button.

Clicking a bottle opens the same Bottle view as the Cellar and Compact views.

### Statistics

![Statistics](images/stats.png)

A "what to drink" report on the current inventory:

- **Summary**: number of bottles and free slots, different wines and producers, average age and oldest vintage, and total value with the value per bottle (hidden when no bottle has a price).
- **Drinking window**: how many bottles are inside their drinking window each year, from this year to ten years ahead, by wine type. This year is highlighted.
- **Drink now**: the bottles at or past their peak, most urgent first, with where each one is.
- **Distribution by type** and **Top countries of origin**: click a type or a country to see those bottles in All Bottles.
- **Recently enjoyed**: the last bottles you consumed, with **Put back** to return one to its slot.

### Header controls

The first row of the header switches between the four views (the arrow keys move between them), shows how many bottles you have and how many slots are free, and offers three buttons:

- **+ Bottle**: opens the Add window on the next free slot (cellars in order, shelves top to bottom, front row before back). If every slot is taken, the header says so instead.
- **+ Cellar**: opens the cellar builder, which is also used to edit a cellar (pencil button). It shows a live preview of the cabinet. Pick the frame finish (Graphite, Bordeaux lacquer, Oak, Olive, Azure, Slate or Brushed steel) and the cellar's position among your cellars. A new cellar can start from a template (Wine fridge 8 × 6, Staggered rack 5 × 6 + 5 behind, Open rack 4 × 8). Each shelf has a name, −/+ steppers for its front and back slots (up to 24; they can't go below a slot that holds a bottle), how many bottles it stores, and up/down arrows to reorder it. Remove is blocked, with the reason, while a shelf holds bottles. If Home Assistant refuses a save, the builder keeps every edit and says why next to Save.
- **Clean-Up**: analyzes the whole inventory and identifies possible duplicates (for instance, similar but not identical names, or misspelled varietals). For each case, it proposes a fix and lets you decide which entry to keep.

  ![Cleanup tool](images/cleanup.png)

### Filters

![Filters](images/filter.png)

The second row of the header holds the search, a **Filters** button and the status chips. They work in the Cellar, Compact and All Bottles views. While anything is active, matching bottles stay highlighted, the others fade, and **Clear all** resets everything.

- **Search**: filters as you type. Every word must match somewhere in the name, producer, varietal, region, country, vintage, type, cellar, shelf, row or notes, and accents are ignored (`chateau` finds `Château`). If no match is on screen, the first one scrolls into view. Press `/` to jump to the search box. Escape clears the words, and a second Escape clears the filters. With no match, the card suggests a close spelling ("Did you mean Barolo?").
- **Status chips**: each chip shows a status symbol and how many bottles it would show with the other filters, and several can be pressed together. **Drink now** shows bottles at their peak or past it. **Ready to drink** shows bottles inside their drinking window (Ready or At peak).
- **Filters**: wine type, country (different spellings of the same country are merged) and cellar. Active choices show as removable chips next to the status chips. On a phone, Filters opens from the bottom of the screen with a "Show N bottles" button.

While a search or filter is active, a strip under the header says how many bottles match and in how many cellars, and lists each one with its exact place (for example `Kitchen › Reds (shelf 3) › Back #1`). Click one to jump to the bottle. Enter and Shift+Enter in the search box step through the matches, and the down arrow moves into the list. Each cellar shows how many of its bottles match (cellars with none fade), and each shelf shows its own count.

### Layout details

- **Balanced shelves**: every shelf spans the full width of its cabinet and its rows are centered, so shelves of different sizes line up cleanly.
- **Mobile friendly**: cellars scale to the full screen width in portrait mode. A cabinet wider than the screen scrolls sideways as a whole, opens centered on its bottles, and keeps each shelf's name in view while scrolling.
- **Landscape and wide screens**: multiple cellars are shown side by side on mobile in landscape, tablets, or wider monitors when there is room.
- **Theme aware**: all surfaces, text, and accents come from the active Home Assistant theme, so the card follows light mode, dark mode, and custom themes.
- **Compact header**: the header stays anchored on larger screens. On phones it is shorter, and while you scroll only the search row stays pinned at the top.
- **Scroll position**: your scroll position is kept after minor interface refreshes.
- **Keyboard support**: bottles and empty slots can be reached with Tab and opened with Enter or Space. Windows keep keyboard focus inside them, close with Escape, and return focus to where you were. Closing a window with unsaved changes asks first. Moving a bottle works from the keyboard (M, arrow keys, Enter, Escape), and the slot picker in the Add sheet is one Tab stop driven by the arrow keys. The view tabs and the search results under the header also move with the arrow keys.

## Notes

- **Currency**: prices are shown in the currency set in Home Assistant (**Settings** > **System** > **General**), and the AI is asked for prices in that currency. Prices you already saved are not converted.
- **Label photos**: photos are stored in `<config>/www/wine_labels`, which Home Assistant serves at `/local/wine_labels/` without a login (the file names are random, so they can't be guessed). Photos uploaded but never saved with a bottle (a sheet closed without saving, a failed barcode scan) are deleted after a day. Other files you put in that folder are left alone. The photos also appear in Home Assistant's media browser, under **Wine Cellar Manager**.
- **Read-only users**: users in Home Assistant's read-only group see the card without the controls that change the cellar: they can't add, edit, move, or delete anything, upload photos, or use the AI.
- **Several devices**: every open dashboard updates when the cellar changes elsewhere (another phone, a tablet, an automation). A bottle or cellar form that was open meanwhile is not overwritten: saving it says the item was changed on another device, so reopen it to see the change.
- **Québec references**: the integration was originally built for personal use in Québec, Canada, so some features refer to the SAQ (Québec's provincial liquor retailer), such as the default bottle link and barcode lookups, which start at SAQ.com when the currency is CAD (see [Options](#options)).
- **Translations**: the integration was originally written in French and translated during development, so some wording quirks may remain.
- **AI-assisted code**: large parts of the code were debugged, optimized, and refactored with the help of AI tools.

## Known issues and to do

- Reading a barcode from a photo (in a browser) is not fully reliable yet, because of variations in image angle. The scanner of the Home Assistant app reads the bars directly instead.

Bugs and feature requests: [open an issue](https://github.com/kedube/ha-wine-cellar-manager/issues).

## Development

### Checks

The CI workflow runs on every pull request, every push to `main`, and weekly:

- **Hassfest**: Home Assistant's validation of the manifest, translations, and services.
- **HACS validation**: checks the repository meets HACS requirements.
- **Python lint**: [Ruff](https://docs.astral.sh/ruff/) with the rules in `ruff.toml`, a compile check, and a check that every file in `translations/` has the same keys as `strings.json`.
- **Tests**: the backend tests in `tests/`, run with Home Assistant's [pytest-homeassistant](https://pypi.org/project/pytest-homeassistant/) against the Home Assistant version pinned in `requirements_test.txt`. They also run against the oldest supported Home Assistant (the minimum in `hacs.json`) with the oldest `google-genai` that `manifest.json` allows.
- **Dashboard card**: a JavaScript syntax check, and a check that `dist/` matches the card in `custom_components/wine_cellar_manager/frontend/`.

To run the local checks before pushing:

```sh
uvx ruff@0.16.8 check
python3 scripts/check_translations.py
node --check custom_components/wine_cellar_manager/frontend/wine-cellar-card.js
pip install -r requirements_test.txt  # once, preferably in a virtual environment
pip install $(python3 scripts/ai_task_requirements.py)  # once, after the line above
python3 -m pytest
```

### Releases

Releases are made by hand; pushing to `main` only runs CI. To publish one, open **Actions › Release › Run workflow** on GitHub, keep the `main` branch, and pick the version bump (patch, minor or major). Or, with the GitHub CLI:

```sh
gh workflow run release_app.yml -f bump=patch
```

The workflow runs CI and then, if it passes:

1. bumps the version from the latest tag;
2. writes the new version to `manifest.json`, commits it, and tags it;
3. publishes a GitHub release with `wine_cellar_manager.zip` attached, holding every change to the integration since the last release.

It stops without releasing when nothing in `custom_components/` or `hacs.json` has changed since the last release, or when something is pushed to `main` while it runs; in that case, run it again. Pull before pushing again, as each release adds a version commit to `main`. CI fails if `dist/wine-cellar-card.js` differs from the card in `custom_components/wine_cellar_manager/frontend/`, so copy it over after editing the card.

## Credit

Wine Cellar Manager was originally created by [bernarddery](https://github.com/bernarddery) as [Wine-Cellar-Manager](https://github.com/bernarddery/Wine-Cellar-Manager). This project builds on that work.

## License

Released under the [MIT License](LICENSE). The original author's copyright notice is retained as the license requires.
