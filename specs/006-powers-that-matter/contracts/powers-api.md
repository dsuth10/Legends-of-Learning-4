# Contract: Powers HTTP API

All endpoints use the Flask-Login session. JSON bodies are `Content-Type: application/json`. Errors are `{"success": false, "message": str, "code": str}`. Request objects are serialised by `privileges.serialize_request`:

```json
{
  "id": 12,
  "status": "pending",
  "ability_id": 31,
  "ability_name": "Music Pass",
  "ability_description": "Request to use headphones…",
  "scope": "individual",
  "clan_id": null,
  "clan_name": null,
  "character_id": 7,
  "character_name": "Aria",
  "student_name": "Aria Smith",
  "classroom_id": 3,
  "cost_held": 5,
  "created_at": "2026-12-19T00:12:03",
  "expires_at": "2026-12-19T14:00:00",
  "decided_at": null,
  "denial_reason": null
}
```

Datetimes are naive UTC ISO strings, as elsewhere in the app. Templates format them in `SCHOOL_TIMEZONE`.

---

## Student

### `POST /student/abilities/use` (changed)

Body is unchanged: `{"ability_id": int, "target_id": int|null, "context": str}`.

Order of checks for a privilege power (`ability.is_privilege`):

1. Run `expire_stale(character_id=…)`.
2. Check the power is owned and equipped. Existing error: 400.
3. If `context == "battle"`: 400 `PRIVILEGE_IN_BATTLE`.
4. If the privilege is disabled in the student's classroom: 400 `PRIVILEGE_DISABLED`, *"Your teacher hasn't enabled {name} in this class."* No cost is taken.
5. If a pending request already exists for this power: 409 `REQUEST_PENDING`. No cost is taken.
6. Existing cooldown check: 400.
7. Existing power check: 400.
8. For `all_allies` scope without a clan: 400 (existing `resolve_power_targets` message).
9. Hold the cost, record `previous_last_used_at`, set `last_used_at`, insert the request, and audit `PRIVILEGE_REQUEST`. All of this is committed together.

Success response (200):

```json
{
  "success": true,
  "pending": true,
  "message": "Music Pass requested. 5 power is on hold until your teacher decides.",
  "request": { "...": "serialised request" },
  "character": { "...": "existing _character_payload" }
}
```

Non-privilege powers keep the existing response. Changes in effect:
- `defense` with no special effect creates shields, and `effect.type` stays `"defense"`.
- `guard` returns a message naming the protected clanmate. A self-target fails with 400 *"Protect Ally must target a clanmate, not yourself."*
- `buff` grants power. When every target is full: `success: false`, *"{name} already has full power."*, and the route refunds the cost.
- `heal` (except Revive) on a fallen target fails per target with *"{name} has fallen — only Revive can bring them back."*

### `GET /student/abilities/requests`

Runs `expire_stale` for the character first. Returns the student's requests from the last 14 days, newest first.

```json
{ "success": true, "data": { "pending": [ ... ], "recent": [ ... ] } }
```

Auth: student with an active character. 400 if no active character.

### `POST /student/abilities/requests/<int:request_id>/cancel`

Body: none.

| Result | Status | Body |
|---|---|---|
| Cancelled | 200 | `{"success": true, "message": "Request cancelled. 5 power returned.", "request": {...}, "character": {...}}` |
| Not this student's request | 404 | `NOT_FOUND` |
| Already decided or expired | 409 | `REQUEST_NOT_PENDING`, with `request` showing its current state |

---

## Teacher

Every teacher endpoint verifies `Classroom.teacher_id == current_user.id` for the request's or setting's classroom. Otherwise it returns 404, without revealing whether the resource exists.

### `GET /teacher/privileges` (HTML)

