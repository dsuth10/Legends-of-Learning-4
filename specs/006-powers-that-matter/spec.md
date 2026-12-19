# Feature Specification: Powers That Matter

**Feature Branch**: `006-powers-that-matter`

**Created**: 2026-12-19

**Status**: Draft

**Input**: User description: "Make the 33 default powers do what they say. Classroom-privilege powers become requests the teacher approves or denies, with the activation cost held and refunded on denial. Defensive powers actually protect characters from behaviour HP loss, and Protect Ally redirects a teammate's HP loss to the Warrior. Power descriptions are made truthful, and each default power gets a stable identity and icon slot so the deferred power art can be commissioned."

## Background

Students can learn, equip and spend activation power on all 33 default powers, but only 9 (the heals, Revive, Cheat Death and Fountain of Mana) change anything a student or teacher can observe:

- **12 classroom-privilege powers** (Seat Swap, Frontal Assault, Teleport, Invisibility, Time Warp, Snack Time, Herbal Remedy, Quick Rest, Study Buddy, Music Pass, Late Pass, Teacher's Pet) deduct their cost and report a generic success. The teacher is never told.
- **7 protective powers** (Shield Wall, Protect Ally, Fortify, Iron Will, Last Stand, Mana Shield, and Unbreakable as described) add a timed defence bonus that no behaviour HP loss consults.
- **5 focus powers** (Battle Cry, Arcane Spark, Mana Transfer, Power Surge, Arcane Mastery) raise the displayed power ceiling for a few minutes but give no spendable power.
- **Ordinary heals and Rejuvenation** restore HP to a fallen (0 HP) character without resolving the fallen event, bypassing Revive and the Cursed Die.

The art worklist (`Ideas/ART_ASSET_WORKLIST.md` §4) blocks the 33 power icons until these effects are settled. This feature settles them. Names, classes, unlock levels, learning cost and prerequisite graph of the 33 defaults are retained (user decision, 23 September 2026).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Students request classroom privileges and the teacher decides (Priority: P1)

A student uses a privilege power such as Music Pass. Instead of a generic "used" message, the student sees that a request has been sent to the teacher and that the activation cost is on hold. The teacher sees the pending request in a queue showing who asked, which power, what the privilege means, and when. The teacher approves it, and the privilege is honoured in class, or denies it, and the held cost returns to the student. The student sees the outcome.

**Why this priority**: Real-world privileges are the main reason students value powers in Classcraft-style classrooms. Today 12 of 33 powers silently do nothing, so the core motivation loop is broken.

**Independent Test**: As a student with Music Pass equipped and enough power, use it. Confirm the student's power drops by the cost and the request shows as pending. As the teacher, confirm the request appears in the queue, deny it, and confirm the student's power is restored and the student sees "denied". Repeat with approval and confirm the cost stays spent.

**Acceptance Scenarios**:

1. **Given** a student has an equipped privilege power and enough power, **When** they use it, **Then** the cost is deducted immediately, a pending request is created, and the student is told the request awaits the teacher.
2. **Given** a pending request, **When** the teacher opens their classroom, **Then** they see a count of pending requests and can open a queue listing each request's student, character, power, privilege description and request time, oldest first.
3. **Given** a pending request, **When** the teacher approves it, **Then** the request is marked approved, the cost stays spent, and the student sees the approval the next time they view their powers or dashboard.
4. **Given** a pending request, **When** the teacher denies it (optionally with a short reason), **Then** the full held cost is returned to the student, the cooldown is cleared, and the student sees the denial and any reason.
5. **Given** a pending request, **When** the student cancels it before the teacher decides, **Then** the cost is returned and the request disappears from the teacher's queue.
6. **Given** a request is still pending at the end of the classroom's day, **When** the next day begins, **Then** the request expires, the cost is returned, and the expiry is visible to both student and teacher in the history.
7. **Given** a student already has a pending request for a particular power, **When** they try to use the same power again, **Then** they are told a request is already waiting and no further cost is taken.
8. **Given** a team privilege power (Frontal Assault), **When** the student uses it, **Then** one request covering the student's clan is created, and approval or denial applies to that single request.

---

### User Story 2 - Teachers choose which privileges their class allows (Priority: P1)

A teacher reviews the privilege powers for a classroom and switches off any their class does not allow (for example, Snack Time in a science lab). Students in that classroom can still see a disabled privilege in the power tree, marked as unavailable in this class, but cannot request it.

**Why this priority**: Without this control, teachers who disagree with a single privilege would have to delete or edit the shared default power, or deny every request. Teachers need to trust the system before they will turn privileges on.

**Independent Test**: Disable Snack Time for one classroom. As a student in that classroom with Snack Time equipped, attempt to use it and confirm it is refused with no cost taken. As a student in a different classroom of the same teacher, confirm Snack Time still works as a request.

**Acceptance Scenarios**:

1. **Given** a classroom with default settings, **When** the teacher views privilege settings, **Then** every privilege power is listed and enabled.
2. **Given** the teacher disables a privilege for a classroom, **When** a student in that classroom tries to use it, **Then** the use is refused with a message that the teacher has not enabled it in this class, and no cost is taken.
3. **Given** a privilege is disabled, **When** a student views their powers, **Then** the power is shown as unavailable in this class rather than hidden.
4. **Given** pending requests exist for a privilege, **When** the teacher disables that privilege, **Then** existing pending requests remain in the queue for a decision. They are not silently dropped.

---

### User Story 3 - Shields protect against behaviour HP loss (Priority: P2)

A student uses Shield Wall in the morning. Later the teacher records a behaviour infraction that would cost 10 HP. The shield absorbs 5 HP and is used up, and the student loses only 5 HP. The teacher sees in the incident result that a shield absorbed part of the loss.

**Why this priority**: Shields are a third of the Warrior and Sorcerer trees and currently have no effect on the HP loss students actually experience. Without this, the protective class identity is cosmetic.

**Independent Test**: Give a character an active 5-point shield, apply a 10 HP behaviour deduction, and confirm the character loses 5 HP, the shield is gone, and the incident records 5 absorbed. Apply a second 10 HP deduction and confirm the full 10 HP is lost.

**Acceptance Scenarios**:

1. **Given** a character with an active shield of strength N, **When** they receive a behaviour HP loss of D, **Then** they lose max(0, D − N) HP and the shield's remaining strength becomes max(0, N − D). A shield at zero strength is removed.
2. **Given** a character with several active shields, **When** they receive HP loss, **Then** shields are consumed oldest first until the loss is absorbed or the shields are exhausted.
3. **Given** a shield absorbs all of an HP loss, **When** the incident is recorded, **Then** the character's HP is unchanged, they do not fall, and the incident shows the requested loss, the amount absorbed and the amount applied.
4. **Given** a character has an active shield, **When** HP loss comes from the clan fall cascade or an audio-meter session with HP damage enabled, **Then** the shield absorbs it in the same way.
5. **Given** a shield is still unused at the end of the classroom's day, **When** the next day begins, **Then** the shield has expired.
6. **Given** a student views their character, **When** they have active shields, **Then** they see each shield's source and remaining strength.

---

### User Story 4 - Warriors take the hit for a teammate (Priority: P2)

A Warrior uses Protect Ally on a clanmate. When that clanmate next receives behaviour HP loss, the Warrior takes that loss instead and earns XP for protecting them. The teacher sees that the loss was redirected.

**Why this priority**: Taking the hit for a teammate is the signature Warrior mechanic in Classcraft and the main source of clan interdependence. It builds on the shield rules in Story 3.

**Independent Test**: Warrior W uses Protect Ally on clanmate A. Apply a 10 HP behaviour deduction to A. Confirm A's HP is unchanged, W loses 10 HP (less any of W's own shields), the guard is used up, W gains protection XP, and the incident records the redirection.

