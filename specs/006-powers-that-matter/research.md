# Phase 0 Research: Powers That Matter

Each entry records a decision, its rationale, and the alternatives considered. Facts about current code are cited by file so they can be re-checked.

## R1. Which powers are privilege powers

- **Decision**: A power is a privilege when `type == 'utility'` and `special_effect` is empty. This is exposed as the `Ability.is_privilege` property, not a stored flag.
- **Rationale**: This matches exactly the 12 defaults that currently fall through to the generic branch in `app/services/abilities.py` (`Used X (utility effect).`), and it automatically covers teacher-created utility powers (spec FR-001). Cheat Death and Fountain of Mana keep their special effects and stay instant.
- **Alternatives**: An explicit `requires_approval` column. Rejected because it duplicates information, can drift from type/special effect, and needs a teacher UI to set.

## R2. When the cost is taken and how refunds work

- **Decision**: Deduct the cost and set `CharacterAbility.last_used_at = now` at request time, in the same transaction that inserts the request. The request stores `cost_held` and `previous_last_used_at`. On denial, cancellation or expiry: `power = min(max_power, power + cost_held)` and `last_used_at = previous_last_used_at`, in the same transaction as the state change.
- **Rationale**: This was the spec assumption the user accepted. Restoring the previous cooldown timestamp, rather than clearing it, stops a deny/cancel cycle from bypassing a cooldown earned by an earlier approved use. Capping at `max_power` satisfies the regeneration edge case.
- **Alternatives**: Charging on approval. Rejected because it allows request spam and makes the student's power bar misleading while pending.

## R3. "First decision wins" and concurrency

- **Decision**: State changes use a conditional update: `UPDATE privilege_requests SET status=… WHERE id=:id AND status='pending' AND expires_at > :now`. A rowcount of 0 returns 409 with the current state. The refund runs only when the update affected a row.
- **Rationale**: `Classroom` has a single `teacher_id` (no co-teachers), but a teacher can double-click, and a student can cancel while the teacher approves. A conditional update is atomic on SQLite and Postgres and needs no locking.
- **Alternatives**: `SELECT … FOR UPDATE`. Not supported by SQLite and unnecessary at this scale.

## R4. End of school day and timezone

