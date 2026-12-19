"""Default power catalogue identity, sync, and icons (spec 006)."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional

ICON_DIR = "images/powers"

# Fields the sync may correct on uncustomised defaults. Names, levels, PP, tier and
# class are frozen by user decision (23 September 2026).
SYNCED_FIELDS = (
    "description",
    "type",
    "power",
    "cost",
    "cooldown",
    "duration",
    "target_type",
    "special_effect",
)


def catalogue_key_for(name: str, class_restriction: Optional[str]) -> str:
    """``{class|universal}_{snake_name}``; apostrophes dropped, other symbols become ``_``."""
    prefix = (class_restriction or "universal").strip().lower() or "universal"
    slug = (name or "").lower().replace("'", "").replace("\u2019", "")
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    return f"{prefix}_{slug}"


def _catalogue_index() -> Dict[tuple, Dict[str, Any]]:
    from app.models.ability_data import ABILITY_DATA

    return {(item["name"], item.get("class_restriction")): item for item in ABILITY_DATA}


def _row_value(row, field):
    value = getattr(row, field, None)
    if field == "special_effect":
        return (value or None)
    return value


def _item_value(item, field):
    defaults = {"cooldown": 0, "duration": 1, "target_type": "self", "special_effect": None}
    value = item.get(field, defaults.get(field))
    if field == "special_effect":
        return value or None
    return value


def sync_default_powers(db, ability_model) -> Dict[str, Any]:
    """Key, insert, and correct default powers. Idempotent. Commits.

    Returns ``{inserted, updated, keyed, unchanged, skipped_customised: [names]}``.
    """
    index = _catalogue_index()
    report: Dict[str, Any] = {
        "inserted": 0,
        "updated": 0,
        "keyed": 0,
        "unchanged": 0,
        "skipped_customised": [],
    }
    rows = ability_model.query.filter_by(is_default=True).all()
    by_identity = {(r.name, r.class_restriction): r for r in rows}
    taken_keys = {r.catalogue_key for r in ability_model.query.all() if r.catalogue_key}

    # 1. Assign missing keys to matching defaults.
    for identity, item in index.items():
        row = by_identity.get(identity)
        if row is None or row.catalogue_key:
            continue
        key = item.get("catalogue_key") or catalogue_key_for(item["name"], item.get("class_restriction"))
        if key in taken_keys:
            continue
        row.catalogue_key = key
        taken_keys.add(key)
        report["keyed"] += 1

    # 2. Insert missing defaults (keyed).
    name_to_row = {r.name: r for r in ability_model.query.all()}
    new_rows: List[Any] = []
    for identity, item in index.items():
        if identity in by_identity or item["name"] in name_to_row:
            continue
        key = item.get("catalogue_key") or catalogue_key_for(item["name"], item.get("class_restriction"))
        row = ability_model(
            name=item["name"],
            type=item["type"],
            description=item.get("description"),
            level_requirement=item["level_requirement"],
            power=item["power"],
            cost=item["cost"],
            cooldown=item.get("cooldown", 0),
            duration=item.get("duration", 1),
            tier=item["tier"],
            class_restriction=item.get("class_restriction"),
            target_type=item.get("target_type", "self"),
            pp_cost=item.get("pp_cost", 1),
            is_default=True,
            created_by_teacher_id=None,
            prerequisite_id=None,
            special_effect=item.get("special_effect"),
            catalogue_key=key if key not in taken_keys else None,
        )
        db.session.add(row)
        taken_keys.add(key)
        name_to_row[item["name"]] = row
        new_rows.append(row)
        report["inserted"] += 1

    db.session.flush()

    # 3. Correct uncustomised keyed defaults.
    keyed_rows = {
        r.catalogue_key: r
        for r in ability_model.query.filter(ability_model.catalogue_key.isnot(None)).all()
    }
    for identity, item in index.items():
        key = item.get("catalogue_key") or catalogue_key_for(item["name"], item.get("class_restriction"))
        row = keyed_rows.get(key)
        if row is None or row in new_rows:
            continue
        if row.is_customised:
            report["skipped_customised"].append(row.name)
            continue
        changed = False
        for field in SYNCED_FIELDS:
            want = _item_value(item, field)
            if _row_value(row, field) != want:
                setattr(row, field, want)
                changed = True
        if changed:
            report["updated"] += 1
        else:
            report["unchanged"] += 1

    # 4. Re-wire prerequisites for uncustomised defaults, including a parent
    # that was just reinserted (the child's old prerequisite_id is stale).
    name_to_row = {r.name: r for r in ability_model.query.all()}
    for identity, item in index.items():
        row = name_to_row.get(item["name"])
        if row is None or not row.is_default or row.is_customised:
            continue
        if (row.name, row.class_restriction) != identity:
            continue
        prereq = item.get("prerequisite")
        parent = name_to_row.get(prereq) if prereq else None
        want = parent.id if parent is not None and parent.id else None
        if row.prerequisite_id != want:
            row.prerequisite_id = want

    db.session.commit()
    return report


@lru_cache(maxsize=256)
def _icon_exists(static_folder: str, key: str) -> bool:
    return os.path.isfile(os.path.join(static_folder, ICON_DIR, f"{key}.png"))


def clear_icon_cache() -> None:
    _icon_exists.cache_clear()


def icon_url_for(ability: Any) -> Optional[str]:
    """``/static/images/powers/{catalogue_key}.png`` when the file exists, else None."""
    if ability is None:
        return None
    key = ability.get("catalogue_key") if isinstance(ability, dict) else getattr(ability, "catalogue_key", None)
    if not key:
        return None
    try:
        from flask import current_app, has_app_context, url_for

        if not has_app_context():
            return None
        static_folder = current_app.static_folder or ""
        if not _icon_exists(static_folder, key):
            return None
        return url_for("static", filename=f"{ICON_DIR}/{key}.png")
    except Exception:  # pragma: no cover
        return None
