# Data Model: Powers That Matter

All datetimes are naive UTC, matching existing columns. "End of school day" means `school_day.end_of_school_day(now)` (research R4).

Migration: `migrations/versions/20261219_powers_that_matter.py`, `revision = "20261219_powers_that_matter"`, `down_revision = "20260923_equipment_catalogue_keys"`.

## Changed: `Ability` (`abilities`)

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `catalogue_key` | String(64) | yes | — | Unique index `uq_abilities_catalogue_key`. Null for teacher-created powers. Format `{class|universal}_{snake_name}`. Never changed by rename. |
| `is_customised` | Boolean | no | `false` | When true, `sync_default_powers` skips the row and reports it. |

Derived (not stored):

- `is_privilege` is `type == 'utility' and not special_effect`.
- `icon_url` is `power_catalogue.icon_url_for(self)`, or `None` for the fallback icon.

`special_effect` gains the value `'guard'` (Protect Ally). Existing values are `revive`, `full_heal`, `cheat_death` and `restore_power_full`.

`duration = 0` for defence powers means "until end of school day" (research R6).

Migration backfill: for rows with `is_default = true`, set `catalogue_key` where `(name, class_restriction)` matches an entry in `DEFAULT_ABILITIES`. Unmatched rows stay null, and the sync reports them.

## Changed: `StatusEffect` (`status_effects`)

| Column | Type | Null | Notes |
|---|---|---|---|
| `remaining_amount` | Integer | yes | Used only when `effect_type='shield'`. Starts at `amount` and decreases as HP loss is absorbed. The row is deleted at 0. |

A shield row has `effect_type='shield'`, `stat_affected='shield'`, `amount` (starting strength), `remaining_amount`, `expires_at`, and `source` (power name). New index `idx_status_effects_char_type_exp (character_id, effect_type, expires_at)`.

`Character.total_defense` is unchanged (it filters `stat_affected == 'defense'`, so it ignores shields).

## Changed: `BehaviorIncident` (`behavior_incidents`)

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `hp_requested` | Integer | no | `0` (backfilled `= hp_deducted`) | HP loss the teacher asked for |
| `hp_absorbed` | Integer | no | `0` | Absorbed by the incident character's own shields |
| `hp_redirected` | Integer | no | `0` | Sent to the guarding Warrior |
| `guarded_by_character_id` | Integer FK `characters.id` | yes | — | `ondelete='SET NULL'`, indexed |

`hp_deducted` keeps its meaning: HP actually lost by `character_id`.

**Invariant**: `hp_requested == hp_absorbed + hp_redirected + hp_deducted`. When `hp_redirected > 0`, `hp_absorbed == 0`, because a guard redirects the whole event before shields are considered (spec Story 4 scenario 4).

## New: `PrivilegeRequest` (`privilege_requests`)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | Integer PK | | |
| `character_id` | FK `characters.id` CASCADE | no | Requester; refunds go here |
| `classroom_id` | FK `classrooms.id` CASCADE | no | Classroom at request time; never moves |
| `ability_id` | FK `abilities.id` SET NULL | yes | Null if the power is later deleted |
| `ability_name` | String(64) | no | Snapshot (FR-010) |
| `ability_description` | Text | yes | Snapshot (FR-010) |
| `scope` | String(16) | no | `individual` or `clan` (from `target_type == 'all_allies'`) |
| `clan_id` | FK `clans.id` SET NULL | yes | Set when `scope='clan'` |
| `cost_held` | Integer | no | Activation cost deducted at request |
| `previous_last_used_at` | DateTime | yes | Restored to `CharacterAbility.last_used_at` on refund |
| `status` | String(16) | no | See state machine; default `pending` |
| `expires_at` | DateTime | no | End of school day at creation |
| `decided_at` | DateTime | yes | Set on any terminal transition |
| `decided_by_user_id` | FK `users.id` SET NULL | yes | Teacher for approve/deny; student's user for cancel; null for expire |
| `denial_reason` | String(200) | yes | Optional, deny only |
| `created_at` / `updated_at` | from `Base` | | |

Indexes:

