"""Wine lists as files: export to CSV, and import from other apps.

Reads this integration's own export, those of CellarTracker and Vivino, and any
other list whose columns have recognizable names (in English, French or German).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .const import CONSUME_REASONS, PLACE_ORDERED, PLACE_STORAGE, WINE_TYPES
from .drinking import wine_title
from .storage import local_day

# A file of more bottles than this is a mistake, or not a cellar.
MAX_BOTTLES = 10_000
MAX_PER_ROW = 240

# The columns of the export, by the field each one holds. "list" says what the
# row is: in_cellar, elsewhere, ordered, drunk or wishlist.
EXPORT_COLUMNS = (
    "list", "wine_name", "producer", "vintage", "wine_type", "varietal", "region",
    "country", "size_ml", "quantity", "price", "currency", "purchased_at", "shop",
    "aging_start_year", "peak_start_year", "peak_end_year", "aging_end_year", "rating",
    "notes", "serving_temp", "alcohol_pct", "barcode", "saq_url", "cellar", "shelf", "row",
    "position", "place_note", "expected_at", "consumed_at", "consumed_reason", "occasion",
    "tasting_note", "added_at", "id",
)
_LISTS = {
    "in_cellar": "bottles",
    "elsewhere": "loose_bottles",
    "ordered": "loose_bottles",
    "drunk": "consumed_bottles",
    "wishlist": "wishlist",
}

# A spreadsheet runs a text that starts like this as a formula.
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.startswith(_FORMULA):
        return f"'{value}"
    return value


def export_csv(data: dict[str, Any], currency: str) -> str:
    """Everything in the data as CSV text, one row per bottle."""
    cellars = {cellar["id"]: cellar for cellar in data["cellars"]}
    out = io.StringIO()
    writer = csv.DictWriter(out, EXPORT_COLUMNS, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()

    def _row(kind: str, item: dict[str, Any], **extra: Any) -> None:
        cellar = cellars.get(item.get("cellar_id") or "")
        shelf = next(
            (s for s in (cellar or {}).get("shelves", []) if s["id"] == item.get("shelf_id")), None
        )
        row = {
            "quantity": 1,
            **item,
            "list": kind,
            "currency": currency if item.get("price") is not None else "",
            "wine_type": "" if item["wine_type"] == "unset" else item["wine_type"],
            "cellar": cellar["name"] if cellar else item.get("cellar_name", ""),
            "shelf": shelf["name"] if shelf else "",
            "row": item["lane"] if shelf else "",
            "position": item["position"] if shelf else "",
            "consumed_at": local_day(item.get("consumed_at") or ""),
            "added_at": local_day(item.get("created_at") or ""),
            **extra,
        }
        writer.writerow({key: _cell(value) for key, value in row.items()})

    for bottle in data["bottles"]:
        _row("in_cellar", bottle)
    for bottle in data["loose_bottles"]:
        _row("ordered" if bottle["place"] == PLACE_ORDERED else "elsewhere", bottle)
    for bottle in data["consumed_bottles"]:
        _row("drunk", bottle)
    for wish in data["wishlist"]:
        if not wish["done"]:
            _row("wishlist", wish)
    # Excel only reads accents right after this mark.
    return "\ufeff" + out.getvalue()


# The names a column can have, folded (see _fold), by the field it fills. The
# first of several matching columns with a value wins.
_ALIASES: dict[str, tuple[str, ...]] = {
    "list": ("list",),
    "id": ("id",),
    "wine_name": ("winename", "wine", "name", "cuvee", "nomduvin", "vin", "nom", "wein", "weinname"),
    "producer": ("producer", "winery", "producteur", "domaine", "chateau", "vignoble", "weingut", "erzeuger", "winzer"),
    "vintage": ("vintage", "year", "millesime", "annee", "jahrgang"),
    "wine_type": ("winetype", "type", "color", "colour", "category", "couleur", "farbe", "weinart"),
    "varietal": ("varietal", "mastervarietal", "grape", "grapes", "variety", "cepage", "cepages", "rebsorte", "rebsorten"),
    "region": ("region", "appellation", "subregion", "anbaugebiet"),
    "country": ("country", "pays", "land"),
    "size_ml": ("sizeml", "size", "bottlesize", "format", "volume", "contenance", "flaschengroesse", "flaschengrosse"),
    "quantity": ("quantity", "qty", "usercellarcount", "bottles", "count", "quantite", "nombre", "bouteilles", "anzahl", "flaschen", "menge"),
    "price": ("price", "bottlecost", "purchaseprice", "cost", "prix", "prixdachat", "preis", "kaufpreis"),
    "purchased_at": ("purchasedat", "purchasedate", "purchased", "bought", "datedachat", "dateachat", "kaufdatum"),
    "shop": ("shop", "storename", "store", "merchant", "magasin", "fournisseur", "handler", "haendler", "geschaft"),
    "aging_start_year": ("agingstartyear", "beginconsume", "drinkfrom", "aboirede", "aboirapartirde", "trinkenab"),
    "aging_end_year": ("agingendyear", "endconsume", "drinkto", "drinkuntil", "drinkby", "aboirejusque", "aboireavant", "trinkenbis"),
    "peak_start_year": ("peakstartyear", "peakfrom"),
    "peak_end_year": ("peakendyear", "peakto"),
    "window": ("drinkingwindow", "drinkwindow", "window", "trinkfenster", "trinkreife"),
    "rating": ("rating", "yourrating", "myrating", "my", "myscore", "score", "note20", "bewertung"),
    "notes": ("notes", "bottlenote", "privatenote", "pnotes", "personalnote", "yourreview", "comment", "comments", "commentaire", "notizen"),
    "serving_temp": ("servingtemp", "servingtemperature"),
    "alcohol_pct": ("alcoholpct", "alcohol", "abv", "alcool", "alkohol"),
    "barcode": ("barcode", "winebarcode", "ean", "upc", "gtin", "codebarres", "strichcode"),
    "saq_url": ("saqurl", "link", "url", "linktowine", "lien"),
    "location": ("location", "cellar", "cellier", "cave", "keller", "lagerort"),
    "bin": ("bin", "casier", "fach", "regal"),
    "place_note": ("placenote",),
    "expected_at": ("expectedat", "deliverydate", "expecteddelivery", "datedelivraison", "lieferdatum"),
    "consumed_at": ("consumedat", "consumed", "consumedate", "dateconsumed", "drunkon", "dateconsommation"),
    "consumed_reason": ("consumedreason", "consumptiontype", "shorttype"),
    "tasting_note": ("tastingnote", "consumptionnote"),
    "occasion": ("occasion", "anlass"),
    "added_at": ("addedat",),
    "currency": ("currency", "bottlecostcurrency", "devise", "wahrung"),
}
# Known columns that say nothing about a bottle here.
_IGNORED = {"iwine", "currency", "shelf", "row", "position", "scandate"}

_NO_VALUE = {"", "null", "none", "n/a", "na", "unknown", "-", "nv", "n.v.", "varietal unknown"}

_SIZES = {
    "split": 187, "piccolo": 187, "demi": 375, "half": 375, "halbe": 375, "magnum": 1500,
    "double magnum": 3000, "jeroboam": 3000, "imperial": 6000, "methuselah": 6000,
}

# CellarTracker's words for why a bottle left, by what they contain.
_REASONS = (
    ("gift", "gift"), ("gave", "gift"), ("donat", "gift"), ("cook", "cooking"),
    ("corked", "corked"), ("oxidi", "corked"), ("spoiled", "corked"), ("broke", "broken"),
    ("sold", "sold"), ("trade", "sold"), ("missing", "lost"), ("lost", "lost"),
)


@dataclass
class ReadResult:
    """What a file holds."""

    format: str = "other"
    # The fields of each bottle, with the "list" it belongs in.
    wines: list[dict[str, Any]] = field(default_factory=list)
    # Rows that could not be used: their number and a reason code.
    skipped: list[dict[str, Any]] = field(default_factory=list)
    unused_columns: list[str] = field(default_factory=list)
    currency: str = ""


def _fold(text: str) -> str:
    """A column's name without accents, capitals, spaces and punctuation."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", plain.lower())