- **Decision**: A new config key `SCHOOL_TIMEZONE` (environment variable, default `Australia/Brisbane`) is read in `create_app`. `app/services/school_day.end_of_school_day(now_utc)` returns the next local midnight converted to naive UTC, matching how the codebase stores datetimes (`datetime.utcnow()` / naive). Requests, shields and guards store this as `expires_at`. Add `tzdata` to `requirements.txt`.
- **Rationale**: The app has no timezone handling (`app/utils/date_utils.py` only has `get_utc_now`; there's no `zoneinfo`/`pytz` and no classroom timezone column). UTC midnight is 10:00 in Brisbane, so a UTC "day" would expire shields mid-lesson. The deployment is Brisbane-based. The spec rules out per-classroom timezones. `zoneinfo` needs the `tzdata` package on Windows.
- **Alternatives**: Default `UTC`. Rejected because the out-of-box behaviour would be wrong for the actual deployment. A per-classroom timezone is out of scope (spec Assumptions).

## R5. Focus powers and the `buff` type

- **Decision**: `buff` now grants spendable power: `gain = min(ability.power, target.max_power - target.power)`. A target with `gain == 0` reports "already full". The use succeeds if any target gained, and otherwise the existing route refund applies. Buffs no longer create status effects.
- **Rationale**: Spec FR-024. The current timed `stat_affected='power'` effect only feeds `Character.total_power`, which is read only by display templates (`student/_student_layout.html`, `student/character.html`). It never adds power students can spend.
- **Alternatives**: Keep timed effects and reword the descriptions (the art worklist's original fallback). Rejected because the descriptions would then be accurate but describe a mechanic with no practical effect.
- **Impact**: Teacher-created buff powers change behaviour in the same way. This is called out in the plan's Risks section.

## R6. Shield representation

- **Decision**: Reuse `status_effects` with `effect_type='shield'`, `stat_affected='shield'`, `amount` = starting strength, and new nullable `remaining_amount`. Expiry is `end_of_school_day(now)`, or `min(now + duration minutes, end_of_school_day)` when `ability.duration > 0`. Catalogue defence powers get `duration = 0`, meaning until end of day. Shields are consumed in `id` order (oldest first). Exhausted shields are deleted.
- **Rationale**: This matches the spec's Key Entity ("extends the existing status effect"), reuses the existing purge and display plumbing, and keeps `total_defense` unaffected (it filters `stat_affected == 'defense'`).
- **Alternatives**: A separate `shields` table. Rejected because it duplicates expiry and source handling.

## R7. Protect Ally guard

- **Decision**: A new `power_guards` table and a new `special_effect='guard'` on Protect Ally (type stays `defense`, so the type icon is still a shield). Granting a guard on a character who already has an active guard marks the old guard `replaced`. Self-targeting is refused in `execute_ability_effect`.

  When a protected character takes HP loss with `allow_redirect=True`:
  1. Load their active, unused, unexpired guard.
  2. Validate the guard: the Warrior is active, still in the same clan, and above 0 HP.
  3. Mark the guard used.
  4. Call `apply_protected_hp_loss(warrior, amount, allow_redirect=False)`, so the Warrior's own shields apply and guards can't chain.
  5. Award the Warrior `max(1, amount // 2)` XP.

  The protected character's own shields are untouched.
- **Rationale**: Spec FR-019–FR-022 and Story 4 scenario 4. The XP rule mirrors the heal assist rule (`int(heal_amount * 0.5)` in `abilities.py`), with a floor of 1 so small redirects still reward the Warrior.
- **Alternatives**: Reactive prompting at deduction time, which the spec explicitly excludes. Storing the guard as a status effect with a `source_character_id`. Rejected because the guard needs a used/replaced state and two character links.

## R8. Which HP-loss paths go through protection

- **Decision**: Four call sites switch to `protection.apply_protected_hp_loss` (no commit; the caller commits):
  - `services/behavior.deduct_hp_for_behavior` (infractions)
  - `services/behavior._apply_cascade_team_damage` (clan cascade)
  - `services/audio_meter.record_trigger` (spec 005 sessions with HP enabled)
  - `routes/teacher/classroom_tools.api_volume_penalty` (legacy whole-class volume penalty)

  Not changed: ability `attack` (`abilities.py`), adventure consequences (`adventure_rewards.py`), legacy `Quest.Consequence`, and battles (which mutate `battle.player_health`, not `Character.health`).
- **Rationale**: Spec FR-016 scope. The two audio paths today call `Character.take_damage`, which commits per character via `Base.save()`. Replacing them also removes the N commits.
- **Fall behaviour**: Infraction and cascade paths keep calling `initiate_fall` when the applied loss reaches 0 HP, now also for the guarding Warrior. Audio paths never initiated falls and still don't (out of scope; noted so it isn't mistaken for a regression).

## R9. Incident breakdown columns

- **Decision**: Add `hp_requested`, `hp_absorbed`, `hp_redirected` and `guarded_by_character_id` to `behavior_incidents`. The existing `hp_deducted` keeps meaning HP actually lost by the incident's character. The migration backfills `hp_requested = hp_deducted` and the others to 0. The invariant `hp_requested = hp_absorbed + hp_redirected + hp_deducted` holds for all rows.
- **Rationale**: Existing reports and tests read `hp_deducted` as damage taken. Keeping its meaning avoids silent report changes, and the new columns give FR-017's breakdown. The redirected HP lands on the Warrior, who gets a cascade-style audit row rather than a second incident, so infraction counts per student aren't inflated.
- **Alternatives**: Redefining `hp_deducted` as requested. Rejected because it would change the meaning of historical data.

## R10. Expiry without a scheduler

- **Decision**: `privileges.expire_stale(now, *, classroom_ids=None, character_id=None)` transitions pending requests past `expires_at` to `expired` with refund, using the same conditional update as R3. It's called at the start of: student `/use`, student powers page, student requests list, teacher queue page, and the teacher nav-badge context processor (scoped to that teacher's classrooms). Shields and guards need no job, because their queries filter `expires_at > now` and `_purge_expired_effects` already deletes stale status effects.
- **Rationale**: `scheduled_tasks.py` is not wired to a running scheduler. Lazy, idempotent expiry is correct whenever a reader appears, and refunds happen before anyone can see the stale state.
- **Alternatives**: A Celery or APScheduler job. Rejected because it adds infrastructure for no correctness gain.

