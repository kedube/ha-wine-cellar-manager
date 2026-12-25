# User guide

How to use the Wine Cellar Manager card. To install and configure it, see the [README](../README.md).

- [Quick start](#quick-start)
- [Finding your way around](#finding-your-way-around)
- [Cellars](#cellars)
- [Adding bottles](#adding-bottles)
- [Bottles outside a cellar](#bottles-outside-a-cellar)
- [The Bottle view](#the-bottle-view)
- [Drinking a bottle](#drinking-a-bottle)
- [What should I open?](#what-should-i-open)
- [Moving bottles](#moving-bottles)
- [Drinking window and status](#drinking-window-and-status)
- [Views](#views)
- [Wish list](#wish-list)
- [Search and filters](#search-and-filters)
- [Changing several bottles at once](#changing-several-bottles-at-once)
- [Tools](#tools)
  - [A wine list for your guests](#a-wine-list-for-your-guests)
  - [Clean-Up](#clean-up)
  - [Import and export](#import-and-export)
- [Phones and tablets](#phones-and-tablets)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Several people and devices](#several-people-and-devices)

## Quick start

1. Select **+ Cellar**, give the cellar a name, and pick a template or set up its shelves. Select **Create cellar**.
2. Select **+ Bottle**, or tap an empty slot. Photograph the label, or type the wine's name.
3. Check the slot under **Where it goes**, then save.

## Finding your way around

The tabs at the top of the card:

| Tab | What you find there |
| --- | --- |
| [Cellars](#cellars-1) | Each cellar the way it is laid out, large or compact |
| [All Bottles](#all-bottles) | A list to sort, and to change several bottles at once |
| [Wish list](#wish-list) | The wines to try or to buy again |
| [Journal](#journal) | The bottles that left your cellars, with your ratings and notes |
| [Stats](#stats) | Totals, value, and what to drink in the coming years |
| [Tools](#tools) | A wine list for guests, Clean-Up, import and export |

The buttons next to them work from every tab:

- **What to open?** [suggests a bottle](#what-should-i-open) from your cellars.
- **+ Cellar** adds a [cellar](#cellars).
- **+ Bottle** adds a [bottle](#adding-bottles).

On a narrow screen, the first two buttons show only their icon, and on a phone each tab has an icon too. See [Phones and tablets](#phones-and-tablets).

The card opens on the tab and the cellar you last used in that browser.

## Cellars

![Adding a cellar, with templates and a live preview](../images/add_cellar.png)

**+ Cellar**, at the top, opens the cellar builder. The pencil button of a cellar, at its top right or on its tile, opens the same window to edit it. A live preview shows the cabinet as you change it.

- **Frame finish**: Graphite, Bordeaux lacquer, Oak, Olive, Azure, Slate or Brushed steel, to tell cellars apart.
- **Position among your cellars**: the order in which cellars are shown.
- **Quick start** (new cellars only): Wine fridge (8 shelves × 6), Staggered rack (5 shelves × 6, plus 5 behind) or Open rack (4 shelves × 8).
- **Shelves**, from top to bottom. Each has its own name, a front row of 1 to 24 slots, and an optional back row of up to 24. Use the arrows to reorder them.

Shelves can differ, for example sliding racks at the top and fixed shelves at the bottom:

![Rows with different characteristics](../images/different_rows.png)

Bottles are never dropped by an edit: a shelf that holds bottles can't be removed, and a row can't be made shorter than its last occupied slot. Move those bottles first.

> [!WARNING]
> **Delete cellar** also deletes every bottle in it and their label photos. This can't be undone. To keep the bottles, move them to another cellar first. The bottles you drank from it stay in your [journal](#journal).

### Temperature and humidity

If you have sensors in a cellar, choose them under **Temperature and humidity** at the end of the cellar builder. Their readings then appear next to the cellar's name, with a warning when they are outside the limits.

The usual limits are 7 to 18 °C and 50 to 80 %. You can set your own for each cellar. To get a message when a cellar stays outside them for half an hour, turn on the [climate alerts](../README.md#options).

## Adding bottles

![Add and edit sheet](../images/edit_bottle.png)

**+ Bottle** opens the Add sheet on the next free slot: the cellar on show first, then cellars in order, shelves from top to bottom, front row before back row. Tapping an empty slot opens it on that slot.

### 1. The label

On a phone, choose **Take photo**, **Choose from library**, **Type it instead** or **Scan barcode**. On a computer, upload a photo or drop an image on the sheet. Photos are scaled down in the browser before they are uploaded.

If you [set up an AI](../README.md#reading-labels-with-an-ai), it reads the label straight away:

- Only empty fields are filled, so you can keep typing meanwhile.
- Filled fields are marked "AI", and a note offers **Undo**. Check them: an AI can be wrong.
- The photo is turned upright and cropped to the label, so you can photograph a bottle lying in its rack. If that went wrong, **Original photo** puts it back.

Afterwards, **Replace**, **Rotate** and **Remove** change the photo, and **Read label** reads it (again).

Without an AI, photos are only turned the way your phone held the camera, and not cropped.

#### Cropping a photo you added earlier

Photos from before version 2.4 were not turned or cropped. With an AI, you can still do it:

- **One bottle**: open it and select **Crop to label** under its photo. Check the result, then save. **Original photo** puts the old one back.
- **All of them**: use [Label photos](#label-photos) in Clean-Up.

Only the photo changes, not what you filled in. Bottles that share the photo all get the new one.

#### Finding a picture online

If you have no photo of the label, the AI can look for one. This is off until you turn on **Find label pictures online** in the [options](../README.md#options), and it needs an AI that can search the web.

1. Type the name of the wine, and preferably its producer and vintage. For a bottle already in your cellar, open it instead.
2. Select **Find online**. The search can take up to a minute.
3. Select the picture that matches your bottle. It is cropped to the label, unless it is too small for that.
4. Save.

- **Compare the picture with your bottle.** The AI can find another wine of the same producer, or another vintage. A year on a picture means that its page mentions the vintage you typed.
- The name of the website under each picture opens the page it comes from.
- Only the picture is used; the fields are not filled from it.
- If the bottle had a photo, it stays first in the list, so you can go back to it until you save.

### Scanning a barcode

Photograph the label rather than the barcode when you can: it is faster, and it shows the vintage. The same barcode is often used for several vintages, so a barcode lookup leaves the vintage and the drinking window empty.

- **In the Home Assistant app** for Android or iPhone, **Scan barcode** opens the app's own scanner. It works even when Home Assistant is on a plain `http://` address, and it skips QR codes.
- **In a browser**, it takes a photo of the barcode, and the AI reads the digits. This is less reliable, as it depends on the angle of the photo. The photo is deleted afterwards.
- **By hand**, type the number in the **Barcode** field under **More details** and select **Look up**.

The AI then searches the web for the wine, starting with the [website you chose](../README.md#options). The sheet is only filled when a web page lists that barcode; otherwise it says that no wine was found.

### 2. The wine

Only the name is required. As you type it, the sheet suggests wines you have or had ("2 in cellar", "Had before"). Pick one to fill the empty fields from it.

| Field | Notes |
| --- | --- |
| Name, producer, vintage | |
| Type | Red, white, rosé, sparkling, orange, sweet, other, or not sure |
| Region, country | |
| Varietal | Separate the grapes of a blend with commas |
| Price | In the currency set in Home Assistant |
| Bottle size | From piccolo to large formats; a standard bottle if you leave it |
| Purchase date, shop | When and where you bought it |
| Drinking window | First and last year; see [Drinking window and status](#drinking-window-and-status) |
| Best years | Optional: the years within the window when the wine is at its peak |
| Rating | 1 to 5 stars, with halves, or [points out of 100](../README.md#card-options) |
| Notes | Up to 500 characters |
| Serving temperature, alcohol level | In °C or °F, whichever your Home Assistant uses, and in % |
| Barcode | |
| Product link | Any web address. The Bottle view shows it as a link with the name of the site |

#### Filling in the rest with AI

If you typed the wine instead of photographing it, select **Fill in with AI** below its type. The AI looks up what is missing: producer, type, region, country, varietal, price, drinking window, notes, serving temperature and alcohol level. This can take up to a minute.

- What you typed is never changed. To have a detail looked up again, such as an old price, clear it first.
- The AI answers in the language of the card.
- The more you type, the better the result. The name is enough to start, but the producer helps, and there is no drinking window without the vintage.
- The price is only filled in when the AI found a web page for the wine.
- As with a label, filled fields are marked "AI" and **Undo** takes them back. Check them before you save.

It doesn't add a picture of the label. Take or upload a photo for that, or [find one online](#finding-a-picture-online).

For a bottle that is already in your cellar, open it and select **Fill in with AI** there. The button appears when something is missing. Nothing changes until you save.

#### Several bottles of the same wine

You only need to do this for one of them. When you select **Fill in with AI**:

1. Details that another bottle of this wine already has are taken from there, marked "From cellar". The AI is only asked for the rest, so your bottles don't end up with different answers.
2. **Also fill in 2 other bottles of this wine** appears below the button, already selected. Saving adds the missing details to those bottles too. It never replaces what they have.

This also works after **Read label** or a barcode lookup on a bottle in your cellar. If you change a bottle by hand, the option appears too, but you have to select it yourself.

**If the bottles already have different details**, for example from earlier AI answers, open the one that is right and select **Edit**. The sheet lists what differs, such as **Price** or **Drinking window**. Select what the other bottles should take over from this one, then save. What you don't select stays as it is, so bottles you bought at different prices can keep them.

- Bottles count as the same wine when the name and vintage match, and the producer and type don't contradict each other. A missing producer is fine, and so is "Margaux" for "Château Margaux".
- If the name is spelled differently, merge the spellings in [Clean-Up](#duplicates) first.
- Ratings are never copied. Notes are only added to the other bottles if the AI wrote them.

### 3. Where it goes

A small drawing of the cellar shows free and taken slots. Tap a free slot to choose it, or a chip to switch cellars. **Stored elsewhere** and **On its way** are for [bottles outside a cellar](#bottles-outside-a-cellar).

**How many bottles** adds several identical bottles at once, in the next free slots in order. If the cellar runs out of room, the sheet stays open for the bottles that are left. **Save & add another** saves and keeps the sheet open for the next wine.

Identical bottles (same name, producer and vintage) share one label photo, so adding more of a wine takes no extra space. Each vintage keeps its own label.

## Bottles outside a cellar

Not every bottle has a slot. Under **Where it goes**, choose instead:

- **Stored elsewhere**: a case under the stairs, a rented locker, a friend's cellar. Note where it is.
- **On its way**: ordered, but not delivered. Note from whom, and when you expect it. These bottles don't count as ready to drink until they arrive.

They are listed under **Elsewhere**, below your cellars and on a tile of its own. When there is room, or when the order arrives, select **Put in a cellar**: the bottles go to the next free slots of the cellar you choose, or select **Choose the slot yourself**.

## The Bottle view

![Bottle view](../images/bottle.png)

Select a bottle in any view to see everything you know about it, without opening the edit sheet:

- **At the top**: type, producer, name and vintage, whether it is ready to drink, your rating, and where it is.
- **The wine** and **This bottle**: all other details, from the grape to the barcode, then your notes and the drinking window.
- **Not filled in yet**: the details that are still empty. Select one to add it; the edit sheet opens at that field.
- **Physical location**: a small map of the cabinet and the shelf. For a bottle in the back row, it names the bottle in front of it that you have to move first. If you have more bottles of this wine, **Find all** searches for them.

| Button | What it does |
| --- | --- |
| **Consume** | Takes the bottle out and writes it in the journal; see [Drinking a bottle](#drinking-a-bottle). |
| **Edit** | Opens the same sheet as for a new bottle. |
| **Show in cellar** | Closes the view and scrolls to the bottle. |
| **Move** | Lets you pick another slot; see [Moving bottles](#moving-bottles). |
| **Buy again** | Puts the wine on your [wish list](#wish-list). |
| **Copy** | Then select an empty slot to add a second bottle with the same details. The copy is kept for 10 minutes. |
| **Delete** | Removes the bottle for good, without keeping it in the journal. |

When there is little room, some of these are in the "…" menu.

## Drinking a bottle

Select **Consume** in the Bottle view. Everything in the window is optional:

- **What happened to it**: drunk, given away, used for cooking, corked or spoiled, broken, sold, lost or something else. Only bottles you drank count as drunk in your statistics.
- **How was it**: your rating, with a tasting note, the occasion or company, and the date.
- **How many**, when you have several of this wine. The one you opened is taken out first.
- **Buy again** puts the wine on your wish list.

**Consumed a bottle by mistake?** Select **Undo** in the message that follows, or later open it in the [Journal](#journal) and select **Put back**. **Undo** also takes the wine off your wish list again if you had ticked **Buy again**. If its slot was taken meanwhile, you can put it back without a slot.

## What should I open?

![Suggestions from an AI](../images/suggestions.png)

**What to open?** at the top suggests up to three of your own bottles, with where they are.

1. Choose what you are eating, and if you like a type of wine, a highest price or a cellar.
2. With an [AI](../README.md#reading-labels-with-an-ai), describe what you are looking for in your own words, for example "Something special for my parents, not too heavy, under 40".
3. Select **Suggest**.

From there, select **Open it** to consume the bottle, or **Show in cellar**.

- **Your taste** is what the AI should always know, such as "We love earthy reds and dry whites. No oaky Chardonnay." You write it once; it is used for every suggestion, and by your [voice assistant](../README.md#asking-your-voice-assistant).
- The AI only chooses from the bottles you have. It gives a reason for each one, which can be wrong.
- Without an AI, or if you write nothing, bottles are chosen by type, grape and drinking window: those that should be drunk soon come first, and those that are too young are left out.
- [Privacy](../README.md#privacy) says what is sent to the AI.

## Moving bottles

![Moving a bottle](../images/drag_drop.png)

- **Drag and drop** a bottle onto an empty slot to move it, or onto another bottle to swap them.
- **To another cellar**: drop the bottle on that cellar's tile. It goes to the next free slot there.
- **Out of the cellars, or several bottles together**: use **Select** in [All Bottles](#changing-several-bottles-at-once), then **Move**. For one bottle, you can also change its place under **Edit**.
- **Without dragging**: select **Move** in the Bottle view, long-press the bottle on a touch screen (Cellars view), or press <kbd>M</kbd> on a focused bottle. Then select an empty slot, or a bottle to swap with. Select a tile first to go to another cellar.

A message offers **Undo** after every move.

## Drinking window and status

The drinking window is the first and last year in which a wine is at its best. With both years set, each bottle shows a status, as a symbol and a color. If you also enter the best years, it shows when the wine is at its peak.

| Status | Meaning |
| --- | --- |
| **◷ Too young** (violet) | The window has not started |
| **✓ Ready** (green) | Inside the window |
| **★ At peak** (teal) | Inside the best years you entered |
| **⧗ Drink soon** (amber) | The best years are over, or this is the last year of the window |
| **! Past its best** (red) | The window has ended |
| **– No window** | One or both years are missing |

A dashed bottle with **Needs details** has no type, or nothing but a name. Select **Add details** to complete it yourself, or **Fill in with AI**.

To be told in time, turn on the [reminders](../README.md#options), or look at the **Drinking windows** calendar in Home Assistant.

## Views

The views show your bottles in different ways. Switch between them with the [tabs at the top](#finding-your-way-around).

### Choosing a cellar

With more than one cellar, a row of tiles in the Cellars view shows each cabinet in small, with how full it is.

- Select a tile to show only that cellar, or **All cellars** to show them one after the other.
- The pencil on the selected tile edits that cellar.
- While you search, each tile counts its matches, so you can see when a bottle is in another cellar.

To show a single cellar for good, for example on a tablet next to your wine fridge, use the `cellar` [card option](../README.md#card-options).

### Cellars

![Cellars view](../images/main_view.png)

The default view draws each cellar the way it is laid out, as a lit wine fridge seen from the front. The two buttons next to **Filters** switch between this large size and the [compact](#compact-size) one. The header of a cellar, or its tile, shows how full it is, for example `28 / 40`.

- On a shelf with two rows, the back row is drawn above the front row, offset by half a position, the way a real rack holds the bottles.
- Empty slots are faint outlines with their number.
- To fit more shelves on the screen, use the `bottle_cards` and `empty_rows` [card options](../README.md#card-options): the first makes bottles lower, the second rows without bottles.
- Bottles are drawn in the shape that suits the wine (Bordeaux, Burgundy, Champagne, Alsace, Port or half bottle) and in the color of its type, or with their label photo.
- A ×N badge shows how many identical bottles you have. Hover over one to outline the others.

#### Compact size

![Cellars view in the compact size](../images/compact_view.png)

The same view, smaller: useful on phones or for several cellars at once. It shows the ends of the bottles on a wire rack, colored by wine type and circled in the color of their status. Hover over a bottle to see what it is.

### All Bottles

![All Bottles](../images/all_bottles.png)

A list of all bottles. Select a column header to sort by it; on narrow screens, use the **Sort by** menu. Bottles are grouped by wine type, or by cellar when sorted by location. The target button next to a location shows the bottle in its cellar.

Sorting by drinking window puts the most urgent bottles first.

With **Select**, you can [change several bottles at once](#changing-several-bottles-at-once).

### Journal

![Journal](../images/journal.png)

Every bottle that left your cellars, the latest first: when, why, your rating and your tasting note.

- **Search** the journal, or show one year or one reason.
- Select an entry to change it, to add your note later, or to delete it.
- **Put back** returns the bottle to your cellar. **Add another bottle** adds the same wine again.

### Stats

![Stats](../images/stats.png)

- **Summary**: bottles and free slots, different wines and producers, average age, and total value.
- **Drinking window**: how many bottles are inside their window each year, for the next ten years.
- **Drink now**: bottles to drink soon or past their best, most urgent first, and where they are.
- **Distribution by type** and **Top countries of origin**: select a type or a country to list its bottles.
- **Recently enjoyed**: the last bottles you consumed, with **Put back**. The [Journal](#journal) has them all.

## Wish list

![Wish list](../images/wish_list.png)

In the **Wish list** tab, keep the wines to try or to buy again, with how many you want and what they cost.

- Add one with **Add a wine**, or with **Buy again** on a bottle.
- When you bought it, select **Bought**. The Add sheet opens, filled in; the wine is ticked off once you save.
- It is also a to-do list in Home Assistant, so you can see it in the app at the shop, or add to it by voice.

## Search and filters

![Filters](../images/filter.png)

Search and filters work in the Cellars and All Bottles views. In a cellar, matching bottles stay highlighted and the others fade. **Clear all** resets everything.

- **Search** looks at the name, producer, varietal, region, country, vintage, type, cellar, shelf, row, notes and barcode. Every word has to match, and accents don't matter: `chateau` finds `Château`.
- **Status chips** show how many bottles have each [status](#drinking-window-and-status) and filter by it. You can select several.
  - **Drink now**: drink soon or past its best.
  - **Ready to drink**: ready, at peak or drink soon.
- **Filters** narrows by wine type, country and cellar.

A strip under the header lists each match with its exact place, for example `Kitchen › Reds (shelf 3) › Back #1`. Select one to jump to it.

## Changing several bottles at once

1. In **All Bottles**, choose **Select**.
2. Select the bottles, or **Select all** for everything the search and filters show.
3. Select **Edit**, **Move**, **Consume** or **Delete** in the bar at the bottom.

**Move** puts the bottles in the next free slots of a cellar, or outside your cellars.

**Edit** only changes the fields you fill in; the others stay as they are.

## Tools

![Tools](../images/tools.png)

What you need only now and then is in the **Tools** tab.

### A wine list for your guests

**Make a wine list** opens a page to print, or to save as a PDF from the print window. Choose its heading, how the wines are grouped, and whether to show prices and notes, or only wines that are ready to drink. It leaves out bottles that are on their way.

### Clean-Up

![Clean-Up tool](../images/cleanup.png)

**Open Clean-Up** corrects the text and the label photos of your bottles. It never removes a bottle.

#### Duplicates

This finds different spellings of the same name, producer, varietal, region or country, so that search, filters and statistics count them together.

1. Select **Search for Duplicates**.
2. For each pair, select the spelling to keep.
3. Select ✓ to apply it, or ✗ to leave both as they are.

**Merge All** applies only the pairs that differ by capitals, accents, spaces or punctuation. Names that are merely similar may be different wines, so you confirm those one by one.

#### Label photos

![Label photos in Clean-Up, before and after](../images/label_photos.png)

With an AI, this turns upright and crops the photos you added before the card did so by itself.

1. Select **Check photos**. The AI looks at one photo after another; you can stop and continue at any time.
2. Compare each photo before and after, and untick those that should stay as they are.
3. Select **Save**.

- **Nothing changes until you save**, and the message that follows offers **Undo**.
- **Each photo is one request to your AI**, which counts toward its limits or cost. If a limit is reached, checking stops: save what is done and continue another day.
- Photos you have checked are not checked again. This includes those that need no change and those you unticked.

### Import and export

**Download CSV** saves your bottles, journal and wish list as a CSV file, which opens in Excel or another spreadsheet. Photos are not included, and serving temperatures are always in °C.

**Import a list** reads a file exported by this card, by CellarTracker or by Vivino, or any list with a header row and a column for the wine's name:

1. Choose the file. Nothing is added yet: you first see what it contains, which rows can't be read and which columns aren't used.
2. Choose where the bottles go: a cellar, where they take the next free slots, or **Stored elsewhere** to place them later. A file can also go to your journal or wish list.
3. Select the button to add them.

- Bottles from an earlier export of this card that are still here are left out. Those from other apps are not, so import such a file once.
- Prices are not converted.
- In CellarTracker, export your list as a file separated by commas or tabs.

## Phones and tablets

![The card on a phone: a cellar, the compact size and the Tools page](../images/phone.png)

- Two buttons show only their icon: the glass is **What to open?**, and the cabinet with a plus is **+ Cellar**.
- The [compact size](#compact-size) fits much more of a cellar on the screen, so there is less to scroll.
- A cellar wider than the screen scrolls sideways. It starts at position 1 and remembers where you left it. Chips such as "3 ›" show how many bottles are out of view.
- Cellars are shown side by side when there is room, for example on a tablet or a phone in landscape.
- While you scroll on a phone, the search row and the cellars' tiles stay at the top. During a search, the matches take the place of the tiles.
- With one cellar on show, swipe left or right to go to the next one. A cellar wider than the screen scrolls to its end first; swipe again from there.

## Keyboard shortcuts

| Key | What it does |
| --- | --- |
| <kbd>/</kbd> | Go to the search box |
| <kbd>Enter</kbd>, <kbd>Shift</kbd>+<kbd>Enter</kbd> in the search box | Next, previous match (Cellars view) |
| <kbd>↓</kbd> in the search box | Go to the list of matches |
| <kbd>Esc</kbd> in the search box | Clear the words, then the filters |
| <kbd>Tab</kbd>, then <kbd>Enter</kbd> or <kbd>Space</kbd> | Reach and open a bottle or an empty slot |
| <kbd>M</kbd> on a bottle | Move it: arrow keys to choose a slot, <kbd>Enter</kbd> to drop it, <kbd>Esc</kbd> to cancel |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> or <kbd>Cmd</kbd>+<kbd>Z</kbd> | Undo the last move, consume, wish list removal or label photo clean-up, while its message is shown |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> or <kbd>Cmd</kbd>+<kbd>Enter</kbd> | Save the bottle, in the Add or Edit sheet |
| <kbd>Esc</kbd> | Close a window; it asks first if you have unsaved changes |

## Several people and devices

- **Every open dashboard updates** when the cellar changes on another device.
- **If a bottle or cellar changed while you were editing it**, saving is refused so that the other change isn't lost. Close the form and open it again to see the change.
- **Users in Home Assistant's read-only group** can look and search, but can't change the cellar, upload photos or use the AI. They do get suggestions, chosen without an AI, and can print the wine list and export the bottles.
