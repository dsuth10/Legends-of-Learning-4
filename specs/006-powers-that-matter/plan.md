# Implementation Plan: Powers That Matter

**Branch**: `006-powers-that-matter` (git: `cursor/powers-that-matter-7ce3`) | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/006-powers-that-matter/spec.md`

## Summary

Make all 33 default powers produce the outcome their descriptions promise:

1. **Privilege requests.** Utility powers without a special effect become privilege powers. Using one holds the activation cost and creates a `PrivilegeRequest`. The teacher approves or denies it from a queue. Denial, student cancellation or end-of-school-day expiry refunds the cost and restores the previous cooldown. Teachers can enable or disable individual privileges per classroom.
2. **Shields and guards.** Defence powers create a `shield` status effect with a remaining strength. One new service, `apply_protected_hp_loss`, is used by every behaviour-type HP loss path (infraction deduction, clan cascade, audio meter session and the legacy volume penalty). It redirects through an active Warrior `PowerGuard` first, then consumes shields oldest first. Each behaviour incident records the requested, absorbed, redirected and applied HP.
3. **Accurate catalogue.**
   - Buffs grant spendable power, capped at the target's maximum.
   - Unbreakable becomes a defence (shield) power and Protect Ally gets a `guard` special effect.
   - Heals other than Revive refuse fallen targets.
   - All 33 descriptions are rewritten to match.
4. **Stable identity.** `Ability` gains `catalogue_key` (`{class}_{snake_name}`) and `is_customised`, following the equipment catalogue precedent (`20260923_equipment_catalogue_keys`). `flask sync-powers` updates uncustomised defaults in place and reports what it skipped. Icons resolve to `static/images/powers/{catalogue_key}.png` when the file exists and fall back to the current type icon otherwise.

"End of school day" is the next local midnight in a new `SCHOOL_TIMEZONE` setting. The app currently has no timezone handling, and UTC midnight falls at 10 am in Brisbane, mid-lesson.

## Technical Context

**Language/Version**: Python 3.12 (constitution floor 3.8; `zoneinfo` requires 3.9+, already satisfied)

**Primary Dependencies**: Flask 3, Flask-SQLAlchemy 3.1 / SQLAlchemy 2, Alembic, Flask-Login, Pydantic 2 (request bodies for new JSON routes), Jinja2. Adds `tzdata` so `zoneinfo` works on Windows hosts (the repo's Speckit scripts are PowerShell, so Windows is a deployment target).

**Storage**: SQLite by default (`instance/legends.db`); Postgres-compatible SQLAlchemy. One Alembic migration adds 3 tables and 7 columns and backfills `abilities.catalogue_key` for default rows.

**Testing**: pytest with `tests/conftest.py` fixtures (temp SQLite plus `alembic upgrade`, `client`, `truncate_tables`). Follows the helper style in `tests/test_powers.py` (`_make_teacher_student_character`).

**Target Platform**: Classroom web app (teacher projector/laptop, student Chromebooks/tablets)

**Project Type**: Server-rendered Flask web application with fetch-based JSON endpoints

**Performance Goals**: Teacher queue and nav badge add at most 2 indexed queries per teacher page view. HP-loss resolution for a class-wide audio trigger (~30 characters) stays within one request without N+1 guard/shield lookups (prefetch per batch).

**Constraints**:
- No background scheduler is running in production (`scheduled_tasks.py` is Celery-commented), so expiry is evaluated lazily and idempotently on read and write.
- No CSRF middleware is active; new JSON routes follow the existing same-origin `fetch` + `SameSite=Lax` pattern and do not add CSRF.
- Single teacher per classroom (`Classroom.teacher_id`), so "first decision wins" only needs a conditional update, not locking.

**Scale/Scope**: About 30 students per class and a few classes per teacher. Requests are expected to number in the tens per day. 33 default powers.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design. Source: `constitution.md`.*

| Gate | Status | Notes |
|---|---|---|
| Business logic in `app/services/`, routes thin | PASS | New `privileges.py`, `protection.py`, `school_day.py` services; routes call them and format JSON. |
| Alembic for all schema changes; no `create_all` | PASS | `migrations/versions/20261219_powers_that_matter.py`, `down_revision = "20260923_equipment_catalogue_keys"`. Data correction is in `flask sync-powers`, not in the migration (matches equipment precedent). |
| Models inherit `Base`, explicit `__tablename__`, FK `ondelete`, indexes on FKs | PASS | See `data-model.md`. |
| Files under ~500 lines | PASS with care | `ability_data.py` is 563 lines today and grows by ~33 `catalogue_key` lines. The sync/update logic moves to a new `app/services/power_catalogue.py` so the data module holds data only. New models go in `app/models/power_effects.py`, not in `ability.py` or `character.py`. |
| Tests for all new features, success and error cases | PASS | Three new test modules plus updates to `tests/test_powers.py`; see `quickstart.md`. |
| Pydantic for request validation; `{"success": ...}` responses | PASS | New request bodies (deny reason, settings toggle) use Pydantic models as in `classroom_tools`/adventures. Existing `/student/abilities/use` keeps its manual parsing and response shape, extended with `request`. |
| Authorization checks | PASS | Teacher routes verify `Classroom.teacher_id == current_user.id` for the request's classroom. Students can only list or cancel requests for their own active character. |
| Transactions for multi-step operations | PASS | Cost hold plus request creation, and refund plus state change, are committed together. `apply_protected_hp_loss` never commits; callers own the transaction. |
| Naming: Sorcerer/Warrior/Druid; plural snake table names | PASS | `privilege_requests`, `classroom_privilege_settings`, `power_guards`. |

**Post-design re-check**: PASS. No violations, so Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/006-powers-that-matter/
├── spec.md
├── plan.md              # This file
├── research.md          # Phase 0 decisions
├── data-model.md        # Phase 1 entities, columns, state machine
├── quickstart.md        # Phase 1 setup, manual walkthrough, test commands
├── contracts/
│   ├── powers-api.md    # HTTP contracts (student + teacher)
│   └── catalogue.md     # 33-power effect/description/key table
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit.tasks — not created here)
```

