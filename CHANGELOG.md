# Changelog

What changed in each release of Wine Cellar Manager. To see which version you have, go to **Settings** > **Devices & services** > **Wine Cellar Manager**.

*For contributors:* add what users will notice under **Unreleased**, as part of each change. The [release workflow](CONTRIBUTING.md#releases) moves it to the new version and publishes it with the release. Keep each entry on one line, because release pages show every line break.

## Unreleased

## 2.7.3 — 2026-12-29

### Changed

- **Label photos need a login.** Anyone who could reach your Home Assistant and knew the address of a label photo could open it. Photos are now only shown to users who are logged in. Those you already have are moved from `www/wine_labels` to `wine_cellar_manager/labels` in your configuration folder when Home Assistant restarts.
- **Links to `/local/wine_labels/` stop working.** If you use a label photo elsewhere, such as in another card, put a copy of it in your `www` folder and use that instead.
- **Make a backup before you update** if you might go back to an older version. Older versions can't show the photos once they are moved, so you would need that backup.

## 2.7.2 — 2026-12-25

### Fixed

- **Details from an AI come in your language.** The country, region, grape and notes are now written in the language of the card, where they could be in English before.
- **A country counts once.** Bottles from "Italy", "Italien" and "Italia" are now one country in the filters and Stats.
- **Prices follow your Home Assistant profile.** They use its language and number format instead of those of the browser, and the short currency sign, such as `$` instead of `CA$`.
- **Serving temperature in °F.** It is shown and entered in °F if your Home Assistant uses it. Temperatures you already saved are converted.
- **Error messages in your language.** This includes problems with the AI, such as a used-up limit or a refused key, and the errors of actions and of the to-do list.
- **Undo keeps your own photo.** If you added a photo after picking a wine you already have, **Undo** no longer removes it.
- **A photo is only shown turned once it is saved that way.** If the upload fails, you now see the photo as it still is.
- **A bottle is added once.** Pressing Ctrl+Enter (or Cmd+Enter) twice while a bottle is saved no longer adds it twice.
- **Copied bottles go where you paste them.** A copy of a bottle that is stored elsewhere or on its way now takes the slot you select.
- **A slow delete leaves other forms alone.** A form you open while a bottle or cellar is still being deleted stays open.
- **Nothing is lost while the options are saved.** An import or another change that was still running could disappear later.
- **Odd AI answers.** A wine name with very many spaces or digits can no longer freeze Home Assistant.
- **Import limit.** The limit of 10,000 bottles now also counts the bottles of a wish list that you import into a cellar.
- **Your Gemini key stays private.** It is removed from Google's error messages before they are shown or logged.
- **Online pictures.** Short forms of addresses in your home network, such as `127.1`, are now refused as well.

## 2.7.1 — 2026-12-25

### Fixed

- **Tabs open at the top.** On a phone, a tab chosen after scrolling down no longer opens halfway down its page.
- **Cellar templates.** The names of the templates in the cellar builder no longer run over the edge of their tile.

## 2.7.0 — 2026-12-25

### Added

- **Tools page.** The wine list for guests, Clean-Up, import and export now have a [page of their own](docs/user-guide.md#tools), each with a line on what it does. It replaces the "…" menu at the top.
- **+ Cellar button.** Adding a cellar is now next to **+ Bottle**.

### Changed

- **Wish list tab.** The [wish list](docs/user-guide.md#wish-list) has its own tab and is no longer part of the Journal.
- **Compact is now a size.** The Cellars view has two buttons next to **Filters** to switch between large and [compact](docs/user-guide.md#compact-size). Your choice is remembered.
- **Better fit.** The top of the card adapts to the space it has and to the length of the words in your language. On phones, each tab has an icon.
- **Export in one step.** **Download CSV** on the Tools page saves the file right away.

## 2.6.1 — 2026-12-25

### Changed

- **Every detail in the Bottle view.** Selecting a bottle now [shows everything you know about it](docs/user-guide.md#the-bottle-view), so you no longer have to select **Edit** to look something up. The details come first, each with its name, and the map of the cellar is below them.
- **Add what is missing.** The Bottle view lists the details that are still empty. Select one to fill it in.

## 2.6.0 — 2026-12-25

After updating, restart Home Assistant and reload your dashboards.

### Drinking and choosing

- **Journal.** **Consume** now asks for your rating, a tasting note, the occasion and what happened to the bottle, all optional. The new [Journal](docs/user-guide.md#journal) view shows every bottle that left your cellars. You can search it, add a note later, or put a bottle back.
- **Suggestions for tonight.** [**What to open?**](docs/user-guide.md#what-should-i-open) suggests up to three of your own bottles by meal, type, price and drinking window. With an AI, describe what you want in your own words, and write down **Your taste** once for every suggestion.
- **Wish list.** Keep the wines to try or to buy again. The [wish list](docs/user-guide.md#wish-list) is also a to-do list in Home Assistant, so you have it on your phone in the shop.
- **Reminders and a calendar.** Home Assistant can tell you once a week or month which bottles to drink soon. Turn it on under **Reminders and alerts** in the [options](README.md#options). A new calendar shows when each wine is ready, and when your orders are due.

### Bottles and cellars

- **Bottles outside a cellar.** Keep track of cases [stored elsewhere](docs/user-guide.md#bottles-outside-a-cellar) and of orders on their way, and give them a slot when they arrive.
- **More details for each bottle.** Bottle size, purchase date, shop and best years. Ratings can have half stars, or be points out of 100 with the `rating` [card option](README.md#card-options).
- **Several bottles at once.** With **Select** in All Bottles, you can [edit, move, consume or delete](docs/user-guide.md#changing-several-bottles-at-once) many bottles together.
- **Import and export.** [Import](docs/user-guide.md#import-and-export) a list from CellarTracker, Vivino or a spreadsheet, with a preview before anything is added. Export your bottles, journal and wish list as a CSV file.
- **Wine list for guests.** [Print it](docs/user-guide.md#a-wine-list-for-your-guests) or save it as a PDF, with or without prices.
- **Temperature and humidity.** Choose [your own sensors](docs/user-guide.md#temperature-and-humidity) for each cellar, and get a message when it stays too warm, cold, dry or damp.

### Home Assistant

- **More entities.** [Sensors](README.md#entities) for the bottles to drink soon, ready, too young or past their window, for their total value and for those you drank this year. Each cellar is now a device, with its own bottles, free slots and climate.
- **Actions for automations.** [Add, consume, move and list bottles](README.md#actions), or get a suggestion on your phone every Friday.
- **Voice questions.** Ask an [AI voice assistant](README.md#asking-your-voice-assistant) "Which red should I open with a steak?". This needs Home Assistant 2026.8 or newer, and is off until you turn it on.
- **Card options in the visual editor.** You no longer need YAML to set them.

### Changed

- **Clearer drinking stages.** A bottle in the last year of its window is now **Drink soon**; it was **At peak**. **At peak** now means the best years you entered yourself, and **Past peak** is called **Past its best**.
- **Deleting a cellar keeps its history.** The bottles you drank from it stay in the journal.
- **"…" menu.** **+ Cellar** (now **New cellar**) and **Clean-Up** moved to the "…" menu at the top of the card.
- **Entity IDs.** `sensor.wine_stock_status` and `sensor.total_cellar_capacity` keep their IDs.

### Fixed

- **Links typed without `https://`.** An address such as `www.example.com` was dropped without a message. It is now saved as a link.

## 2.5.1 — 2026-12-25

- **Fill in with AI completes all your bottles of a wine.** Missing details are first taken from your other bottles of the same wine, and the AI is only asked for the rest. Saving can fill in the others too, so they no longer end up with different answers.
- **Make bottles of the same wine alike.** When they have different details, the edit sheet lists what differs and lets you choose what the others take over. See [Several bottles of the same wine](docs/user-guide.md#several-bottles-of-the-same-wine).

## 2.5.0 — 2026-12-25

- **Fill in with AI.** Type a wine's name, and the AI looks up what is missing, such as the region, grape, price and drinking window. It never changes what you typed. It works for bottles already in your cellar too.
- **Find a label picture online.** The AI looks for web pages about the wine, and you choose from their pictures. This is off until you turn on **Find label pictures online** in the [options](README.md#options).
- **Crop the label photos you added earlier.** Use **Crop to label** on one bottle, or go through all of them with **Label photos** in Clean-Up.

## 2.4.0 — 2026-12-24

- **One cellar at a time.** With more than one cellar, a row of tiles lets you switch between them, or swipe on a phone. Drop a bottle on a tile to move it to that cellar. The card opens where you left it.
- **Label photos are turned upright and cropped** to the label when an AI reads them. **Original photo** puts yours back.
- **New card options.** `cellar` shows a single cellar, for example on a tablet next to it, and `bottle_cards: short` fits more shelves on the screen.

## 2.3.2 — 2026-12-24

- **Links name the right website.** The button of a bottle's link always said "SAQ". It now shows the name of the site, and a long name no longer runs out of the window.
- **New documentation.** A shorter README, and a [user guide](docs/user-guide.md) for the card.

## 2.3.1 — 2026-12-24

- **Fixed an error when a reading fills in the wine type**, which came from the way Home Assistant's pages handle groups of buttons.

## 2.3.0 — 2026-12-23

- **Scan barcodes with the phone app.** **Scan barcode** opens the scanner of the Home Assistant app.
- **Better barcode lookups.** They start at a website you choose in the options: Go-UPC, or SAQ.com when your currency is CAD. The vintage and drinking window stay empty, because one barcode is used for several vintages.
- **Faster label readings.** They no longer search the web, so they take seconds.
- **Anthropic's Claude can read labels.** It refused every reading before. The sheet now says why a reading failed.

## 2.2.1 — 2026-12-23

- **Use any AI of Home Assistant to read labels**, not only Google Gemini. Select its AI Task entity in the options.

## 2.2.0 — 2026-12-01

- **Open cards stay current.** Each card updates when something changes on another device, and an outdated form can no longer save over a newer change.
- **Label photos load without a restart** after the first installation.
- **Barcode lookups search the web**, and say so when they find nothing instead of guessing.
- **Label photos are only shared between bottles of the same vintage.**
- **Read-only users** no longer see buttons they can't use.
- **Large photos are made smaller** before they are uploaded.
- **Requires Home Assistant 2025.2** or newer.

## 2.1.6 — 2026-11-16

- **Read-only users** can look at the cellar, but no longer change it or use the AI.
- **Unused label photos are deleted** after a day, such as those from a sheet closed without saving.
- **A bottle deleted on another device** no longer comes back when you save it.
- **Blends are read correctly**, such as "Cabernet-Sauvignon, Merlot".
- **A stalled request to Gemini** now ends after a minute.

## 2.1.5 — 2026-10-30

- **Works with Home Assistant 2026.11.**

## 2.1.4 — 2026-10-16

- **Safer storage.** When the data can't be read at startup, the integration tries again instead of starting with an empty cellar.
- **Label photos stay with their bottle.** Editing or merging bottles no longer renames or replaces a photo.
- **Clean-Up** no longer loses changes when it merges several spellings.
- **The Gemini API key** is hidden in the options, and can be cleared.
- **Three options were removed**: the two for the image folder and the one for demo enrichment.
- **Requires Home Assistant 2024.11** or newer.

## 2.1.3 — 2026-10-12

- **More translations.** Simplified Chinese is new, and sensor names and the action are translated too.

## 2.1.2 — 2026-10-11

- **The card loads by itself on every dashboard.** If you added it under **Resources** yourself, you can remove it there.

## 2.1.1 — 2026-09-29

- **Both rows of a shelf are drawn alike**, in full size, so the back row is no longer partly hidden.
- **New card option** `empty_rows: condensed` makes rows without bottles lower.

## 2.1.0 — 2026-09-29

- **New look.** Cellars are drawn as lit wine fridges, and bottles in the shape and color of their wine, with their label photo.
- **Photograph a label to add a bottle.** The photo is read by itself and only fills in empty fields. You can also add several bottles at once.
- **Move bottles without dragging**, with **Undo** after every move.
- **Cellar builder** with a live preview and templates.
- **Better search.** Results appear as you type and show the exact place of each bottle. Status chips and filters can be combined.
- **New All Bottles list and Stats report**, with a chart of your drinking windows.
- **Consume can be undone**, right away or later.

## 2.0.7 — 2026-09-24

- No changes to the integration itself.

## 2.0.6 — 2026-09-24

- No changes to the integration itself.

## 2.0.5 — 2026-09-24

- No changes you will notice; the code was tidied up.

## 2.0.4 — 2026-09-24

- Updated the documentation and the links to this repository.

## 2.0.3 — 2026-09-24

- **Prices use the currency of Home Assistant** instead of always CAD. Prices you already saved are not converted.

## 2.0.2 — 2026-09-24

- Updated the documentation.

## 2.0.1 — 2026-09-24

- Updated the documentation and its pictures.

## 2.0.0 — 2026-09-24

- **New design** that follows your Home Assistant theme, light or dark. Each cellar is drawn as a cabinet, and each bottle as a card with its label, vintage and drinking window.
- **Fixed buttons that did nothing**, such as those to scan a barcode photo or pick a label photo.
- **Changes made at the same moment are no longer lost.**
- **Security.** Uploads must be real images, links must be web addresses, and only files in the label photo folder can be deleted.
- **Faster** with many bottles.

Older versions are on the [releases page](https://github.com/kedube/ha-wine-cellar-manager/releases).