**Acceptance Scenarios**:

1. **Given** a Warrior is guarding a clanmate, **When** the clanmate receives behaviour HP loss, **Then** the clanmate loses no HP from that event and the Warrior receives the loss instead, reduced by the Warrior's own shields.
2. **Given** the redirected loss reduces the Warrior to 0 HP, **When** the loss is applied, **Then** the Warrior falls under the existing fallen rules and the protected clanmate does not.
3. **Given** a guard has redirected one HP-loss event, **When** the clanmate receives a later HP loss, **Then** the guard no longer applies.
4. **Given** a clanmate has both their own shield and a Warrior guard, **When** they receive HP loss, **Then** the guard redirects first, and the clanmate's own shield remains unused.
5. **Given** the Warrior leaves the clan, is deactivated, or is already fallen, **When** the guarded clanmate receives HP loss, **Then** the guard does not apply and the clanmate's own shields are used as normal.
6. **Given** a Warrior successfully protects a clanmate, **When** the redirection completes, **Then** the Warrior gains XP proportional to the HP taken, consistent with existing assist XP rules for heals.

---

### User Story 5 - Every default power does what its description says (Priority: P2)

A student reading any default power's description can predict exactly what will happen when they use it. Focus powers give power that can be spent immediately. Unbreakable and Last Stand are shields. Privilege powers say they need teacher approval.

