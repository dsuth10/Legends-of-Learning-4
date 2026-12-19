# Tasks: Powers That Matter

**Input**: Design documents from `specs/006-powers-that-matter/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/powers-api.md](contracts/powers-api.md), [contracts/catalogue.md](contracts/catalogue.md), [quickstart.md](quickstart.md)

**Tests**: Included. The constitution requires pytest for new features, and [quickstart.md](quickstart.md) §2 maps every story to a test module. Write each story's tests first and confirm they fail before implementing.

**Organization**: Tasks are grouped by user story so each story can be implemented, tested and demonstrated independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel because it touches different files and depends on no incomplete task.
- **[Story]**: Maps to the user story phase. Setup, foundational and polish tasks have no story label.
- Every task names an exact file path.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Record a baseline and add the one new dependency and asset folder.

- [ ] T001 Run `pytest -q` and record the pass/fail baseline (expected: the 2 pre-existing classroom/legacy-quest failures noted in `Ideas/ART_ASSET_WORKLIST.md` §7) in `specs/006-powers-that-matter/quickstart.md` §2
- [ ] T002 [P] Add `tzdata` to `requirements.txt` (needed by `zoneinfo` on Windows; research R4)
- [ ] T003 [P] Create `static/images/powers/.gitkeep` so the Batch B icon folder exists (research R12)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Schema, models, timezone helper and catalogue keys used by every story.

**Critical**: No user story work should begin until this phase is complete.

- [ ] T004 [P] Create `app/services/school_day.py` with `school_tz()` (reads `current_app.config['SCHOOL_TIMEZONE']`, falling back to `Australia/Brisbane`) and `end_of_school_day(now_utc=None) -> datetime` returning the next local midnight as naive UTC (research R4)
- [ ] T005 Add `app.config['SCHOOL_TIMEZONE'] = os.environ.get('SCHOOL_TIMEZONE', 'Australia/Brisbane')` next to the other config keys in `create_app` in `app/__init__.py`
- [ ] T006 [P] Create `app/models/power_effects.py` with `PrivilegeRequest`, `ClassroomPrivilegeSetting` and `PowerGuard` (columns, FKs with `ondelete`, indexes, the partial unique pending index, status constants) per [data-model.md](data-model.md)
- [ ] T007 [P] Add `catalogue_key` (String 64, unique, nullable), `is_customised` (Boolean, default False) and the `is_privilege` property (`type == 'utility' and not special_effect`) to `Ability` in `app/models/ability.py`
- [ ] T008 [P] Add `remaining_amount` (Integer, nullable) and index `idx_status_effects_char_type_exp` to `StatusEffect` in `app/models/character.py`
- [ ] T009 [P] Add `hp_requested`, `hp_absorbed`, `hp_redirected` (Integer, not null, default 0) and `guarded_by_character_id` (FK `characters.id`, `SET NULL`, indexed) to `BehaviorIncident` in `app/models/behavior.py`
- [ ] T010 [P] Add `PRIVILEGE_REQUEST`, `PRIVILEGE_DECISION` and `HP_PROTECTED` to `EventType` and to `EVENT_TYPES` labels in `app/models/audit.py`
- [ ] T011 [P] Create `app/services/power_catalogue.py` with `catalogue_key_for(name, class_restriction)` (`{class|universal}_{snake}`, drop apostrophes, other non-alphanumerics → `_`). Add a `catalogue_key` entry to each of the 33 rows in `DEFAULT_ABILITIES` in `app/models/ability_data.py`, matching [contracts/catalogue.md](contracts/catalogue.md)
- [ ] T012 Import `power_effects` models inside `init_db()` in `app/models/__init__.py` and at module level in `migrations/env.py`
- [ ] T013 Write `migrations/versions/20261219_powers_that_matter.py` (`down_revision = "20260923_equipment_catalogue_keys"`):
  - create the 3 tables;
  - add the 7 columns and the indexes;
  - backfill `behavior_incidents.hp_requested = hp_deducted`;
  - backfill `abilities.catalogue_key` for `is_default` rows matched on `(name, class_restriction)` against `DEFAULT_ABILITIES`, following `migrations/versions/20260923_equipment_catalogue_keys.py`;
  - write a full `downgrade()`.

  The docstring must say to run `flask sync-powers` afterwards.
- [ ] T014 Make the startup seed in `app/__init__.py` (around line 168) and `seed_default_abilities` in `app/models/ability_data.py` pass `catalogue_key` only when the column exists, using the `equipment_columns` inspection pattern used just above in `app/__init__.py`. The app must still boot against an unmigrated database.
- [ ] T015 Run `alembic upgrade head` (config in `alembic.ini`), then `alembic downgrade -1` and `alembic upgrade head` again, against a scratch copy of `instance/legends.db`, to prove the migration in `migrations/versions/20261219_powers_that_matter.py` round-trips
- [ ] T016 [P] Add `end_of_school_day` tests (Brisbane local 09:00 and 23:59, explicit `now=`, configured non-default zone) in `tests/test_privileges.py`

**Checkpoint**: The migration applies cleanly, the models import, and `end_of_school_day` is correct. No behaviour has changed yet.

---

## Phase 3: User Story 1 - Students request classroom privileges and the teacher decides (Priority: P1) — MVP

**Goal**: Privilege powers create pending requests with the cost held. Teachers approve or deny them from a queue with a nav badge. Students see the outcome and can cancel. Stale requests expire with a refund.

**Independent Test**: As a student with Music Pass equipped, use it. Power drops by 5 and the request is pending. As the teacher, the badge shows 1. Deny it, and the student's power is restored and the request shows denied. Repeat with approve, and the cost stays spent ([quickstart.md](quickstart.md) §3 steps 1–4, 10).

### Tests for User Story 1

- [ ] T017 [P] [US1] Write service tests in `tests/test_privileges.py`:
  - request holds cost, sets `last_used_at` and snapshots name and description;
  - approve keeps cost;
  - deny, cancel and expire each refund capped at `max_power` and restore `previous_last_used_at`;
  - duplicate pending raises;
  - `all_allies` creates one `clan` request;
  - a second decision is rejected;
  - an approve after `expires_at` expires the request instead;
  - deleting the ability keeps the snapshot;
  - `PRIVILEGE_REQUEST` and `PRIVILEGE_DECISION` audit rows are written.
- [ ] T018 [P] [US1] Write HTTP tests in `tests/test_privileges.py`:
  - `POST /student/abilities/use` returns `pending: true` for a privilege, 409 `REQUEST_PENDING` for a duplicate, and 400 `PRIVILEGE_IN_BATTLE` for battle context;
  - `GET /student/abilities/requests` and `POST .../cancel`, including another student's request → 404;
  - teacher approve and deny (reason > 200 characters → 400), another teacher → 404, already decided → 409;
  - `GET /teacher/privileges` renders and expires stale rows;
  - the nav badge count appears in `/teacher/powers` HTML.

### Implementation for User Story 1

- [ ] T019 [US1] Implement in `app/services/privileges.py`:
  - `serialize_request`, `create_request(character, char_ability, ability, classroom_id, now=None)`;
  - `approve_request` / `deny_request(request_id, teacher_user, reason=None, now=None)`;
  - `cancel_request(request_id, character, now=None)`;
  - `expire_stale(now=None, *, classroom_ids=None, character_id=None)`;
  - `pending_count_for_teacher(teacher_id, now=None)`;
  - `list_for_character` and `list_for_classrooms`.

  Use conditional `UPDATE … WHERE status='pending' AND expires_at > now` with rowcount checks, and refund plus cooldown restore in the same transaction (research R2, R3, R10).
- [ ] T020 [US1] In `use_ability` in `app/routes/student/abilities.py`, branch on `ability.is_privilege`. Order of checks: `expire_stale`, battle-context 400, duplicate 409, existing cooldown and power checks, clan check via `resolve_power_targets`, then `privileges.create_request`. Return the success shape in [contracts/powers-api.md](contracts/powers-api.md) and leave non-privilege powers unchanged.
- [ ] T021 [US1] Add `GET /student/abilities/requests` and `POST /student/abilities/requests/<int:request_id>/cancel` to `app/routes/student/abilities.py` per [contracts/powers-api.md](contracts/powers-api.md)
- [ ] T022 [US1] In the `powers()` view in `app/routes/student_main.py`, call `expire_stale(character_id=…)` and pass `pending_by_ability` and `my_requests` to the template
- [ ] T023 [US1] Update `app/templates/student/powers.html`:
  - "Waiting for teacher" chip and a Cancel button in place of Use for pending powers;
  - a "My requests" panel showing status, decided time and denial reason;
  - JS treats `data.pending` as success (show message, reload);
  - Cancel posts to the cancel route.
- [ ] T024 [US1] Create `app/routes/teacher/privileges.py`:
  - `GET /teacher/privileges` (optional `class_id`, ownership-scoped, `expire_stale` first);
  - `POST /teacher/api/privileges/<id>/approve`;
  - `POST /teacher/api/privileges/<id>/deny` with Pydantic `DenyRequestBody` (`reason` stripped, max 200).

  Return 404 for classrooms the teacher doesn't own. Import it from `app/routes/teacher/__init__.py`.
- [ ] T025 [US1] Add a teacher-only context processor injecting `pending_privilege_count` (via `privileges.pending_count_for_teacher`, which also runs `expire_stale` for that teacher's classrooms) in `app/routes/teacher/blueprint.py`
- [ ] T026 [P] [US1] Add a **Requests** nav link to `teacher.privileges_page` with a count badge shown when `pending_privilege_count > 0` in `app/templates/teacher/base_dashboard.html`
- [ ] T027 [US1] Create `app/templates/teacher/privileges.html` extending `teacher/base_dashboard.html`:
  - classroom filter;
  - pending queue, oldest first, showing student, character, power, description, scope and local request time;
  - Approve and Deny buttons, Deny with an optional reason prompt; on success, remove the row and update the badge;
  - today's history with status chips.
- [ ] T028 [US1] Run `pytest tests/test_privileges.py tests/test_powers.py -q` and fix failures until the US1 tests from T017 and T018 in `tests/test_privileges.py` pass

**Checkpoint**: The privilege request loop works end to end and is shippable alone.

---

## Phase 4: User Story 2 - Teachers choose which privileges their class allows (Priority: P1)

**Goal**: A per-classroom on/off switch for each privilege. Disabled privileges are visible but can't be requested, and no cost is taken.

**Independent Test**: Disable Snack Time in classroom A. A student in A gets 400 `PRIVILEGE_DISABLED` with power unchanged. A student in classroom B can still request it ([quickstart.md](quickstart.md) §3 step 5).

### Tests for User Story 2

- [ ] T029 [P] [US2] Write tests in `tests/test_privileges.py`:
  - all privileges are enabled by default;
  - a disabled privilege returns 400 with no cost or cooldown change;
  - another classroom is unaffected;
  - disabling keeps existing pending requests decidable;
  - the settings GET lists the 12 defaults plus the teacher's own custom utility power but not another teacher's;
  - a POST for a non-privilege returns 400 `NOT_A_PRIVILEGE`;
  - a POST for another teacher's classroom returns 404.

### Implementation for User Story 2

- [ ] T030 [US2] Add `is_privilege_enabled(classroom_id, ability_id)`, `disabled_privilege_ids(classroom_id)`, `list_privilege_settings(classroom, teacher_id)` and `set_privilege_enabled(classroom_id, ability_id, enabled, user_id)` (upsert) to `app/services/privileges.py`
- [ ] T031 [US2] Insert the disabled check (400 `PRIVILEGE_DISABLED`, before any cost or cooldown change) into the privilege branch of `use_ability` in `app/routes/student/abilities.py`
- [ ] T032 [US2] Add `GET` and `POST /teacher/api/classes/<int:class_id>/privilege-settings` (Pydantic `PrivilegeSettingBody`) to `app/routes/teacher/privileges.py`
- [ ] T033 [US2] Add a privilege settings panel (a toggle per privilege for the selected classroom, saved on change) to `app/templates/teacher/privileges.html`
- [ ] T034 [US2] Pass `disabled_privilege_ids` from the `powers()` view in `app/routes/student_main.py`, and render an "Unavailable in this class" chip with a disabled Use button in `app/templates/student/powers.html`
- [ ] T035 [US2] Run `pytest tests/test_privileges.py -q` until the T029 cases in `tests/test_privileges.py` pass

**Checkpoint**: The P1 scope is complete: requests plus per-class control.

---

## Phase 5: User Story 3 - Shields protect against behaviour HP loss (Priority: P2)

**Goal**: Defence powers create shields that absorb HP lost to infractions, the clan cascade and the audio meter. Each incident records the breakdown.

**Independent Test**: Give a character a 5-point shield and deduct 10 HP. They lose 5, the shield is gone, and the incident shows requested 10, absorbed 5, deducted 5. A second deduction takes the full 10 ([quickstart.md](quickstart.md) §3 step 6).

### Tests for User Story 3

- [ ] T036 [P] [US3] Write tests in `tests/test_protection.py`:
  - partial absorb;
  - full absorb, meaning no fall and `hp_deducted == 0`;
  - two shields consumed oldest first;
  - expired shield ignored;
  - `duration > 0` capped at end of day;
  - cascade absorb via `_apply_cascade_team_damage`;
  - `record_trigger` absorb with HP enabled;
  - `api_volume_penalty` absorb;
  - the deduct JSON includes `hp_requested/absorbed/redirected/applied` and `shields`;
  - a property loop over random amounts checking `requested == absorbed + redirected + deducted` (SC-005).

### Implementation for User Story 3

- [ ] T037 [US3] Implement in `app/services/protection.py` (no commits anywhere):
  - the `HpLossOutcome` dataclass;
  - `grant_shield(target, ability, now=None)`;
  - `active_shields(character, now=None)`;
  - `apply_protected_hp_loss(character, amount, *, allow_redirect=True, now=None)`, consuming shields oldest first and deleting exhausted rows. Leave a guard hook that is a no-op until US4.
- [ ] T038 [US3] Change the `defense`/`protect` branch of `execute_ability_effect` in `app/services/abilities.py` to call `protection.grant_shield`, with a message like "Shield Wall: 5-point shield on {name} until used or end of day"
- [ ] T039 [US3] Route `deduct_hp_for_behavior` in `app/services/behavior.py` through `apply_protected_hp_loss`. Populate the incident's `hp_requested`, `hp_absorbed`, `hp_redirected` and `hp_deducted`, call `initiate_fall` only when `health == 0`, and return the extra response fields from [contracts/powers-api.md](contracts/powers-api.md)
- [ ] T040 [US3] Route `_apply_cascade_team_damage` in `app/services/behavior.py` through `apply_protected_hp_loss` for each mate, keeping its existing fall logic
- [ ] T041 [P] [US3] Replace `character.take_damage` in `record_trigger` in `app/services/audio_meter.py` with `apply_protected_hp_loss`, add the `protection` list to the result, and keep the single commit
- [ ] T042 [P] [US3] Replace `character.take_damage` in `api_volume_penalty` in `app/routes/teacher/classroom_tools.py` with `apply_protected_hp_loss` plus one `db.session.commit()`, and add `protection` to the JSON
- [ ] T043 [P] [US3] Update the deduct handler JS in `app/templates/teacher/student_characters.html` to build the alert from `hp_absorbed`, `hp_applied` and `shields` (for example "Shield Wall absorbed 5 HP. Aria lost 5 HP.")
- [ ] T044 [US3] Pass `active_shields` from the `character()` view in `app/routes/student_main.py` and render them (source and remaining strength) in `app/templates/student/character_new.html`
- [ ] T045 [US3] Run `pytest tests/test_protection.py tests/test_audio_meter.py tests/test_powers.py -q` until the T036 cases in `tests/test_protection.py` pass and the audio-meter tests are still green

**Checkpoint**: Shields work on every in-scope HP-loss path.

---

## Phase 6: User Story 4 - Warriors take the hit for a teammate (Priority: P2)

**Goal**: Protect Ally creates a one-use guard that redirects a clanmate's next behaviour HP loss to the Warrior, with XP for the Warrior.

**Depends on**: US3 (`apply_protected_hp_loss`).

**Independent Test**: Warrior W guards A, then 10 HP is deducted from A. A is unchanged, W loses 10 (less W's own shields), W gains 5 XP, the guard is used, and the incident records `hp_redirected=10` and `guarded_by_character_id=W` ([quickstart.md](quickstart.md) §3 step 7).

### Tests for User Story 4

- [ ] T046 [P] [US4] Write tests in `tests/test_protection.py`:
  - redirect, with W's own shield absorbing first;
  - W falls and A doesn't, with a fallen event for W;
  - one use only;
  - A's own shield untouched when redirected;
  - guard skipped when W has left the clan, is inactive or has 0 HP;
  - self-target refused, and the route refunds;
  - a new guard replaces the old;
  - no chaining when W is also guarded;
  - XP is `max(1, amount // 2)`;
  - cascade redirect;
  - the deduct JSON `guardian` block.

### Implementation for User Story 4

- [ ] T047 [US4] Add `grant_guard(guardian, protected, ability, now=None)` (replaces prior active guards) and `active_guard_for(protected, now=None)` / `outgoing_guards(guardian, now=None)`, and implement the redirect in `apply_protected_hp_loss`, in `app/services/protection.py` (research R7)
- [ ] T048 [US4] Handle `special_effect == 'guard'` in `execute_ability_effect` in `app/services/abilities.py`: refuse a self-target, otherwise call `grant_guard` with the message "{caster} is guarding {target} until end of day"
- [ ] T049 [US4] Set `special_effect='guard'` and `duration=0` for Protect Ally in `DEFAULT_ABILITIES` in `app/models/ability_data.py`
- [ ] T050 [US4] In `deduct_hp_for_behavior` and `_apply_cascade_team_damage` in `app/services/behavior.py`:
  - set `guarded_by_character_id` and link the guard's `incident_id`;
  - award the guardian's XP via `gain_experience`;
  - call `initiate_fall` for a guardian reduced to 0 HP;
  - write an `HP_PROTECTED` audit row;
  - return the `guardian` block.
- [ ] T051 [P] [US4] Extend the deduct alert in `app/templates/teacher/student_characters.html` with the guardian message ("Bram (Protect Ally) took 10 HP for Aria.")
- [ ] T052 [US4] Pass `incoming_guard` and `outgoing_guards` from the `character()` view in `app/routes/student_main.py` and render them in `app/templates/student/character_new.html`
- [ ] T053 [US4] Run `pytest tests/test_protection.py -q` until the T046 cases in `tests/test_protection.py` pass

**Checkpoint**: The Warrior's protective identity works.

---

## Phase 7: User Story 5 - Every default power does what its description says (Priority: P2)

**Goal**: Focus powers grant spendable power, Unbreakable and Last Stand are shields, heals refuse fallen targets, and all 33 descriptions match [contracts/catalogue.md](contracts/catalogue.md).

**Independent Test**: The catalogue audit test uses every default power in a fresh test classroom and checks that the outcome matches its Kind column (SC-001).

### Tests for User Story 5

- [ ] T054 [P] [US5] Update the buff expectations in `tests/test_powers.py`: power is granted immediately and capped, all-full fails and the route refunds, and no `StatusEffect` is created. Add heal-on-fallen refusal (single target) and group heal skipping fallen members.
- [ ] T055 [P] [US5] Write the 33-row audit in `tests/test_power_catalogue.py`. Seed defaults, then for each row assert type, special effect, power, duration and target against [contracts/catalogue.md](contracts/catalogue.md), and that one use produces the Kind's outcome: privilege → pending request, shield → shield row, guard → guard row, focus → power gained, heal → HP gained, special → existing behaviour.

### Implementation for User Story 5

- [ ] T056 [US5] Replace the `buff` branch of `execute_ability_effect` in `app/services/abilities.py` with a spendable power grant `min(ability.power, max_power - power)`. Return failure when the gain is 0, which makes the route refund the cost.
- [ ] T057 [US5] Make heals other than Revive refuse targets at 0 HP ("{name} has fallen — only Revive can bring them back.") in the `heal` branch of `execute_ability_effect` in `app/services/abilities.py`
- [ ] T058 [US5] Apply the catalogue changes from [contracts/catalogue.md](contracts/catalogue.md) to `DEFAULT_ABILITIES` in `app/models/ability_data.py`: set Unbreakable's type to `defense`, set defence durations to `0`, and rewrite all 33 descriptions
- [ ] T059 [US5] Run `pytest tests/test_powers.py tests/test_power_catalogue.py -q` until the T054 and T055 cases in `tests/test_power_catalogue.py` and `tests/test_powers.py` pass

**Checkpoint**: Fresh databases get an accurate catalogue. Existing databases need US6's sync.

---

## Phase 8: User Story 6 - Default powers keep a stable identity and icon slot (Priority: P3)

**Goal**: `flask sync-powers` corrects existing databases without losing IDs, learned powers or customised rows. Icons resolve from `catalogue_key`.

**Independent Test**: On a fixture seeded with the pre-feature catalogue (old descriptions and types, no keys), mark one row `is_customised`, then run the sync. Unedited rows match the catalogue, the customised row is untouched and reported, IDs and `character_abilities` are unchanged, and a second run reports 0 updates (SC-006).

### Tests for User Story 6

- [ ] T060 [P] [US6] Write sync tests in `tests/test_power_catalogue.py`:
  - key format for all 33 (including `universal_teachers_pet` and `druid_natures_touch`);
  - pre-feature fixture upgraded with keys and corrected fields while IDs and learned rows are preserved;
  - customised row skipped and listed in `skipped_customised`;
  - the frozen fields `name`, `level_requirement`, `pp_cost`, `tier` and `class_restriction` are never changed;
  - idempotent second run;
  - a missing default is inserted.
- [ ] T061 [P] [US6] Write icon tests in `tests/test_power_catalogue.py`: `icon_url_for` returns `/static/images/powers/{key}.png` when the file exists (monkeypatch `os.path.isfile` and clear the `lru_cache`), returns `None` otherwise, and returns `None` for teacher-created powers without a key

### Implementation for User Story 6

- [ ] T062 [US6] Implement `sync_default_powers(db, ability_model) -> dict` in `app/services/power_catalogue.py`, following research R11:
  - key unmatched defaults;
  - update the effect fields of uncustomised keyed rows;
  - insert missing defaults;
  - re-wire prerequisites;
  - return `{inserted, updated, keyed, unchanged, skipped_customised}`.

  Reduce `seed_default_abilities` in `app/models/ability_data.py` to a thin wrapper, or keep it insert-only for startup.
- [ ] T063 [US6] Make the `sync-powers` command in `app/commands.py` call `sync_default_powers` and print the one-line report from [quickstart.md](quickstart.md) §1, plus the names of skipped customised rows
- [ ] T064 [US6] Add `icon_url_for(ability)` with an `lru_cache`d `os.path.isfile` check under the app's static folder to `app/services/power_catalogue.py`, and expose it as a Jinja global next to `power_icon_for_ability` in `app/services/student_chrome.py` (or wherever that global is registered in `app/__init__.py`)
- [ ] T065 [P] [US6] Render `<img src="{{ icon_url }}">` when an icon URL exists, falling back to the Material ligature, in `app/templates/student/character_new.html` and `app/templates/student/powers.html`
- [ ] T066 [P] [US6] Render the icon image when present, falling back to `TYPE_ICONS`, in the default-power grid and dossier in `app/templates/teacher/powers.html` (pass `icon_url` from `app/routes/teacher/powers.py`)
- [ ] T067 [US6] Run `pytest tests/test_power_catalogue.py -q` until the T060 and T061 cases in `tests/test_power_catalogue.py` pass

**Checkpoint**: The effect contract is settled in code and data. Batch B art can drop straight into `static/images/powers/`.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [ ] T068 [P] Check that new and changed files stay under ~500 lines (`app/services/abilities.py`, `app/services/behavior.py`, `app/models/ability_data.py`, `app/routes/student/abilities.py`, `app/services/privileges.py`) and split any that don't, keeping logic in `app/services/`
- [ ] T069 Run `pytest -q` and compare against the T001 baseline. Only the 2 pre-existing failures may remain. Record the result in `specs/006-powers-that-matter/quickstart.md` §2.
- [ ] T070 On a copy of `instance/legends.db`, run `alembic upgrade head` then `flask sync-powers` twice and confirm the [quickstart.md](quickstart.md) §1 outputs. Note any deviation in `specs/006-powers-that-matter/quickstart.md`.
- [ ] T071 Walk through [quickstart.md](quickstart.md) §3 steps 1–10 in a browser and save a recording of steps 1–7 under `artifacts/` for the PR
- [ ] T072 [P] Update `Ideas/ART_ASSET_WORKLIST.md` §4 and §5 Batch B: mark the effect contract resolved and point Batch B at `specs/006-powers-that-matter/contracts/catalogue.md`
- [ ] T073 [P] Add `PrivilegeRequest`, `ClassroomPrivilegeSetting` and `PowerGuard` with their relationships to `.cursor/rules/database-structure.mdc`
- [ ] T074 [P] Move spec 006 to "Shipped recently" and promote the next item in `docs/now.md`

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: depends on Setup. Blocks all stories.
- **US1 (Phase 3)**: depends on Foundational.
- **US2 (Phase 4)**: depends on US1 (it extends the privilege branch in `use_ability` and `teacher/privileges.py`/`privileges.html`).
- **US3 (Phase 5)**: depends on Foundational only. Can run in parallel with US1/US2 if staffed, but `app/services/abilities.py` and `app/routes/student_main.py` are shared, so coordinate edits.
- **US4 (Phase 6)**: depends on US3.
- **US5 (Phase 7)**: depends on Foundational. T055's audit needs US1 (privilege outcome), US3 (shield) and US4 (guard) in place to pass fully.
- **US6 (Phase 8)**: depends on Foundational (T011 keys). It's only meaningful after US5's corrected catalogue (T058), because the sync applies it.
- **Polish (Phase 9)**: after the desired stories.

### Story completion order

```text
Setup → Foundational ─┬─▶ US1 ─▶ US2 ──────────────┐
                      └─▶ US3 ─▶ US4 ─────────────┤
                                                   ├─▶ US5 ─▶ US6 ─▶ Polish
```

### Within each story

Tests first (they must fail), then service, then routes, then templates, then the green test run.

### Shared-file conflicts (do not mark these [P] against each other)

- `app/services/abilities.py`: T038, T048, T056, T057
- `app/services/behavior.py`: T039, T040, T050
- `app/routes/student/abilities.py`: T020, T021, T031
- `app/routes/student_main.py`: T022, T034, T044, T052
- `app/models/ability_data.py`: T011, T014, T049, T058, T062
- `tests/test_privileges.py`: T016, T017, T018, T029 (write sequentially or in separate test classes)
- `tests/test_protection.py`: T036, T046

---

## Parallel Opportunities

- Setup: T002 and T003.
- Foundational: T004, T006, T007, T008, T009, T010 and T011 touch different files and can run together. Then T012 → T013 → T014 → T015 run sequentially. T016 can run once T004 is done.
- US1: T017 and T018 (same file, separate test classes) before implementation; T026 (nav template) alongside T024/T025.
- US3: T041, T042 and T043 can run together once T037 exists.
- US4: T051 alongside T050.
- US5: T054 and T055 together.
- US6: T060 and T061 together, and T065 and T066 together after T064.
- Polish: T068, T072, T073 and T074.

## Parallel Example: User Story 3

```text
# After T036 tests exist and fail, and T037 protection service is written:
Task: "Route record_trigger through apply_protected_hp_loss in app/services/audio_meter.py"          (T041)
Task: "Route api_volume_penalty through apply_protected_hp_loss in app/routes/teacher/classroom_tools.py" (T042)
Task: "Deduct alert breakdown in app/templates/teacher/student_characters.html"                      (T043)
# Sequential (same file app/services/behavior.py):
Task: "deduct_hp_for_behavior via protection"   (T039)
Task: "cascade via protection"                  (T040)
```

---

## Implementation Strategy

### MVP first (User Story 1 only)

1. Phase 1 Setup.
2. Phase 2 Foundational: migration, models, `school_day`, keys.
3. Phase 3 US1: the privilege request loop.
4. **Stop and validate** with [quickstart.md](quickstart.md) §3 steps 1–4 and 10.
5. Demo. US1 alone turns 12 inert powers into working classroom privileges.

### Incremental delivery

1. Setup + Foundational: schema ready, no behaviour change.
2. US1: privilege requests (MVP).
3. US2: per-class privilege control, completing the P1 scope.
4. US3: shields on every behaviour and audio HP-loss path.
5. US4: Protect Ally guard.
6. US5: accurate focus, heal and description behaviour.
7. US6: sync for existing databases, plus the icon slot. Unblocks Batch B art.
8. Polish: size checks, full suite, database-copy rollout check, recording, docs.

### Suggested MVP scope

User Story 1 only. Ship US2 before handing it to a teacher who might object to specific privileges. Existing databases also need US6's `flask sync-powers` before US3–US5 corrections reach default powers already in the database.

---

## Notes

- New JSON endpoints use `{"success": ..., "data"|"request": ...}` with a `code` on errors, per [contracts/powers-api.md](contracts/powers-api.md). Existing responses only gain keys.
- `apply_protected_hp_loss` never commits. Callers own the transaction (research R8).
- Pass `now=` explicitly in time-dependent tests. Don't add freezegun.
- Commit after each task or logical group. Stop at any checkpoint to validate the story independently.
