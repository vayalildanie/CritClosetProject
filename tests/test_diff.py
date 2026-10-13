from criterion_closet_bot.diff import compute_diff
from criterion_closet_bot.export import read_csv, read_json, write_csv, write_json


def _movie(url, title="T", year="1990"):
    return {"url": url, "title": title, "year": year}


def test_added_removed_changed():
    old = [_movie("a"), _movie("b", year="1950"), _movie("c")]
    new = [_movie("a"), _movie("b", year="1951"), _movie("d")]
    diff = compute_diff(old, new, "url")
    assert [r["url"] for r in diff["added"]] == ["d"]
    assert [r["url"] for r in diff["removed"]] == ["c"]
    assert diff["changed"] == [{"key": "b", "title": "T", "changes": {"year": ["1950", "1951"]}}]
    assert diff["counts"] == {"previous": 3, "current": 3}


def test_identical_runs_have_no_changes():
    rows = [_movie("a"), _movie("b")]
    diff = compute_diff(rows, list(rows), "url")
    assert diff["added"] == diff["removed"] == diff["changed"] == []


def test_records_without_key_are_ignored():
    diff = compute_diff([{"shop_url": None, "name": "x"}], [{"shop_url": None, "name": "y"}], "shop_url")
    assert diff["added"] == diff["removed"] == diff["changed"] == []
    assert diff["counts"] == {"previous": 0, "current": 0}


def test_roundtrip_readers(tmp_path):
    assert read_json(tmp_path / "missing.json") is None
    assert read_csv(tmp_path / "missing.csv") is None
    write_json([{"a": 1}], tmp_path / "x.json")
    assert read_json(tmp_path / "x.json") == [{"a": 1}]
    write_csv([{"a": "1", "b": "é"}], tmp_path / "x.csv", ["a", "b"])
    assert read_csv(tmp_path / "x.csv") == [{"a": "1", "b": "é"}]
