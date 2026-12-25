# User guide

How to use the Wine Cellar Manager card. To install and configure it, see the [README](../README.md).

- [Quick start](#quick-start)
- [Cellars](#cellars)
- [Adding bottles](#adding-bottles)
- [The Bottle view](#the-bottle-view)
- [Moving bottles](#moving-bottles)
- [Drinking window and status](#drinking-window-and-status)
- [Views](#views)
- [Search and filters](#search-and-filters)
- [Clean-Up](#clean-up)
- [Phones and tablets](#phones-and-tablets)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Several people and devices](#several-people-and-devices)

## Quick start

1. Select **+ Cellar**, give the cellar a name, and pick a template or set up its shelves. Select **Create cellar**.
2. Select **+ Bottle**, or tap an empty slot. Photograph the label, or type the wine's name.
3. Check the slot under **Where it goes**, then save.

## Cellars

![Cellar builder](../images/add_cellar.png)

**+ Cellar** opens the cellar builder. The pencil button of a cellar, at its top right or on its tile, opens the same window to edit it. A live preview shows the cabinet as you change it.

- **Frame finish**: Graphite, Bordeaux lacquer, Oak, Olive, Azure, Slate or Brushed steel, to tell cellars apart.
- **Position among your cellars**: the order in which cellars are shown.
- **Quick start** (new cellars only): Wine fridge (8 shelves × 6), Staggered rack (5 shelves × 6, plus 5 behind) or Open rack (4 shelves × 8).
- **Shelves**, from top to bottom. Each has its own name, a front row of 1 to 24 slots, and an optional back row of up to 24. Use the arrows to reorder them.

Shelves can differ, for example sliding racks at the top and fixed shelves at the bottom:

![Rows with different characteristics](../images/different_rows.png)

Bottles are never dropped by an edit: a shelf that holds bottles can't be removed, and a row can't be made shorter than its last occupied slot. Move those bottles first.

> [!WARNING]
> **Delete cellar** also deletes every bottle in it, the history of the bottles you drank from it, and their label photos. This can't be undone. To keep the bottles, move them to another cellar first; the history can't be moved.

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
| Drinking window | First and last year; see [Drinking window and status](#drinking-window-and-status) |
| Rating | 1 to 5 stars |
| Notes | Up to 500 characters |
| Serving temperature, alcohol level | In °C and % |
| Barcode | |
| Product link | Any web address. The Bottle view shows it as a button with the name of the site |

#### Filling in the rest with AI

If you typed the wine instead of photographing it, select **Fill in with AI** below its type. The AI looks up what is missing: producer, type, region, country, varietal, price, drinking window, notes, serving temperature and alcohol level. This can take up to a minute.

- What you typed is never changed. To have a detail looked up again, such as an old price, clear it first.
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

A small drawing of the cellar shows free and taken slots. Tap a free slot to choose it, or a chip to switch cellars.

**How many bottles** adds several identical bottles at once, in the next free slots in order. If the cellar runs out of room, the sheet stays open for the bottles that are left. **Save & add another** saves and keeps the sheet open for the next wine.

Identical bottles (same name, producer and vintage) share one label photo, so adding more of a wine takes no extra space. Each vintage keeps its own label.

## The Bottle view

![Bottle view](../images/bottle.png)

Select a bottle in any view to see its details, its label photo, and where it is: cellar, shelf, row and position, with a small map of the cabinet. For a bottle in the back row, it names the bottle in front of it that you have to move first. **Find all** searches for every bottle of the same wine.

| Button | What it does |
| --- | --- |
| **Consume** | Takes the bottle out of the cellar and keeps it in the history. Use this when you drink a bottle. |
| **Edit** | Opens the same sheet as for a new bottle. |
| **Show in cellar** | Closes the view and scrolls to the bottle. |
| **Move** | Lets you pick another slot; see [Moving bottles](#moving-bottles). |
| **Copy** | Then select an empty slot to add a second bottle with the same details. The copy is kept for 10 minutes. |
| **Delete** | Removes the bottle for good, without keeping it in the history. |

When there is little room, some of these are in the "…" menu.

**Consumed a bottle by mistake?** Select **Undo** in the message that follows, or later **Put back** under **Recently enjoyed** in the [Stats view](#stats), which lists the last five bottles. Both need the bottle's slot to still be free.

## Moving bottles

![Moving a bottle](../images/drag_drop.png)

- **Drag and drop** a bottle onto an empty slot to move it, or onto another bottle to swap them.
- **To another cellar**: drop the bottle on that cellar's tile. It goes to the next free slot there.
- **Without dragging**: select **Move** in the Bottle view, long-press the bottle on a touch screen (Cellars view), or press <kbd>M</kbd> on a focused bottle. Then select an empty slot, or a bottle to swap with. Select a tile first to go to another cellar.

A message offers **Undo** after every move.

## Drinking window and status

The drinking window is the first and last year in which a wine is at its best. With both years set, each bottle shows a status, as a symbol and a color:

| Status | Meaning |
| --- | --- |
| **◷ Too young** (violet) | The window has not started |
| **✓ Ready** (green) | Inside the window |
| **★ At peak** (amber) | This is the last year of the window |
| **! Past peak** (red) | The window has ended |
| **– No window** | One or both years are missing |

A dashed bottle with **Needs details** has no type, or nothing but a name. Select **Add details** to complete it yourself, or **Fill in with AI**.

## Views

The card opens on the view and the cellar you last used in that browser.

### Choosing a cellar

With more than one cellar, a row of tiles above the Cellars and Compact views shows each cabinet in small, with how full it is.

- Select a tile to show only that cellar, or **All cellars** to show them one after the other.
- The pencil on the selected tile edits that cellar.
- While you search, each tile counts its matches, so you can see when a bottle is in another cellar.

To show a single cellar for good, for example on a tablet next to your wine fridge, use the `cellar` [card option](../README.md#card-options).

### Cellars

![Cellars view](../images/main_view.png)

The default view draws each cellar the way it is laid out, as a lit wine fridge seen from the front. The header of a cellar, or its tile, shows how full it is, for example `28 / 40`.

- On a shelf with two rows, the back row is drawn above the front row, offset by half a position, the way a real rack holds the bottles.
- Empty slots are faint outlines with their number.
- To fit more shelves on the screen, use the `bottle_cards` and `empty_rows` [card options](../README.md#card-options): the first makes bottles lower, the second rows without bottles.
- Bottles are drawn in the shape that suits the wine (Bordeaux, Burgundy, Champagne, Alsace, Port or half bottle) and in the color of its type, or with their label photo.
- A ×N badge shows how many identical bottles you have. Hover over one to outline the others.

### Compact

![Compact view](../images/compact_view.png)

A denser view with the same features, useful on phones or for several cellars at once. It shows the ends of the bottles on a wire rack, colored by wine type and circled in the color of their status. Hover over a bottle to see what it is.

### All Bottles

![All Bottles](../images/all_bottles.png)

A list of all bottles. Select a column header to sort by it; on narrow screens, use the **Sort by** menu. Bottles are grouped by wine type, or by cellar when sorted by location. The target button next to a location shows the bottle in its cellar.

Sorting by drinking window puts the most urgent bottles first: past peak, at peak, ready, then too young.

### Stats

![Stats](../images/stats.png)

- **Summary**: bottles and free slots, different wines and producers, average age, and total value.
- **Drinking window**: how many bottles are inside their window each year, for the next ten years.
- **Drink now**: bottles at or past their peak, most urgent first, and where they are.
- **Distribution by type** and **Top countries of origin**: select a type or a country to list its bottles.
- **Recently enjoyed**: the last five bottles you consumed, with **Put back**.

## Search and filters

![Filters](../images/filter.png)

Search and filters work in the Cellars, Compact and All Bottles views. In a cellar, matching bottles stay highlighted and the others fade. **Clear all** resets everything.

- **Search** looks at the name, producer, varietal, region, country, vintage, type, cellar, shelf, row, notes and barcode. Every word has to match, and accents don't matter: `chateau` finds `Château`.
- **Status chips** show how many bottles have each [status](#drinking-window-and-status) and filter by it. You can select several.
  - **Drink now**: at peak or past peak.
  - **Ready to drink**: ready or at peak.
- **Filters** narrows by wine type, country and cellar.

A strip under the header lists each match with its exact place, for example `Kitchen › Reds (shelf 3) › Back #1`. Select one to jump to it.

## Clean-Up

![Clean-Up tool](../images/cleanup.png)

**Clean-Up** corrects the text and the label photos of your bottles. It never removes a bottle.

### Duplicates

This finds different spellings of the same name, producer, varietal, region or country, so that search, filters and statistics count them together.

1. Select **Search for Duplicates**.
2. For each pair, select the spelling to keep.
3. Select ✓ to apply it, or ✗ to leave both as they are.

**Merge All** applies only the pairs that differ by capitals, accents, spaces or punctuation. Names that are merely similar may be different wines, so you confirm those one by one.

### Label photos

![Label photos in Clean-Up, before and after](../images/label_photos.png)

With an AI, this turns upright and crops the photos you added before the card did so by itself.

1. Select **Check photos**. The AI looks at one photo after another; you can stop and continue at any time.
2. Compare each photo before and after, and untick those that should stay as they are.
3. Select **Save**.

- **Nothing changes until you save**, and the message that follows offers **Undo**.
- **Each photo is one request to your AI**, which counts toward its limits or cost. If a limit is reached, checking stops: save what is done and continue another day.
- Photos you have checked are not checked again. This includes those that need no change and those you unticked.

## Phones and tablets

- A cellar wider than the screen scrolls sideways. It starts at position 1 and remembers where you left it. Chips such as "3 ›" show how many bottles are out of view.
- Cellars are shown side by side when there is room, for example on a tablet or a phone in landscape.
- While you scroll on a phone, the search row and the cellars' tiles stay at the top. During a search, the matches take the place of the tiles.
- With one cellar on show, swipe left or right to go to the next one. A cellar wider than the screen scrolls to its end first; swipe again from there.

## Keyboard shortcuts

| Key | What it does |
| --- | --- |
| <kbd>/</kbd> | Go to the search box |
| <kbd>Enter</kbd>, <kbd>Shift</kbd>+<kbd>Enter</kbd> in the search box | Next, previous match (Cellars and Compact views) |
| <kbd>↓</kbd> in the search box | Go to the list of matches |
| <kbd>Esc</kbd> in the search box | Clear the words, then the filters |
| <kbd>Tab</kbd>, then <kbd>Enter</kbd> or <kbd>Space</kbd> | Reach and open a bottle or an empty slot |
| <kbd>M</kbd> on a bottle | Move it: arrow keys to choose a slot, <kbd>Enter</kbd> to drop it, <kbd>Esc</kbd> to cancel |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> or <kbd>Cmd</kbd>+<kbd>Z</kbd> | Undo the last move, consume or label photo clean-up, while its message is shown |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> or <kbd>Cmd</kbd>+<kbd>Enter</kbd> | Save the bottle, in the Add or Edit sheet |
| <kbd>Esc</kbd> | Close a window; it asks first if you have unsaved changes |

## Several people and devices

- **Every open dashboard updates** when the cellar changes on another device.
- **If a bottle or cellar changed while you were editing it**, saving is refused so that the other change isn't lost. Close the form and open it again to see the change.
- **Users in Home Assistant's read-only group** can look and search, but can't change the cellar, upload photos or use the AI.