**Why this priority**: Truthful descriptions are needed for student trust and are the precondition for commissioning the 33 power icons.

**Independent Test**: For each of the 33 default powers, use it in a test classroom and compare the observable outcome with its description. Every power matches.

**Acceptance Scenarios**:

1. **Given** a focus power (Battle Cry, Arcane Spark, Mana Transfer, Power Surge, Arcane Mastery), **When** it is used, **Then** each target immediately gains the stated amount of spendable power, capped at their maximum power. If every target is already at maximum, the use fails and the cost is refunded.
2. **Given** Unbreakable, **When** it is used, **Then** every clan member receives a 15-point shield, and the description says so.
3. **Given** Last Stand, **When** it is used, **Then** the target receives a 15-point shield, and the description does not promise automatic rescue from 0 HP.
4. **Given** any privilege power, **When** a student reads its description, **Then** it states that the teacher must approve the request.
5. **Given** Revive, Cheat Death or Rejuvenation, **When** their descriptions are read, **Then** they accurately state the behaviour: Revive brings a fallen ally to 1 HP, Cheat Death rolls the Cursed Die twice and keeps the better result, and Rejuvenation fully heals clan members who have not fallen.
6. **Given** a fallen character (0 HP), **When** any healing power other than Revive targets them, **Then** they are not healed, and the student is told that only Revive or the fallen process can bring them back. Today, ordinary heals and Rejuvenation restore a fallen character without resolving their fallen event.

---

### User Story 6 - Default powers keep a stable identity and icon slot (Priority: P3)

The project owner runs the power sync on an existing classroom database. Default powers that teachers have not customised are updated to the corrected effects and descriptions. Customised defaults are left alone and reported. Every default power has a stable identifier that does not change if its display name is edited, and an icon that falls back to a type-based symbol until art exists.

**Why this priority**: This unblocks Batch B of the art worklist and lets existing databases receive the corrections from Stories 3–5 without losing teacher edits. It has no direct student-facing value on its own.

**Independent Test**: On a copy of a database seeded before this feature, edit one default power's description as a teacher, then run the sync. Confirm every unedited default now matches the corrected catalogue, the edited power is untouched and listed in the sync report, all ability IDs and student-learned powers are unchanged, and each default has its stable identifier.

**Acceptance Scenarios**:

1. **Given** a database seeded before this feature, **When** the sync runs, **Then** each of the 33 default powers is assigned its stable identifier (`{class}_{snake_case_name}`, `universal_…` for shared powers) without changing its record identity.
2. **Given** an unedited default power whose effect or description differs from the corrected catalogue, **When** the sync runs, **Then** it is updated to match.
3. **Given** a default power a teacher has edited, **When** the sync runs, **Then** it is not overwritten and appears in the sync report as skipped because it was customised.
4. **Given** the sync has already run, **When** it runs again, **Then** it makes no further changes (idempotent).
5. **Given** a power has no icon artwork, **When** it is displayed anywhere, **Then** a type-based fallback symbol is shown. Once an icon file exists at the stable-identifier path, it is shown instead with no further data change.
6. **Given** a teacher renames a default power, **When** the sync runs, **Then** the power keeps its stable identifier and icon.

---

### Edge Cases

- A student's power regenerates while a request is pending. The held cost is already deducted, so regeneration proceeds from the lowered value, and a refund on denial never takes power above the student's maximum.
- A student moves to another classroom while a request is pending. The request stays with the original classroom's teacher, who can still decide it. A refund goes to the character.
- The teacher deletes or edits a privilege power that has pending requests. Pending requests keep the name and description shown at request time and can still be decided.
- Two teachers share a classroom. Either can decide a request, and the first decision wins. A second decision on an already-decided request is refused with a clear message.
- A shield of strength N absorbs part of an HP loss from an infraction. The incident still counts as an infraction for behaviour reporting, even if 0 HP was applied.
- The Warrior guarding a clanmate is also guarded by another Warrior. Redirection happens once only: redirected loss is applied to the guarding Warrior without triggering a further guard (no chains).
- A Warrior uses Protect Ally on a clanmate already guarded by another Warrior. The new guard replaces the old one, and the replaced guard's cost is not refunded.
- A Warrior uses Protect Ally on themselves. This is refused, because self-protection is what Shield Wall and Iron Will are for.
- A focus power targets all allies and some are at maximum power. Those allies gain nothing, the rest gain up to their maximum, and the use succeeds if at least one ally gained power.
- A teacher-created utility power is treated as a privilege power and follows the request flow.
- A teacher-created defence power follows the shield rules, using its configured strength.

