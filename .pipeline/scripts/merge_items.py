"""Add the items from a staged delta to items.json.

The Kaggle kernel returns icons only; nothing downstream ever wrote the new
records, so without this the repository never learns an item exists and the
next delta computation asks for the same icons again.

Input is the `needed.json` that stage_delta.py produced -- shortname, itemid,
name and category for every item that was missing from the repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".pipeline"))
import reconcile as rec  # noqa: E402

CATEGORY_MAP = {
    "ammunition": "ammo", "attire": "attire", "component": "components",
    "construction": "construction", "electrical": "electrical", "food": "food",
    "fun": "fun", "items": "items", "medical": "medical", "misc": "misc",
    "resources": "resources", "tool": "tools", "tools": "tools",
    "traps": "traps", "weapon": "weapons", "weapons": "weapons",
}
DEFAULT_CATEGORY = "items"

VALID = {"ammo", "attire", "components", "construction", "electrical", "food",
         "fun", "items", "medical", "misc", "resources", "tools", "traps", "weapons"}


def normalize_category(raw: object) -> str:
    """The game's category spelling (any case, singular or plural) as one of the repository's folder names;
    anything unknown becomes `items`.
    """
    if not isinstance(raw, str):
        return DEFAULT_CATEGORY
    key = raw.strip().lower()
    mapped = CATEGORY_MAP.get(key, key if key in VALID else DEFAULT_CATEGORY)
    return mapped if mapped in VALID else DEFAULT_CATEGORY


def load_items(path: Path) -> list[dict]:
    """The records of items.json, from a plain list or from an object with an `items` list."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    items = data.get("items")
    if not isinstance(items, list):
        raise SystemExit(f"{path}: no item list found")
    return items


def main() -> int:
    """Adds the delta items to items.json. With --manifest only the items the kernel actually produced icons for are merged;
    the rest stay for the next run, and a missing manifest stops the merge. An item whose itemid belongs to exactly one
    other record and is marked merge_by_id is a rename of that record: it is renamed and its icons move, no new
    record is added. Already known shortnames are skipped. --dry-run only prints.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Merge delta items into items.json")
    ap.add_argument("--repo-dir", type=Path, default=Path("."))
    ap.add_argument("--needed", type=Path, required=True, help="needed.json from stage_delta.py")
    ap.add_argument("--manifest", type=Path, default=None,
                    help="kernel manifest.json; when given, only items it actually wrote are merged")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    items_path = args.repo_dir / "items.json"
    if not items_path.is_file():
        raise SystemExit(f"not found: {items_path}")
    items = load_items(items_path)

    delta = json.loads(args.needed.read_text(encoding="utf-8"))
    wanted = delta.get("items", []) if isinstance(delta, dict) else delta

    only: set[str] | None = None
    if args.manifest and not args.manifest.is_file():
        # missing manifest
        raise SystemExit(f"kernel manifest not found: {args.manifest} — the kernel produced no icons, refusing to merge")
    if args.manifest and args.manifest.is_file():
        man = json.loads(args.manifest.read_text(encoding="utf-8"))
        produced = man.get("items")
        if produced:
            only = set(produced)
            print(f"kernel wrote {len(only)} icon(s); the rest are left for the next run")
        else:
            only = None

    known = {i.get("image_name") for i in items}
    added: list[dict] = []
    renamed: list[tuple[dict, str, str]] = []
    for entry in wanted:
        key = entry.get("shortname")
        if not key or key in known:
            continue
        if only is not None and key not in only:
            continue
        en = entry.get("name") or key
        record = {
            "id": entry.get("itemid"),
            "image_name": key,
            "name": {"en": en, "ru": en},
            "category": normalize_category(entry.get("category")),
        }
        itemid = entry.get("itemid")
        match = [i for i in items if i.get("id") == itemid and i.get("image_name") != key]
        if entry.get("merge_by_id") and itemid is not None and len(match) == 1:
            old_rec = match[0]
            old_key = old_rec.get("image_name") or ""
            renamed.append((old_rec, old_key, str(record["image_name"])))
            known.discard(old_key)
            known.add(key)
            old_rec["image_name"] = key
            if en:
                old_rec.setdefault("name", {})["en"] = en
            continue
        added.append(record)
        known.add(key)

    if not added and not renamed:
        print("nothing to add; items.json is unchanged")
        return 0

    by_category: dict[str, int] = {}
    for record in added:
        by_category[record["category"]] = by_category.get(record["category"], 0) + 1

    if not args.dry_run:
        items.extend(added)
        for old_rec, old_key, new_key in renamed:
            rec.move_icon_files(
                args.repo_dir, str(old_rec.get("category")), old_key,
                str(old_rec.get("category")), new_key)
        if added or renamed:
            items_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    for old_rec, old_key, new_key in renamed:
        print(f"  ~ renamed by id {old_rec.get('id')}: {old_key} -> {new_key}")
    print(f"+{len(added)} item(s): " + ", ".join(f"{c}={n}" for c, n in sorted(by_category.items())))
    for record in added[:12]:
        print(f"  + [{record['category']}] {record['image_name']} - {record['name']['en']}")
    if len(added) > 12:
        print(f"  ... and {len(added) - 12} more")
    print(f"items.json: {len(items) - len(added)} -> {len(items)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())