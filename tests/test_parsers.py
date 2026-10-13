from pathlib import Path

from criterion_closet_bot import interviews, movies

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_interviews_parse():
    records = interviews.parse(_read("closet_picks.html"))
    assert len(records) == 4
    first = records[0]
    assert first["name"] == "Glenn Close"
    assert first["title"] == "Glenn Close’s Closet Picks"
    assert first["filmed_date"] == "Sep 18, 2026"
    assert first["shop_url"] == "https://www.criterion.com/shop/collection/1012-glenn-close-s-closet-picks"
    assert all(r["shop_url"] and r["filmed_date"] for r in records)


def test_clean_name_variants():
    assert interviews.clean_name("Wim Wenders’ Closet Picks") == "Wim Wenders"
    assert interviews.clean_name("Wes Anderson’s Mobile Closet Picks") == "Wes Anderson"
    assert interviews.clean_name("Ari Aster’s Closet Picks 2023") == "Ari Aster"
    assert interviews.clean_name("Something Else") == "Something Else"


def test_movies_parse():
    records = movies.parse(_read("movies.html"))
    assert len(records) == 3
    film, _, boxset = records
    assert film == {
        "spine": "482",
        "title": "2 or 3 Things I Know About Her",
        "director": "Jean-Luc Godard",
        "country": "France",
        "year": "1967",
        "type": "film",
        "url": "https://www.criterion.com/films/1333-2-or-3-things-i-know-about-her",
        "image_url": film["image_url"],
        "available_date": None,
    }
    assert boxset["type"] == "boxset"
    assert boxset["director"] == boxset["year"] == ""
    assert all(r["available_date"] is None for r in records)