def _text(value: str | None) -> str:
    text = (value or "").strip()
    if len(text) > 1 and text[0] == "'" and text[1:].startswith(_FORMULA):
        text = text[1:]
    return "" if text.lower() in _NO_VALUE else text


def _number(text: str) -> float | None:
    """A number written in any country: "1,234.50", "1.234,50", "$ 12", "13,5 %"."""
    match = re.search(r"-?\d[\d.,'\u00a0\u202f ]*", text)
    if not match:
        return None
    digits = re.sub(r"['\u00a0\u202f ]", "", match[0]).rstrip(".,")
    if "," in digits and "." in digits:
        decimal = "," if digits.rfind(",") > digits.rfind(".") else "."
        digits = digits.replace("." if decimal == "," else ",", "").replace(",", ".")
    elif "," in digits:
        # "1,234" is a thousand, "12,50" and "12,5" are not.
        head, _, tail = digits.rpartition(",")
        digits = digits.replace(",", "") if len(tail) == 3 and head != "0" else digits.replace(",", ".")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        return float(digits)
    except ValueError:
        return None


def _year(text: str) -> int | None:
    # 1001 and 9999 are CellarTracker's "no vintage" and "no window".
    match = re.search(r"(?<!\d)(1[89]\d\d|20\d\d|21\d\d)(?!\d)", text)
    return int(match[0]) if match else None