## Requirements *(mandatory)*

### Functional Requirements

**Privilege requests**

- **FR-001**: The system MUST treat every utility power without a special game effect (all 12 default privilege powers and any teacher-created utility power) as a privilege power that requires teacher approval.
- **FR-002**: Using a privilege power MUST deduct its activation cost immediately, start its cooldown, and create a request in the pending state for the student's current classroom.
- **FR-003**: A request MUST end in exactly one of: approved, denied, cancelled by the student, or expired. Only pending requests can change state.
- **FR-004**: Denial, cancellation and expiry MUST return the full held cost to the character (never above their maximum power) and clear the power's cooldown. Approval MUST keep the cost spent.
- **FR-005**: The system MUST prevent a character from having more than one pending request for the same power.
- **FR-006**: Pending requests MUST expire at the end of the classroom's day.
- **FR-007**: Teachers of a classroom MUST see a pending-request count wherever they manage that classroom, and a queue listing pending requests oldest first with student, character, power name, privilege description, scope (individual or clan) and request time.
- **FR-008**: Teachers MUST be able to approve or deny each request. A denial MAY include a short reason shown to the student.
- **FR-009**: Students MUST be able to see their own requests with current state, decision time and any denial reason, and to cancel pending ones.
- **FR-010**: Each request MUST keep the power name and description as they were at request time.
- **FR-011**: Every request state change MUST be recorded in the existing audit trail with the acting user.

**Classroom privilege settings**

- **FR-012**: Teachers MUST be able to enable or disable each privilege power per classroom. All privilege powers are enabled by default.
- **FR-013**: Using a disabled privilege MUST be refused before any cost is taken, with a message that it is not enabled in this class.
- **FR-014**: Disabled privileges MUST remain visible to students, marked as unavailable in this class.

**Shields and protection**

- **FR-015**: Defence powers MUST grant each target a shield whose strength equals the power's configured strength and which lasts until it is used up or until the end of the classroom's day, whichever comes first.
- **FR-016**: All HP loss from behaviour infractions, the clan fall cascade, and audio-meter sessions with HP damage enabled MUST be reduced by the target's active shields, consumed oldest first. Healing and voluntary game actions are not affected.
- **FR-017**: Each behaviour incident MUST record the HP loss requested, the amount absorbed by shields, the amount redirected (if any) and the amount actually applied. Teachers see this breakdown in the deduction result and incident history.
- **FR-018**: A character whose applied HP loss is 0 MUST NOT fall from that event.
- **FR-019**: Protect Ally MUST create a guard from the casting Warrior to one clanmate other than themselves. The guard redirects the next single HP-loss event the clanmate receives to the Warrior, then ends. It also ends at the end of the classroom's day.
- **FR-020**: Redirected HP loss MUST be reduced by the Warrior's own shields, MUST NOT trigger any further guard, and MAY cause the Warrior to fall under existing fallen rules.
- **FR-021**: A guard MUST NOT apply if the Warrior is no longer in the clanmate's clan, is inactive, or is fallen at the time of the HP loss.
- **FR-022**: A Warrior who absorbs redirected HP loss MUST gain XP for it on the same basis as assist XP for heals.
- **FR-023**: Students MUST see their active shields (source and remaining strength) and any guard protecting them or that they are providing.

**Truthful catalogue**

- **FR-024**: Focus powers MUST grant their stated amount as immediately spendable power to each target, capped at the target's maximum power. A use that grants nothing to any target MUST fail and refund its cost.
- **FR-025**: Unbreakable MUST be a clan-wide 15-point shield. Last Stand MUST be a single-ally 15-point shield. Their descriptions MUST match.
- **FR-026**: Healing powers other than Revive MUST NOT restore HP to a fallen character. For group heals, fallen clan members are skipped and the rest are healed.
- **FR-027**: All 33 default power descriptions MUST accurately describe the effect produced under this specification, and privilege descriptions MUST state that teacher approval is required.

**Stable identity and sync**

