# Quickstart: Powers That Matter

## 1. Setup

```bash
pip install -r requirements.txt          # adds tzdata (needed by zoneinfo on Windows)
alembic upgrade head                     # 20261219_powers_that_matter
flask sync-powers                        # applies corrected effects/descriptions, assigns catalogue keys
```

Optional `.env` setting (this is the default):

```text
SCHOOL_TIMEZONE=Australia/Brisbane
```

Expected `sync-powers` output on a database seeded before this feature:

```text
sync-powers: keyed 33, updated 33, inserted 0, unchanged 0, skipped (customised) 0
```

A second run prints `keyed 0, updated 0, inserted 0, unchanged 33, skipped (customised) 0`.

Run against a **copy** of the production database first (`instance/legends.db` → `instance/legends-copy.db`, then point `DATABASE_URL` at it).

## 2. Automated tests

Recorded 19 December 2026 (Australia/Brisbane):

- Baseline before implementation, with local Alembic history stubs so the test database could migrate: 337 passed, 3 failed (`scripts/test_gold_chart_fix.py`, `tests/test_models.py::test_class_capacity`, `tests/test_quest_models.py::TestQuest::test_quest_availability`).
- After implementation: 425 passed, 1 skipped, and the same 3 pre-existing failures.
- `instance/legends.db` was not present in this environment. The migration round-trip (`upgrade`, `downgrade -1`, `upgrade`) and `flask sync-powers` twice were run on scratch SQLite databases. The first sync printed `keyed 33, updated 33, inserted 0, unchanged 0, skipped (customised) 0`. The second printed `keyed 0, updated 0, inserted 0, unchanged 33, skipped (customised) 0`.
- `app/models/ability_data.py` is 607 lines because it holds the 33-row catalogue. Sync logic lives in `app/services/power_catalogue.py`.

```bash
pytest tests/test_privileges.py tests/test_protection.py tests/test_power_catalogue.py tests/test_powers.py -q
pytest -q                                # full suite; compare against the 2 known pre-existing failures
```

Coverage map:

| Spec item | Test module | Key cases |
|---|---|---|
| Story 1, FR-001–011 | `test_privileges.py` | Request holds cost and sets cooldown. Approve keeps cost. Deny, cancel and expire refund (capped at max) and restore `previous_last_used_at`. Duplicate pending returns 409. Clan scope creates one request. Second decision returns 409. Expiry is lazy via `/use`, queue and badge. Battle context returns 400. Another teacher's request returns 404. Audit rows written. |
| Story 2, FR-012–014 | `test_privileges.py` | Default enabled. Disabled returns 400 with no cost. Another classroom unaffected. Disabling keeps pending requests. Settings list includes the teacher's custom utility powers. |
| Story 3, FR-015–018 | `test_protection.py` | Partial absorb. Full absorb means no fall and an incident with `hp_deducted=0`. Multiple shields consumed oldest first. Cascade and audio meter absorb. End-of-day expiry. Incident invariant `requested = absorbed + redirected + deducted`. |
| Story 4, FR-019–023 | `test_protection.py` | Redirect to Warrior. Warrior's own shields apply. Warrior falls and the ally doesn't. One use only. Ally's shields untouched. Guard skipped if the Warrior left the clan, is inactive or fallen. Self-target refused. Replacement. No chaining. XP awarded. |
| Story 5, FR-024–027 | `test_powers.py`, `test_power_catalogue.py` | Buff grants capped power. All-full fails and refunds. Unbreakable and Last Stand shield. Heal on a fallen target refused. Group heal skips the fallen. Every catalogue row's executor outcome matches its Kind in `contracts/catalogue.md`. |
| Story 6, FR-028–031 | `test_power_catalogue.py` | Key format for all 33 (including `universal_teachers_pet`, `druid_natures_touch`). Backfill keeps ids and `character_abilities`. Customised row skipped and reported. Idempotent. Icon URL when the file exists, otherwise `None` (patch `isfile`, clear cache). |
| SC-004 / SC-005 | both | Property-style loops over random costs and amounts check that power and HP totals balance. |

Time-dependent tests pass `now=` explicitly to `school_day`, `privileges` and `protection` functions. No freezegun dependency is added.

## 3. Manual walkthrough

Use one teacher, one classroom, and one clan containing a Warrior (W) and a Druid (D) with Music Pass learned and equipped by D. Give both characters enough power.

1. **Request**: As D, open Powers and use Music Pass. Power drops by 5 and the chip reads "Waiting for teacher". "My requests" lists it.
2. **Badge**: As the teacher, the nav shows **Requests 1**. Open it and find the request with D's name, Music Pass, its description and the time.
3. **Deny**: Deny it with the reason "Not during the test". As D, reload: power is back and the request shows Denied with the reason.
4. **Approve**: As D, request again (no cooldown block, because the previous timestamp was restored). As the teacher, approve. As D, the request shows Approved and power stays spent.
5. **Disable**: On the Requests page, select the classroom and switch off Snack Time. As a student with Snack Time, it shows "Unavailable in this class", and using it via the API returns 400 with power unchanged.
6. **Shield**: As W, use Shield Wall. On Character, a 5-point Shield Wall shows. As the teacher, deduct 10 HP from W for an infraction. The alert reads "Shield Wall absorbed 5 HP. W lost 5 HP." The shield is gone.
7. **Guard**: As W, use Protect Ally on D. D's Character page shows "Guarded by W". As the teacher, deduct 10 HP from D. D is unchanged and W loses 10 HP and gains 5 XP. The alert names W. A second deduction on D hits D.
8. **Focus**: As W (below maximum power), use Battle Cry on D. D's power rises by up to 3 immediately.
9. **Fallen heal**: Bring D to 0 HP. Using Greater Heal on D fails with the "only Revive" message, and no power is spent.
10. **Expiry**: Create a request, then in a Python shell set its `expires_at` to the past (or pass a future `now` in tests). Open the teacher queue: it's gone, history shows Expired, and D's power is refunded.

Record a browser walkthrough of steps 1–7 for the PR, as required by the art-integration QA practice.

## 4. Rollout notes

- After `alembic upgrade head`, run `flask sync-powers`. Without it, existing rows keep their old timed-buff and timed-defence behaviour, and Protect Ally lacks `special_effect='guard'`.
- Old `protect`/`buff` status effects created before the upgrade expire on their original short timers. No cleanup is needed.
- Then update `Ideas/ART_ASSET_WORKLIST.md` §4: mark the effect contract resolved and point Batch B at `contracts/catalogue.md`.