## R11. Stable key, customisation and sync

- **Decision**: Add `abilities.catalogue_key` (String 64, unique, nullable; null for teacher-created) and `abilities.is_customised` (Boolean, default False). Key format: `{class or 'universal'}_{snake(name)}`, with apostrophes dropped and other non-alphanumerics replaced by `_` (for example `universal_teachers_pet`, `druid_natures_touch`). This matches `Ideas/ART_ASSET_WORKLIST.md` §4.

  The migration backfills keys only for rows with `is_default = true` whose `(name, class_restriction)` match a catalogue entry, following `20260923_equipment_catalogue_keys`. The new `power_catalogue.sync_default_powers()`:
  1. Assigns missing keys by the same match.
  2. For keyed rows with `is_customised = False`, updates `description, type, power, cost, cooldown, duration, target_type, special_effect` when they differ.
  3. Inserts missing defaults as `seed_default_abilities` does today.
  4. Re-wires prerequisites.
  5. Returns `{inserted, updated, keyed, skipped_customised: [names], unchanged}`.

  It never changes `id`, `name`, `level_requirement`, `pp_cost`, `tier` or `class_restriction` (all frozen by the user's 23 September decision).
- **Fact**: Teachers can't edit default powers today (`powers_edit` returns 403 when `ab.is_default`). So `is_customised` is False for every existing row. It exists so the sync contract (FR-030/FR-031) holds if default editing is enabled later, or if an operator marks a row in the database.
- **Rationale**: Name-based insertion (`seed_default_abilities`) can't correct existing rows. Key-based updates keep IDs and `character_abilities` rows intact.

## R12. Icons

- **Decision**: `power_catalogue.icon_url_for(ability)` returns `/static/images/powers/{catalogue_key}.png` when that file exists, and `None` otherwise. Existence is checked with `os.path.isfile` and memoised with `functools.lru_cache` per key (cleared in tests). `student_chrome.power_icon_for_ability` stays as the ligature fallback. Templates render `<img>` when a URL exists, otherwise the current Material/Font Awesome icon. Add `static/images/powers/.gitkeep`.
- **Rationale**: FR-029 says dropping in the Batch B files must need no data change. Memoising avoids repeated filesystem checks for the 33-item tree. The per-process cache means a server restart picks up new art, which is acceptable for an art drop.

## R13. Request API shape for the existing `/use` route

- **Decision**: Keep `POST /student/abilities/use` as the single entry point. For privileges it returns `200` with `{"success": true, "pending": true, "message": "...", "request": {...}, "character": {...}}`. The JS treats `pending` like success (reload), and the powers page then shows the request in "My requests". Disabled privilege: `400 {"success": false, "code": "PRIVILEGE_DISABLED"}`. Duplicate pending: `409 {"success": false, "code": "REQUEST_PENDING"}`.
- **Rationale**: All three existing callers (`student/powers.html`, `student/character.html`, `student/battle/fight.html`) already branch on `success` and show `message`, so they keep working unchanged. Battle context can't make privilege requests (`context == 'battle'` returns 400), because a hall pass mid-fight is meaningless and would hold power the battle needs.
