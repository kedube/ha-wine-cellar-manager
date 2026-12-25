# Wine Cellar Manager

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![GitHub Release](https://img.shields.io/github/v/release/kedube/ha-wine-cellar-manager)](https://github.com/kedube/ha-wine-cellar-manager/releases)
[![CI](https://github.com/kedube/ha-wine-cellar-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/kedube/ha-wine-cellar-manager/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/kedube/ha-wine-cellar-manager)](LICENSE)

Keep track of your wine in Home Assistant. This integration and dashboard card draw each of your cellars the way it is laid out, shelf by shelf, so you can find a bottle by where it sits and see which ones to drink now.

Your data stays in Home Assistant. Optionally, an AI can fill in the details for you, from a photo of the label or just the name of the wine.

![Wine Cellar](images/main_image.png)

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Adding the card](#adding-the-card)
- [Using the card](#using-the-card)
- [Sensors and automations](#sensors-and-automations)
- [Your data](#your-data)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [Credit](#credit)
- [License](#license)

## Features

- **Any number of cellars**, each with its own shelves, one or two rows deep, and its own frame finish. Show them all, or switch between them.
- **Four views**: the cellars as they look, a compact version, a sortable list, and statistics.
- **Drinking windows**: see at a glance which bottles are too young, ready, at their peak or past it.
- **Fast entry**: read a label or a barcode with an AI, let it complete a wine you typed in (and all your bottles of it), copy a bottle, or add several at once. Label photos are turned upright and cropped by themselves, and the ones you added earlier can be cropped all at once.
- **Search and filters** that show exactly where each match is.
- **History** of the bottles you drank, to undo a mistake or reuse their details.
- **Works everywhere**: phones, tablets and computers, with touch, mouse or keyboard, in light and dark themes.
- **Languages**: English, French, German, Spanish, Italian, Dutch, Portuguese, Polish and Simplified Chinese, following the language of Home Assistant. Others fall back to English.

## Requirements

- Home Assistant 2025.2 or newer.
- [HACS](https://hacs.xyz/), for the recommended installation.
- Optional, to read labels and barcodes and to look up wines: an AI set up in Home Assistant (2025.8 or newer), or a Google Gemini API key.

## Installation

### HACS (recommended)

This integration is not in the HACS default store, so add it as a custom repository:

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kedube&repository=ha-wine-cellar-manager&category=integration)

Or add it by hand:

1. In Home Assistant, open **HACS**.
2. Open the three-dot menu in the top right corner and select **Custom repositories**.
3. Enter `https://github.com/kedube/ha-wine-cellar-manager` as the repository, select **Integration** as the type, then select **Add**.
4. Search for **Wine Cellar Manager** in HACS, open it, and select **Download**.
5. Restart Home Assistant.

### Manual

1. Download `wine_cellar_manager.zip` from the [latest release](https://github.com/kedube/ha-wine-cellar-manager/releases/latest).
2. Unzip it into the `custom_components/` folder of your Home Assistant configuration, so that you end up with `custom_components/wine_cellar_manager/manifest.json`.
3. Restart Home Assistant.

### Updating

Install the update in HACS, or replace the `wine_cellar_manager` folder with the one from the new release. Then restart Home Assistant and reload the pages that show the card.

## Configuration

### Add the integration

[![Open your Home Assistant instance and start setting up Wine Cellar Manager.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wine_cellar_manager)

Or add it by hand:

1. Go to **Settings** > **Devices & services**.
2. Select **Add integration** and search for **Wine Cellar Manager**.
3. Enter a title, or keep the default, and select **Submit**.

You add the integration once; it holds all your cellars. Next, [add the card](#adding-the-card) to a dashboard. The options below are only needed to use an AI.

### Reading labels with an AI

You can use either of these. Both read labels, look up barcodes, and complete a wine you typed in.

| | An AI from Home Assistant | A Gemini API key |
| --- | --- | --- |
| Works with | Any integration with an [AI Task](https://www.home-assistant.io/integrations/ai_task/) entity that can read images, such as OpenAI, Anthropic, Google Gemini, Ollama, OpenRouter or Home Assistant Cloud | Google Gemini only |
| Needs | Home Assistant 2025.8 or newer | A Google account |
| Barcode lookups | Only if the AI can search the web | Yes, with Google Search |
| Completing a typed-in wine | Yes; the price only if the AI can search the web | Yes, with Google Search |
| Finding label pictures online ([off by default](#options)) | Only if the AI can search the web | Yes, with Google Search |
| Cost and limits | Those of that integration | Free with daily limits for the recommended model |

An AI can be wrong or make things up, so check what it fills in.

#### Using an AI from Home Assistant

1. Set up the AI's integration in **Settings** > **Devices & services**, and check that it has an AI Task entity. In some integrations, you add one with **Add AI task**.
2. Open the Wine Cellar Manager [options](#options) and select that entity under **AI for reading labels**.

With Ollama, choose a model that supports images.

Barcode lookups need an AI that searches the web. For OpenAI and Anthropic, turn on web search in the settings of their AI Task. Ollama, and Google Gemini through Home Assistant, can't search: they read labels but find no wine for a barcode, no price for a wine you typed in, and no label pictures.

#### Using a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/welcome) and sign in with your Google account. Accept the terms of service if asked.
2. Select **Get API key** in the sidebar, then **Create API key**.
3. Select or create a Google Cloud project when asked, then select **Create key**.
4. Copy the key and paste it under **Gemini API key** in the Wine Cellar Manager [options](#options).

Keep the default model unless you have a reason to change it. The integration is tuned for `gemini-3.6-flash`, whose free daily limits are enough to build a reasonable cellar.

### Options

Go to **Settings** > **Devices & services** > **Wine Cellar Manager** and select **Configure**.

| Option | Default | Description |
| --- | --- | --- |
| AI for reading labels | *(empty)* | An AI Task entity of Home Assistant. Only shown when you have one that can read images. When it is set, the Gemini options are not used. |
| Gemini API key | *(empty)* | Used when no Home Assistant AI is selected. |
| Gemini model | `gemini-3.6-flash` | Leave as is to always use the recommended model, including when an update changes it. A model you enter yourself is kept. |
| Website for barcode lookups | `saq.com` if the currency of Home Assistant is CAD, otherwise `go-upc.com` | Where the AI starts looking for the wine behind a barcode, before the rest of the web. It starts there for a wine you typed in too, except at `go-upc.com`, which only knows barcodes. |
| Find label pictures online | Off | Adds **Find online** to a bottle's sheet, to choose a picture of the wine from web pages. See [Finding a picture online](docs/user-guide.md#finding-a-picture-online) and [Privacy](#privacy). |

Prices are shown, and asked from the AI, in the currency set in **Settings** > **System** > **General**. Changing the currency does not convert the prices you already saved.

## Adding the card

The integration loads the card by itself; there is no dashboard resource to add. The card works best alone in a view of the **Panel** type:

1. Create a dashboard, edit its view, and set the view type to **Panel (single card)**.
2. Select **Add card** and search for **Wine Cellar Card**. Or select **Manual** and paste:

   ```yaml
   type: custom:wine-cellar-card
   ```

3. Select **Save**.

In other view types, the card takes the full width and scrolls with the page.

### Card options

All options are optional, and set in the YAML of the card.

| Option | Value | Effect |
| --- | --- | --- |
| `cellar` | Name of a cellar | Shows only that cellar, for example on a tablet next to it. Search, statistics and counts are then about that cellar too. |
| `bottle_cards` | `short` | Draws lower bottle cards in the Cellars view, without the producer and the rating, so more shelves fit on the screen. |
| `background` | `wood` | Shows a wood texture behind the card, instead of the background of your theme. |
| `interior` | `theme` | Draws the inside of the cabinets in the colors of your theme, instead of as a lit wine fridge. |
| `empty_rows` | `condensed` | Draws rows without bottles as a low strip, so shelves take less room. |

```yaml
type: custom:wine-cellar-card
cellar: Kitchen
bottle_cards: short
empty_rows: condensed
```

If you rename the cellar, change it in the card too.

## Using the card

1. Select **+ Cellar**, name your cellar and set up its shelves, or start from a template.
2. Select **+ Bottle**, or tap an empty slot. Photograph the label or type the name of the wine, then save.
3. When you drink a bottle, open it and select **Consume**. It leaves the cellar and stays in your history.

The **[user guide](docs/user-guide.md)** covers everything else: the four views, scanning barcodes, moving bottles, search and filters, fixing misspelled names, and keyboard shortcuts.

## Sensors and automations

| Entity | State |
| --- | --- |
| `sensor.wine_stock_status` | Number of bottles in all your cellars |
| `sensor.total_cellar_capacity` | Number of slots in all your cellars, taken or free |

These are the default entity IDs; yours can differ, for example if you renamed them.

To be told when room is running out:

```yaml
alias: Wine cellar nearly full
triggers:
  - trigger: template
    value_template: >
      {% set capacity = states('sensor.total_cellar_capacity') | int(0) %}
      {% set bottles = states('sensor.wine_stock_status') | int(0) %}
      {{ capacity > 0 and capacity - bottles < 5 }}
actions:
  - action: persistent_notification.create
    data:
      title: Wine cellar
      message: Fewer than 5 free slots left.
```

### Event

`wine_cellar_manager_data_changed` is fired after every change to a cellar or a bottle. It carries no data; use it as a trigger to react to any change.

### Action

`wine_cellar_manager.rebuild_ready` refreshes every open card and fires the event above. It has no fields and changes no bottle.

You rarely need it, as cards refresh after every change. One use is a wall tablet that always shows the card: drinking statuses depend on the current year, and a card left open over New Year keeps the old ones until it refreshes.

```yaml
alias: Refresh wine statuses at New Year
triggers:
  - trigger: time
    at: "00:01:00"
conditions:
  - condition: template
    value_template: "{{ now().month == 1 and now().day == 1 }}"
actions:
  - action: wine_cellar_manager.rebuild_ready
```

## Your data

### Where it is stored

Everything is in your Home Assistant configuration folder, so a Home Assistant backup that includes your settings includes it too.

| Path | Contents |
| --- | --- |
| `.storage/wine_cellar_manager.data` | Cellars, bottles and history. Don't edit this file while Home Assistant is running. |
| `www/wine_labels/` | Label photos. They also appear in the media browser, under **Wine Cellar Manager**. |

Photos that were uploaded but never saved with a bottle are deleted after a day. Other files you put in that folder are left alone.

### Privacy

- **Without an AI**, the integration sends nothing to the internet.
- **With an AI**, that AI's provider receives the label photos you add, photos of barcodes taken in a browser, the barcode numbers to look up, and, when you select **Fill in with AI**, that wine's name, producer, vintage, type, varietal, region and country, along with your currency. Nothing else about your cellar is sent.
- **With "Find label pictures online" turned on**, selecting **Find online** sends the same details of that wine to the AI. Home Assistant then opens the web pages the AI names and downloads their pictures, so those websites see your internet address, as when you visit them yourself. It only opens public `https://` addresses, never devices in your home network.
- **Label photos can be opened without logging in** by anyone who can reach your Home Assistant and knows the address of the photo. The addresses contain a random part, so they can't be guessed.

### Users

Users in Home Assistant's read-only group can look at the cellar but can't change it, upload photos or use the AI. All other users can do everything.

### Removing the integration

1. Remove the card from your dashboards.
2. Go to **Settings** > **Devices & services** > **Wine Cellar Manager**, open the three-dot menu, and select **Delete**.
3. Remove **Wine Cellar Manager** in HACS, or delete its folder in `custom_components/`, and restart Home Assistant.

Your cellars and photos are kept, and come back if you add the integration again. To erase them for good, also delete the file and the folder listed [above](#where-it-is-stored).

## Troubleshooting

### The card shows "Custom element doesn't exist: wine-cellar-card"

Check that you restarted Home Assistant after the installation and [added the integration](#add-the-integration): installing it in HACS is not enough. Then reload the page without the browser cache. In the Home Assistant app, close and reopen it, or reset the frontend cache in its settings.

### The card looks the same after an update

Restart Home Assistant, then reload the page as above.

### "AI for reading labels" is missing from the options

It only appears when Home Assistant has an AI Task entity that can read images. See [Using an AI from Home Assistant](#using-an-ai-from-home-assistant).

### A label or barcode can't be read

The message in the sheet gives the reason, such as a wrong key or a used-up quota, and so does the Home Assistant log. A label takes a few seconds; looking up a barcode or a wine can take up to a minute.

### The AI finds nothing about a wine you typed in

Check the spelling, and add the producer: a name such as "Réserve" fits many wines. The drinking window needs the vintage, and the price needs an AI that can search the web.

### Bottles of the same wine have different details

Open the bottle that is right, select **Edit**, and choose what the others should take over. See [Several bottles of the same wine](docs/user-guide.md#several-bottles-of-the-same-wine).

### "Find online" is missing

Turn on **Find label pictures online** in the [options](#options). It also needs an AI, selected in the same place.

### "Find online" finds no pictures

Check the spelling, and add the producer and the vintage. The AI must be able to search the web. Some shops refuse visits from programs, so trying again can give other results.

### No wine is found for a barcode

Check that your AI can search the web. If lookups often fail, raise the number of web searches its integration allows per request, or try another [website](#options). Photographing the label works better, and also gives the vintage.

### A barcode photo is not recognized

Reading a barcode from a photo depends on the angle and is not fully reliable. Use the scanner of the Home Assistant app, or type the number.

### A photo format is not supported

The browser can't open that type of image. Use a JPEG or PNG.

### The add and edit buttons are missing

Your user is in Home Assistant's read-only group. See [Users](#users).

### Getting more details in the log

Add this to `configuration.yaml` and restart Home Assistant:

```yaml
logger:
  logs:
    custom_components.wine_cellar_manager: debug
```

If that doesn't help, [open an issue](https://github.com/kedube/ha-wine-cellar-manager/issues).

## Contributing

Bug reports, translations and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to set up the project, run the tests and make a release.

The integration was first written in French for a cellar in Québec, so some features refer to the SAQ, the liquor retailer of that province, and some wording may still sound translated. Corrections are welcome. Large parts of the code were debugged, optimized and refactored with the help of AI tools.

## Credit

Wine Cellar Manager was originally created by [bernarddery](https://github.com/bernarddery) as [Wine-Cellar-Manager](https://github.com/bernarddery/Wine-Cellar-Manager). This project builds on that work.

## License

Released under the [MIT License](LICENSE). The original author's copyright notice is retained as the license requires.