- `idx_priv_req_class_status_created (classroom_id, status, created_at)` for the teacher queue.
- `idx_priv_req_char_status (character_id, status)` for student lists and duplicate checks.
- A partial unique index on `(character_id, ability_id) WHERE status = 'pending'` (SQLite and Postgres both support it via `sqlite_where`/`postgresql_where`). This enforces FR-005 at the database level as well as in the service.

### State machine

```text
             ┌── approve (teacher) ──▶ approved   (cost stays spent)
pending ─────┼── deny (teacher) ─────▶ denied     (refund, restore cooldown)
             ├── cancel (student) ───▶ cancelled  (refund, restore cooldown)
             └── now ≥ expires_at ───▶ expired    (refund, restore cooldown; lazy, R10)
```

- Only `pending` rows transition, using a conditional update (`WHERE status='pending' AND expires_at > now` for approve, deny and cancel). Terminal states are final.
- Approve and deny after `expires_at` return 409 `REQUEST_EXPIRED` and trigger the expiry transition.
- Refund: `character.power = min(character.max_power, character.power + cost_held)`. The `CharacterAbility.last_used_at` row, if it still exists, is set to `previous_last_used_at`.
- Each transition writes `AuditLog` `PRIVILEGE_DECISION` with `{request_id, from, to, cost_refunded}`. Creation writes `PRIVILEGE_REQUEST`.

## New: `ClassroomPrivilegeSetting` (`classroom_privilege_settings`)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | Integer PK | | |
| `classroom_id` | FK `classrooms.id` CASCADE | no | |
| `ability_id` | FK `abilities.id` CASCADE | no | |
| `enabled` | Boolean | no | |
| `updated_by_user_id` | FK `users.id` SET NULL | yes | |
| `created_at` / `updated_at` | from `Base` | | |

Unique `(classroom_id, ability_id)`. If no row exists, the privilege is enabled (FR-012). Disabling never touches existing requests (Story 2 scenario 4).

## New: `PowerGuard` (`power_guards`)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | Integer PK | | |
| `guardian_character_id` | FK `characters.id` CASCADE | no | Warrior who cast Protect Ally |
| `protected_character_id` | FK `characters.id` CASCADE | no | Must differ from guardian |
| `ability_id` | FK `abilities.id` SET NULL | yes | |
| `source` | String(64) | no | Power name snapshot |
| `status` | String(16) | no | `active`, `used`, `replaced` |
| `expires_at` | DateTime | no | End of school day |
| `used_at` | DateTime | yes | |
| `incident_id` | FK `behavior_incidents.id` SET NULL | yes | Set when used by an infraction |
| `created_at` / `updated_at` | from `Base` | | |

Index `idx_power_guard_protected_active (protected_character_id, status, expires_at)`.

Rules:

- At most one `active` guard per protected character. Granting a new one sets older active guards to `replaced` (no refund).
- A guard applies only if `status='active'`, `expires_at > now`, the guardian `is_active`, `guardian.clan_id == protected.clan_id` (not null), and `guardian.health > 0`. Otherwise it's skipped but left `active`, so it can still apply later the same day if the condition clears (for example, the Warrior is revived).

## Value object: `HpLossOutcome` (`app/services/protection.py`)

Returned by `apply_protected_hp_loss(character, amount, *, allow_redirect=True, now=None)`. It doesn't commit.

| Field | Type | Meaning |
|---|---|---|
| `requested` | int | Input `amount` |
| `absorbed` | int | By this character's shields |
| `redirected` | int | Sent to a guardian (`0` when `allow_redirect=False`) |
| `applied` | int | HP actually removed from `character` |
| `guardian` | Optional[Character] | Who took the redirect |
| `guardian_outcome` | Optional[HpLossOutcome] | Nested outcome for the guardian (its `redirected` is always 0) |
| `guard` | Optional[PowerGuard] | The guard consumed |
| `shields_consumed` | List[dict] | `{source, absorbed, remaining}` per shield touched |

Callers use `applied`/`health == 0` to decide `initiate_fall` for both the character and `guardian`.

## Catalogue changes (data, not schema)

See `contracts/catalogue.md` for the full 33-row table of key, type, special effect, power, duration and description.
