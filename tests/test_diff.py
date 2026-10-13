import os

import pytest

from criterion_closet_bot.diff import compute_diff
from criterion_closet_bot.export import carry_over, read_json, write_json
from criterion_closet_bot.lock import run_lock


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
    write_json([{"a": 1}], tmp_path / "x.json")
    assert read_json(tmp_path / "x.json") == [{"a": 1}]
    write_json([{"a": "é"}], tmp_path / "y.json")
    assert read_json(tmp_path / "y.json") == [{"a": "é"}]
    assert "é" in (tmp_path / "y.json").read_text(encoding="utf-8")  # not escaped


def test_diff_can_compare_only_given_fields():
    old = [{"shop_url": "a", "name": "A", "picks": []}]
    new = [{"shop_url": "a", "name": "A", "picks": [1], "details_crawled_at": "t"}]
    assert compute_diff(old, new, "shop_url", fields=("name", "shop_url"))["changed"] == []
    changed = compute_diff(old, [{"shop_url": "a", "name": "B"}], "shop_url", fields=("name", "shop_url"))["changed"]
    assert changed[0]["changes"] == {"name": ["A", "B"]}


def test_carry_over_keeps_detail_fields_for_matching_records():
    previous = [
        {"shop_url": "a", "name": "A", "video_url": "v", "picks": [1], "details_crawled_at": "t"},
        {"shop_url": "gone", "name": "G", "video_url": "x", "details_crawled_at": "t"},
    ]
    current = [{"shop_url": "new", "name": "N"}, {"shop_url": "a", "name": "A2"}]
    out = carry_over(previous, current, "shop_url", ("video_url", "picks", "details_crawled_at"))
    assert out[0] == {"shop_url": "new", "name": "N"}  # new interview has no details yet
    assert out[1] == {"shop_url": "a", "name": "A2", "video_url": "v", "picks": [1], "details_crawled_at": "t"}
    assert carry_over(None, current, "shop_url", ("video_url",)) == current


def test_write_json_is_atomic_and_leaves_no_temp_files(tmp_path):
    write_json([{"a": 1}], tmp_path / "x.json")
    write_json([{"a": 2}], tmp_path / "x.json")
    assert read_json(tmp_path / "x.json") == [{"a": 2}]
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_lock_blocks_second_run_and_releases(tmp_path):
    with run_lock(tmp_path):
        with pytest.raises(SystemExit):
            with run_lock(tmp_path):
                pass
    with run_lock(tmp_path):  # released after the first run, even though the second one failed
        pass
    assert not (tmp_path / ".lock").exists()


def test_stale_lock_is_replaced(tmp_path):
    lock = tmp_path / ".lock"
    lock.write_text("old")
    os.utime(lock, (0, 0))
    with run_lock(tmp_path):
        pass