def _size(text: str) -> int | None:
    """A bottle's size in ml: "750ml", "1.5L", "75 cl", "Magnum", "750"."""
    lower = text.lower()
    number = _number(lower)
    if number is None:
        return next((ml for name, ml in sorted(_SIZES.items(), key=lambda x: -len(x[0])) if name in lower), None)
    if "ml" in lower:
        factor: float = 1
    elif "cl" in lower:
        factor = 10
    else:
        factor = 1000 if "l" in lower or number <= 30 else 1
    ml = round(number * factor)
    return ml if 20 <= ml <= 30000 else None


def _wine_type(text: str) -> str:
    lower = _fold(text)
    for words, wine_type in (
        (("spark", "mousseux", "effervesc", "champagne", "schaumwein", "sekt", "cremant"), "sparkling"),
        (("sweet", "dessert", "fortified", "port", "liquoreux", "doux", "suss"), "sweet"),
        (("orange",), "orange"),
        (("red", "rouge", "rot", "tinto", "rosso"), "red"),
        (("ros",), "rosé"),
        (("white", "blanc", "weiss", "wei", "blanco", "bianco"), "white"),
    ):
        if any(word in lower for word in words):
            return wine_type
    return "other" if lower == "other" else "unset"


def _rating(text: str) -> float | None:
    """Stars out of 5, from a score out of 5, 20 or 100."""
    number = _number(text)
    if number is None or number <= 0 or number > 100:
        return None
    return round(number if number <= 5 else number / 4 if number <= 20 else number / 20, 2)


_DATE = re.compile(r"^\s*(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})")


def _date(text: str, month_first: bool) -> str:
    match = _DATE.match(text)
    if not match:
        return ""
    a, b, c = (int(part) for part in match.groups())
    if len(match[1]) == 4:
        year, month, day = a, b, c
    else:
        month, day = (a, b) if month_first else (b, a)
        year = c + 2000 if c < 100 else c
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def _month_first(rows: list[list[str]], columns: list[int], default: bool) -> bool:
    """Whether the file writes 12/31/2025, told by any day above 12."""
    for row in rows:
        for column in columns:
            match = _DATE.match(row[column]) if column < len(row) else None
            if match and len(match[1]) < 4:
                if int(match[1]) > 12:
                    return False
                if int(match[2]) > 12:
                    return True
    return default


def _rows(text: str) -> list[list[str]]:
    text = text.lstrip("\ufeff")
    head = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max((",", ";", "\t"), key=head.count)
    # strict: a quotation mark that is never closed would swallow the rows after it.
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    return [row for row in reader if any(cell.strip() for cell in row)]