Query: `class_id` (optional; defaults to all the teacher's active classrooms).

1. Runs `expire_stale(classroom_ids=…)`.
2. Renders `teacher/privileges.html` with:
   - a pending queue, oldest first;
   - today's decided, cancelled and expired history;
   - for the selected classroom, the privilege settings list (every privilege power, with an enabled toggle).

### `POST /teacher/api/privileges/<int:request_id>/approve`

Body: none.

| Result | Status | Body |
|---|---|---|
| Approved | 200 | `{"success": true, "request": {...}, "pending_count": int}` |
| Not found or not owned | 404 | `NOT_FOUND` |
| Already decided | 409 | `REQUEST_NOT_PENDING`, plus `request` |
| Past `expires_at` | 409 | `REQUEST_EXPIRED` (expiry and refund are applied in the same call), plus `request` |

### `POST /teacher/api/privileges/<int:request_id>/deny`

Body (Pydantic `DenyRequestBody`): `{"reason": str | null}`. `reason` is stripped and limited to 200 characters. Over the limit returns 400 `VALIDATION_ERROR`.

Responses are the same as approve. On success, `request.denial_reason` is set and `"refunded": cost_held` is added.

### `GET /teacher/api/classes/<int:class_id>/privilege-settings`

```json
{ "success": true, "data": [ { "ability_id": 31, "catalogue_key": "universal_music_pass", "name": "Music Pass", "description": "…", "class_restriction": null, "enabled": true } ] }
```

Lists every `is_privilege` power: the 12 defaults plus this teacher's custom utility powers.

### `POST /teacher/api/classes/<int:class_id>/privilege-settings`

Body (Pydantic `PrivilegeSettingBody`): `{"ability_id": int, "enabled": bool}`.

| Result | Status |
|---|---|
| Upserted | 200 `{"success": true, "data": {"ability_id": 31, "enabled": false}}` |
| `ability_id` is not a privilege power | 400 `NOT_A_PRIVILEGE` |
| Classroom not owned | 404 |

### `POST /teacher/api/behavior/<class_id>/deduct` (changed response)

The request is unchanged. The response adds:

```json
{
  "success": true,
  "health": 45,
  "max_health": 100,
  "incident_id": 88,
  "fallen_event_id": null,
  "awaiting_rescue": false,
  "hp_requested": 10,
  "hp_absorbed": 5,
  "hp_redirected": 0,
  "hp_applied": 5,
  "shields": [ { "source": "Shield Wall", "absorbed": 5, "remaining": 0 } ],
  "guardian": null
}
```

When redirected, `guardian` is:

```json
{
  "character_id": 4,
  "name": "Bram",
  "hp_applied": 10,
  "hp_absorbed": 0,
  "health": 60,
  "fallen_event_id": null,
  "xp_awarded": 5
}
```

`teacher/student_characters.html` builds its alert text from these fields, for example: *"Shield Wall absorbed 5 HP. Aria lost 5 HP."* or *"Bram (Protect Ally) took 10 HP for Aria."*

### Audio meter and volume penalty (changed response, additive)

- `record_trigger` results gain `"protection": [{"character_id", "absorbed", "redirected", "applied"}]` for participants whose loss was changed by protection.
- `api_volume_penalty` gains the same list under `"protection"`.

Existing keys are unchanged.

---

## Template context (no HTTP contract, listed for completeness)

- **Teacher layout**: a context processor in `teacher/blueprint.py` injects `pending_privilege_count` (0 when not a teacher). `base_dashboard.html` shows a **Requests** nav link with a badge when the count is above 0.
- **`student/powers.html`**:
  - `disabled_privilege_ids` (set): shows an "Unavailable in this class" chip and a disabled Use button.
  - `pending_by_ability` (dict id→request): shows a "Waiting for teacher" chip and a Cancel button instead of Use.
  - `my_requests`: a "My requests" panel.
  - Each power gets `icon_url`.
- **`student/character_new.html`**: `active_shields` (source and remaining), `incoming_guard` (guardian name, source), and `outgoing_guards` (protected names).
