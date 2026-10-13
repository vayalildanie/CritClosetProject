"""Compare two runs of a crawler's records."""


def compute_diff(old: list[dict], new: list[dict], key: str, fields=None) -> dict:
    """Return records added, removed and changed between `old` and `new`, matched on the `key` field.

    Changed entries look like {"key": ..., "title": ..., "changes": {field: [old_value, new_value]}}.
    With `fields`, only those fields are compared (so data added by another crawler is not a change).
    Records with an empty key are ignored, and a repeated key keeps its last record.
    """
    old_by_key = {r[key]: r for r in old if r.get(key)}
    new_by_key = {r[key]: r for r in new if r.get(key)}

    added = [r for k, r in new_by_key.items() if k not in old_by_key]
    removed = [r for k, r in old_by_key.items() if k not in new_by_key]
    changed = []
    for k, new_rec in new_by_key.items():
        old_rec = old_by_key.get(k)
        if old_rec is None:
            continue
        changes = {
            field: [old_rec.get(field), new_rec.get(field)]
            for field in (set(fields) if fields else new_rec.keys() | old_rec.keys())
            if old_rec.get(field) != new_rec.get(field)
        }
        if changes:
            label = new_rec.get("title") or new_rec.get("name")
            changed.append({"key": k, "title": label, "changes": dict(sorted(changes.items()))})

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "counts": {"previous": len(old_by_key), "current": len(new_by_key)},
    }