def read_wines(text: str, today: date, month_first: bool = False) -> ReadResult:
    """Read a wine list. A ValueError's message says why it cannot be read."""
    if "\x00" in text or text.startswith("PK"):
        # An Excel workbook, or another file that is not text.
        raise ValueError("This is not a CSV file")
    csv.field_size_limit(1_000_000)
    try:
        rows = _rows(text)
    except csv.Error as err:
        raise ValueError(f"A quotation mark in the file is out of place: {err}") from err
    if len(rows) < 2:
        raise ValueError("The file has no rows")

    header = [_fold(name) for name in rows[0]]
    columns = {
        key: [header.index(name) for name in names if name in header]
        for key, names in _ALIASES.items()
    }
    if not columns["wine_name"] and not columns["producer"]:
        raise ValueError("The file has no column with the wine's name")

    result = ReadResult()
    if columns["list"] and "winename" in header:
        result.format = "own"
    elif "iwine" in header:
        result.format = "cellartracker"
    elif "linktowine" in header or "regionalwinestyle" in header:
        result.format = "vivino"
    used = {index for found in columns.values() for index in found}
    result.unused_columns = [
        name.strip() for index, name in enumerate(rows[0])
        if index not in used and name.strip() and header[index] not in _IGNORED
    ]
    month_first = _month_first(
        rows[1:],
        columns["purchased_at"] + columns["expected_at"] + columns["consumed_at"],
        month_first or result.format == "cellartracker",
    )

    for number, row in enumerate(rows[1:], start=2):
        def get(key: str, row: list[str] = row) -> str:
            values = (_text(row[index]) for index in columns[key] if index < len(row))
            return next((value for value in values if value), "")

        name, producer = get("wine_name"), get("producer")
        if not name and not producer:
            result.skipped.append({"row": number, "reason": "no_name"})
            continue
        # CellarTracker's "Wine" starts with the producer.
        if result.format != "own" and producer and name.lower().startswith(producer.lower() + " "):
            name = name[len(producer):].strip()
        count = _number(get("quantity")) if columns["quantity"] else 1
        if count is None:
            count = 1
        if count < 1:
            result.skipped.append({"row": number, "reason": "no_bottles"})
            continue

        start, end = _year(get("aging_start_year")), _year(get("aging_end_year"))
        if start is None and end is None and (window := re.findall(r"\d{4}", get("window"))):
            start, end = _year(window[0]), _year(window[-1])
        peak = [_year(get("peak_start_year")), _year(get("peak_end_year"))]
        years = [year for year in (start, *peak, end) if year is not None]
        if years != sorted(years):
            start, end, peak = None, None, [None, None]

        wine_type = get("wine_type")
        location = [part for part in (get("place_note"), get("location"), get("bin")) if part]
        alcohol = _number(get("alcohol_pct"))
        price = _number(get("price"))
        link = get("saq_url")
        reason = get("consumed_reason").lower()
        wine: dict[str, Any] = {
            "wine_name": (name or producer)[:200],
            "producer": producer[:200],
            "vintage": _year(get("vintage")),
            "wine_type": wine_type if wine_type in WINE_TYPES else _wine_type(wine_type),
            "varietal": get("varietal")[:200],
            "region": get("region")[:200],
            "country": get("country")[:100],
            "size_ml": _size(get("size_ml")),
            "price": price if price and price > 0 else None,
            "purchased_at": _date(get("purchased_at"), month_first),
            "shop": get("shop")[:200],
            "aging_start_year": start,
            "aging_end_year": end,
            "peak_start_year": peak[0],
            "peak_end_year": peak[1],
            "rating": _rating(get("rating")),
            "notes": get("notes")[:2000],
            "serving_temp": _number(get("serving_temp")),
            "alcohol_pct": alcohol if alcohol and 0 < alcohol < 100 else None,
            "barcode": re.sub(r"\D", "", get("barcode")) if result.format != "cellartracker" else "",
            "saq_url": link if link.lower().startswith(("http://", "https://")) else "",
        }
        expected = _date(get("expected_at"), month_first)
        consumed = _date(get("consumed_at"), month_first)
        kind = get("list").lower()
        if kind not in _LISTS:
            kind = (
                "drunk" if consumed
                else "ordered" if expected and expected > today.isoformat()
                else "in_cellar"
            )
        wine["list"] = _LISTS[kind]
        if kind == "wishlist":
            wine["quantity"] = min(int(count), MAX_PER_ROW)
            count = 1
        elif kind == "drunk":
            wine |= {
                "consumed_at": consumed,
                "consumed_reason": reason if reason in CONSUME_REASONS else next(
                    (code for word, code in _REASONS if word in reason), "drank"
                ),
                "tasting_note": get("tasting_note")[:2000],
                "occasion": get("occasion")[:200],
                "cellar_name": get("location")[:100],
            }
        else:
            wine |= {
                "place": PLACE_ORDERED if kind == "ordered" else PLACE_STORAGE,
                "place_note": ", ".join(location)[:200],
                "expected_at": expected if kind == "ordered" else "",
            }
        if added := _date(get("added_at"), month_first):
            wine["created_at"] = added
        if own_id := (get("id") if result.format == "own" else ""):
            wine["id"] = own_id
        wine["file_row"] = number
        result.currency = result.currency or get("currency")
        for _ in range(min(int(count), MAX_PER_ROW)):
            result.wines.append(dict(wine))
        if len(result.wines) > MAX_BOTTLES:
            raise ValueError(f"The file has more than {MAX_BOTTLES} bottles")
    return result


def as_list(wines: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    """The wines for another list than the file says.

    The wish list has one entry for several bottles of a row; the others have
    one for each bottle.
    """
    result: list[dict[str, Any]] = []
    for wine in wines:
        if target != "wishlist":
            count = wine.get("quantity", 1)
            if len(result) + count > MAX_BOTTLES:
                raise ValueError(f"The file has more than {MAX_BOTTLES} bottles")
            one = {key: value for key, value in wine.items() if key != "quantity"}
            result += [{**one, "list": target} for _ in range(count)]
        elif wine["list"] == "wishlist":
            result.append(wine)
        elif result and result[-1]["file_row"] == wine["file_row"]:
            result[-1]["quantity"] += 1
        else:
            result.append({**wine, "list": target, "quantity": 1})
    return result


def preview(wines: list[dict[str, Any]], limit: int = 6) -> list[str]:
    """The first few wines, as names."""
    return list(dict.fromkeys(wine_title(wine) for wine in wines))[:limit]