### Source Code (repository root)

```text
app/
├── __init__.py                      # SCHOOL_TIMEZONE config
├── commands.py                      # sync-powers → power_catalogue.sync_default_powers + report
├── models/
│   ├── ability.py                   # + catalogue_key, is_customised, is_privilege property
│   ├── ability_data.py              # + catalogue_key per row, corrected descriptions/effects
│   ├── behavior.py                  # BehaviorIncident + hp_requested/absorbed/redirected, guarded_by
│   ├── character.py                 # StatusEffect + remaining_amount; total_defense ignores shields
│   ├── audit.py                     # + PRIVILEGE_REQUEST, PRIVILEGE_DECISION, HP_PROTECTED event types
│   ├── power_effects.py             # NEW: PrivilegeRequest, ClassroomPrivilegeSetting, PowerGuard
│   └── __init__.py                  # register new models
├── services/
│   ├── school_day.py                # NEW: school_tz(), end_of_school_day(now)
│   ├── protection.py                # NEW: grant_shield, grant_guard, apply_protected_hp_loss, active_protection
│   ├── privileges.py                # NEW: is_enabled, create/approve/deny/cancel, expire_stale, pending counts
│   ├── power_catalogue.py           # NEW: catalogue_key_for, sync_default_powers, icon_url_for
│   ├── abilities.py                 # buff→grant power; defence→shield/guard; heal refuses fallen
│   ├── behavior.py                  # deduct + cascade use apply_protected_hp_loss; warrior fall
│   ├── audio_meter.py               # record_trigger uses apply_protected_hp_loss
│   └── student_chrome.py            # power icon: image URL when present, ligature fallback
├── routes/
│   ├── student/abilities.py         # privilege branch in /use; GET requests; POST cancel
│   ├── student_main.py              # powers/character views pass requests, shields, guards, disabled set
│   └── teacher/
│       ├── privileges.py            # NEW: queue page, approve/deny, per-class settings
│       ├── classroom_tools.py       # api_volume_penalty uses apply_protected_hp_loss
│       ├── blueprint.py             # context processor: pending_privilege_count
│       └── __init__.py              # import privileges routes
└── templates/
    ├── student/powers.html          # pending/unavailable states, "My requests" panel, cancel
    ├── student/character_new.html   # active shields and guards
    ├── teacher/base_dashboard.html  # "Requests" nav link + count badge
    ├── teacher/privileges.html      # NEW: queue + history + per-class toggles
    └── teacher/student_characters.html  # deduction alert shows absorbed/redirected

migrations/versions/20261219_powers_that_matter.py   # NEW
static/images/powers/                                 # NEW (empty + .gitkeep; Batch B art lands here)
requirements.txt                                      # + tzdata

tests/
├── test_powers.py                   # update buff expectations; heal-at-0 refusal
├── test_privileges.py               # NEW: request lifecycle, refunds, settings, auth
├── test_protection.py               # NEW: shields, guards, incident arithmetic, cascade, audio meter
└── test_power_catalogue.py          # NEW: keys, sync update/skip/idempotence, icon fallback, 33-power audit
```

**Structure Decision**: Single Flask application. New behaviour lives in four new service modules and one new model module, keeping existing large files from growing past the 500-line guideline. Every HP-loss path in scope (FR-016) goes through `protection.apply_protected_hp_loss`. Adventure consequences and ability attacks are intentionally not routed through it (spec scope: behaviour, cascade, audio meter).

## Delivery order (maps to spec priorities)

1. **Foundation**: migration, models, `school_day`, `catalogue_key`/`is_customised`, `tzdata`.
2. **P1, Stories 1–2**: `privileges` service, `/use` branch, student request panel, teacher queue/badge/settings. Shippable alone.
3. **P2, Stories 3–4**: `protection` service, defence/guard execution, four HP-loss call sites, incident breakdown, student shield display.
4. **P2, Story 5**: buff, heal and description corrections in `ability_data.py` and `abilities.py`.
5. **P3, Story 6**: `power_catalogue.sync_default_powers`, `sync-powers` report, icon resolution, then update `Ideas/ART_ASSET_WORKLIST.md` §4 to mark the effect contract resolved.

## Risks

| Risk | Mitigation |
|---|---|
| Existing databases keep old effects until `flask sync-powers` runs | Quickstart and the migration docstring both say to run it. The sync is idempotent, and SC-006 is tested on a pre-feature fixture. |
| Changing `buff` semantics affects teacher-created buff powers | Intended: spec FR-024 applies to the power type. Documented in research R5; teacher-created buff powers now grant power instead of raising the ceiling. |
| `total_defense` currently sums all `defense` status effects; shields must not double-count | Shields use `stat_affected='shield'`, so `total_defense` is unchanged for them. Old `protect` rows expire naturally. |
| Lazy expiry never runs if nobody visits | Expiry runs on every student `/use`, student powers page, teacher queue and nav badge. A stale pending request can't be decided after its expiry time: decisions re-check `expires_at`. |
| Audio meter HP loss does not trigger the fallen flow today | Out of scope; the behaviour is preserved. Noted in research R8. |

## Complexity Tracking

No constitution violations.