- **FR-028**: Every default power MUST have a stable identifier, unique across powers, that is independent of its editable display name and follows `{class}_{snake_case_name}` (`universal_` for shared powers, apostrophes removed), matching `Ideas/ART_ASSET_WORKLIST.md` §4.
- **FR-029**: Each power MUST resolve to an icon at the location derived from its stable identifier when that artwork exists, and to a type-based fallback symbol otherwise.
- **FR-030**: The system MUST be able to tell whether a teacher has customised a default power.
- **FR-031**: The power sync MUST, for default powers not customised by a teacher, update effect fields and descriptions to the corrected catalogue. It MUST assign stable identifiers to all defaults, never change record identities or students' learned powers, skip and report customised defaults, and be idempotent.

### Key Entities

- **Power (existing)**: A learnable ability. Gains a stable identifier, an icon reference derived from it, and a "customised by teacher" marker. Privilege powers are identified by being utility powers without a special game effect.
- **Privilege Request (new)**: One use of a privilege power awaiting or having received a teacher decision. Records the requesting character, the classroom, the power, the power name and description at request time, the scope (individual or clan), the cost held, the state (pending, approved, denied, cancelled, expired), the request time, the decision time, the deciding user and an optional denial reason.
- **Classroom Privilege Setting (new)**: Whether a given privilege power is enabled in a given classroom. Absence means enabled.
- **Shield (extends the existing status effect)**: Protection on a character with a source power, starting strength, remaining strength and expiry.
- **Guard (new)**: A one-use protection link from a Warrior to a clanmate, with source power, creation time, expiry and used/unused state.
- **Behaviour Incident (existing)**: Gains requested, absorbed, redirected and applied HP amounts, and the guarding character if redirected.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All 33 default powers produce an outcome a student or teacher can observe and that matches the power's description (up from 9 of 33 today), verified by a per-power check.
- **SC-002**: A teacher can find and decide a pending privilege request in under 10 seconds from the classroom view, in no more than two actions after opening the queue.
- **SC-003**: A student sees the outcome of their request on their next page view after the teacher decides, with no manual refresh of other data needed.
- **SC-004**: Across every request path (approve, deny, cancel, expire), held cost is accounted for exactly: no power is lost or created, verified by automated tests for each path.
- **SC-005**: For every behaviour HP loss on a shielded or guarded character, the recorded requested, absorbed, redirected and applied amounts add up exactly, verified by automated tests.
- **SC-006**: Running the power sync on a pre-feature database copy updates all unedited defaults, preserves 100% of teacher edits and learned powers, and makes no changes on a second run.
- **SC-007**: The 33-icon art brief can be issued with every stable identifier final and every power's effect matching its art concept, with no open "effect contract" items left in the art worklist.

## Assumptions

- **Cost is held on request, not charged on approval.** This prevents request spam and makes refunds explicit. Recommended in the analysis that led to this feature; open to change at review.
- **Shields absorb a fixed amount and are used up**, rather than reducing every hit for a time window. This is easier for students to understand and cannot stack into permanent immunity.
- **Shields and guards last until used or the end of the classroom's day.** The current 5–10 minute durations are too short to matter in a lesson. Teachers can still shorten a power's duration when editing it.
- **Protect Ally is applied in advance, not chosen at the moment of HP loss.** Classcraft lets Warriors respond as damage happens, but this app has no real-time prompt during a teacher's deduction. A one-use guard set up in advance gives the same "take the hit" outcome without one.
- **Focus powers grant spendable power immediately**, which is what their current descriptions already promise students. The temporary ceiling increase is removed.
- **"End of the classroom's day"** means local midnight in the school's timezone. The app has no timezone handling today (everything is UTC, and UTC midnight is 10 am in Brisbane), so one app-wide school timezone setting is added, defaulting to Australia/Brisbane. No per-classroom timezone setting is added.
- **Learning cost, unlock levels, class assignments, prerequisites, activation costs and the four-equipped-slot rule do not change.** Only effects and descriptions are corrected.
- **No push notifications.** Teachers see request counts when they view their classroom, and students see outcomes on their next page view.
- **Out of scope**: random daily events, boss battles, parent views, reactive (real-time) Protect prompts, new powers, and balance changes beyond FR-024–FR-027.
- **Depends on** the existing behaviour system (infractions, fallen events, Cursed Die, clan cascade), the audio meter HP option from spec 005, the audit log, and the existing power learning/equipping flow.
