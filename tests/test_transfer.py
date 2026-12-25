"""Reading wine lists from files."""
from __future__ import annotations

from datetime import date

import pytest

from custom_components.wine_cellar_manager.transfer import (
    _number,
    _rating,
    _size,
    _wine_type,
    as_list,
    read_wines,
)

TODAY = date(2026, 12, 24)


@pytest.mark.parametrize(("text", "number"), [
    ("12", 12), ("12.50", 12.5), ("12,50", 12.5), ("$ 1,234.50", 1234.5), ("1.234,50 €", 1234.5), ("1,234", 1234),
    ("1.234.567", 1234567), ("13,5 %", 13.5), ("CHF 1'200.-", 1200), ("0,375", 0.375), ("free", None), ("", None)])
def test_numbers(text, number) -> None:
    assert _number(text) == number


@pytest.mark.parametrize(("text", "ml"), [
    ("750ml", 750), ("1.5L", 1500), ("75 cl", 750), ("0,375 l", 375), ("1500", 1500), ("Magnum", 1500),
    ("Double Magnum", 3000), ("Demi", 375), ("1.5", 1500), ("?", None)])
def test_sizes(text, ml) -> None:
    assert _size(text) == ml


@pytest.mark.parametrize(("text", "wine_type"), [
    ("Red", "red"), ("White - Sparkling", "sparkling"), ("Rosé", "rosé"), ("White - Sweet/Dessert", "sweet"),
    ("Red - Fortified", "sweet"), ("Red Wine", "red"), ("Vin blanc", "white"), ("Weißwein", "white"), ("Rotwein", "red"),
    ("Orange", "orange"), ("Rosso", "red"), ("Rosato", "rosé"), ("", "unset"), ("Sake", "unset")])
def test_types(text, wine_type) -> None:
    assert _wine_type(text) == wine_type


def test_ratings() -> None:
    assert [_rating(text) for text in ("4.5", "92", "17", "0", "", "101")] == [4.5, 4.6, 4.25, None, None, None]


def test_cellartracker() -> None:
    text = (
        "iWine,Barcode,Location,Bin,Size,Currency,Price,StoreName,PurchaseDate,BottleNote,Vintage,Wine,Country,Region,Producer,Type,Varietal,BeginConsume,EndConsume,MY,CT,Quantity\r\n"
        '1,0123,Cellar,"Rack 2",1.5L,USD,45.00,K&L,3/14/2025,"For Dad, later",2017,"Vietti Barolo Castiglione",Italy,Piedmont,Vietti,Red,Nebbiolo,2024,2035,93,91.2,2\r\n'
        "2,,,,750ml,USD,0,,,,1001,Krug Grande Cuvée,France,Champagne,Krug,White - Sparkling,Champagne Blend,9999,9999,,,1\r\n"
        "3,,,,750ml,USD,9,,,,2020,,,,,Red,,,,,,1\r\n"
    )
    found = read_wines(text, TODAY)
    assert (found.format, found.currency, len(found.wines)) == ("cellartracker", "USD", 3)
    first, _, krug = found.wines
    assert first["wine_name"] == "Barolo Castiglione"
    assert (first["producer"], first["vintage"], first["size_ml"], first["price"], first["shop"]) == ("Vietti", 2017, 1500, 45, "K&L")
    assert (first["purchased_at"], first["place_note"], first["notes"]) == ("2025-03-14", "Cellar, Rack 2", "For Dad, later")
    assert (first["aging_start_year"], first["aging_end_year"], first["rating"], first["wine_type"]) == (2024, 2035, 4.65, "red")
    # Their numbers for "none".
    assert (krug["wine_name"], krug["vintage"], krug["aging_end_year"], krug["price"], krug["wine_type"]) == ("Grande Cuvée", None, None, None, "sparkling")
    assert found.skipped == [{"row": 4, "reason": "no_name"}]
    assert found.unused_columns == ["CT"]


def test_vivino() -> None:
    text = (
        "Winery,Wine name,Vintage,Region,Country,Regional wine style,Average rating,Scan date,Your rating,Your review,Personal Note,Wine type,Drinking Window,Link to wine,User cellar count\n"
        "Fontanafredda,Barolo,2019,Barolo,Italy,Italian Barolo,4.1,2025-01-02,4.5,Great,,Red Wine,2024 - 2034,https://www.vivino.com/w/1,3\n"
        "Other,Gone,2018,X,Italy,,3.0,2025-01-02,,,,White Wine,,https://www.vivino.com/w/2,0\n"
    )
    found = read_wines(text, TODAY)
    assert (found.format, len(found.wines)) == ("vivino", 3)
    wine = found.wines[0]
    assert (wine["rating"], wine["notes"], wine["aging_start_year"], wine["aging_end_year"], wine["list"]) == (4.5, "Great", 2024, 2034, "bottles")
    assert found.skipped == [{"row": 3, "reason": "no_bottles"}]


def test_a_list_of_ones_own() -> None:
    """Semicolons, French names, and days first."""
    text = "\ufeffNom;Domaine;Millésime;Couleur;Prix;Date d'achat;Bouteilles;À boire de;À boire avant;Truc\nChablis;Laroche;2021;Blanc;24,90 €;25/12/2025;2;2023;2020;x\n"
    found = read_wines(text, TODAY)
    assert (found.format, len(found.wines), found.unused_columns) == ("other", 2, ["Truc"])
    wine = found.wines[0]
    assert (wine["wine_name"], wine["producer"], wine["vintage"], wine["wine_type"], wine["price"], wine["purchased_at"]) == (
        "Chablis", "Laroche", 2021, "white", 24.9, "2025-12-25")
    # A window that ends before it starts is left out, not the wine.
    assert (wine["aging_start_year"], wine["aging_end_year"]) == (None, None)


def test_drunk_and_ordered_bottles() -> None:
    text = "Wine,Consumed,ConsumptionType,ConsumptionNote,DeliveryDate\nA,2025-05-06,Spoiled (corked/oxidized) and returned,Bad luck,\nB,,,,2027-02-01\nC,,,,2025-02-01\n"
    a, b, c = read_wines(text, TODAY).wines
    assert (a["list"], a["consumed_at"], a["consumed_reason"], a["tasting_note"]) == ("consumed_bottles", "2025-05-06", "corked", "Bad luck")
    assert (b["place"], b["expected_at"]) == ("ordered", "2027-02-01")
    assert (c["place"], c["expected_at"]) == ("storage", "")


@pytest.mark.parametrize(("text", "why"), [
    ("PK\x03\x04", "not a CSV"), ("", "no rows"), ("Wine\n", "no rows"), ("Foo,Bar\n1,2\n", "no column"),
    ("Wine,Quantity\n" + "A,240\n" * 50, "more than")])
def test_unusable_files_say_why(text, why) -> None:
    with pytest.raises(ValueError, match=why):
        read_wines(text, TODAY)


def test_an_open_quotation_mark_swallows_no_rows() -> None:
    with pytest.raises(ValueError, match="quotation mark"):
        read_wines('wine,qty\nA,1\n"B,2\nC,3\n', TODAY)


def test_rows_change_with_their_list() -> None:
    wines = read_wines("wine,qty\nA,6\nB,1\n", TODAY).wines
    assert [(w["wine_name"], w["quantity"]) for w in as_list(wines, "wishlist")] == [("A", 6), ("B", 1)]
    wishes = read_wines("list,wine_name,quantity\nwishlist,A,3\n", TODAY).wines
    assert [w["list"] for w in as_list(wishes, "bottles")] == ["bottles"] * 3
