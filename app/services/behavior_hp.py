"""Behaviour HP loss, including shields and Protect Ally (spec 006)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from app.models import db
from app.models.audit import AuditLog, EventType
from app.models.behavior import BehaviorIncident, FallenEvent, FallenTriggerSource
from app.models.character import Character
from app.models.student import Student

logger = logging.getLogger(__name__)


def deduct_hp_for_behavior(
    character: Character,
    classroom_id: int,
    teacher_user_id: Optional[int],
    hp_amount: int,
    description: str,
    infraction_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Apply HP loss, log incident, optionally start fallen flow."""
    from app.services.behavior import _log_behavior_penalty, initiate_fall

    if hp_amount <= 0:
        raise ValueError("hp_amount must be positive")
    student = Student.query.get(character.student_id)
    if not student or student.class_id != classroom_id:
        raise ValueError("Character is not in this classroom")

    from app.services import protection

    incident = BehaviorIncident(
        character_id=character.id,
        classroom_id=classroom_id,
        infraction_id=infraction_id,
        hp_deducted=hp_amount,
        hp_requested=hp_amount,
        applied_by_user_id=teacher_user_id,
        description=description,
    )
    db.session.add(incident)
    db.session.flush()

    outcome = protection.apply_protected_hp_loss(character, hp_amount)
    incident.hp_absorbed = outcome.absorbed
    incident.hp_redirected = outcome.redirected
    incident.hp_deducted = outcome.applied
    db.session.add(incident)

    guardian_info = None
    guardian_fallen = None
    if outcome.guardian is not None:
        guardian = outcome.guardian
        g_out = outcome.guardian_outcome
        incident.guarded_by_character_id = guardian.id
        if outcome.guard is not None:
            outcome.guard.incident_id = incident.id
            db.session.add(outcome.guard)
        xp = protection.guard_xp(hp_amount)
        guardian.gain_experience(xp)
        db.session.add(guardian)
        db.session.flush()
        if guardian.health == 0:
            guardian_fallen = initiate_fall(guardian, classroom_id, incident=None)
        guardian_info = {
            "character_id": guardian.id,
            "name": guardian.name,
            "hp_applied": g_out.applied if g_out else 0,
            "hp_absorbed": g_out.absorbed if g_out else 0,
            "health": guardian.health,
            "fallen_event_id": guardian_fallen.id if guardian_fallen else None,
            "xp_awarded": xp,
        }
    db.session.flush()

    fallen = None
    if character.health == 0 and outcome.applied > 0:
        fallen = initiate_fall(character, classroom_id, incident=incident)

    db.session.commit()

    _log_behavior_penalty(
        character,
        teacher_user_id,
        {
            "incident_id": incident.id,
            "hp_deducted": outcome.applied,
            "hp_requested": hp_amount,
            "hp_absorbed": outcome.absorbed,
            "hp_redirected": outcome.redirected,
            "guarded_by_character_id": incident.guarded_by_character_id,
            "description": description,
            "infraction_id": infraction_id,
            "fallen_event_id": fallen.id if fallen else None,
        },
    )
    if outcome.absorbed or outcome.redirected:
        _log_hp_protected(character, teacher_user_id, incident, outcome)

    return {
        "success": True,
        "health": character.health,
        "max_health": character.max_health,
        "incident_id": incident.id,
        "fallen_event_id": fallen.id if fallen else None,
        "awaiting_rescue": bool(fallen),
        "hp_requested": hp_amount,
        "hp_absorbed": outcome.absorbed,
        "hp_redirected": outcome.redirected,
        "hp_applied": outcome.applied,
        "shields": outcome.shields_consumed,
        "guardian": guardian_info,
    }


def _log_hp_protected(character, teacher_user_id, incident, outcome, commit: bool = True) -> None:
    try:
        AuditLog.log_event(
            EventType.HP_PROTECTED,
            event_data={
                "incident_id": incident.id if incident else None,
                "character_id": character.id,
                **outcome.to_dict(),
                "guardian_id": outcome.guardian.id if outcome.guardian else None,
            },
            user_id=teacher_user_id,
            character_id=character.id,
            commit=commit,
        )
    except Exception as exc:  # pragma: no cover
        logger.warning("HP_PROTECTED audit failed: %s", exc)


def _apply_cascade_team_damage(
    resolved_fallen: FallenEvent,
    depth: int,
) -> List[int]:
    """Teammates lose cascade HP; new falls get awaiting events. Returns new fallen_event ids."""
    from app.services.behavior import (
        MAX_CASCADE_DEPTH,
        get_active_awaiting_fallen,
        get_or_create_settings,
        initiate_fall,
    )

    if depth >= MAX_CASCADE_DEPTH:
        return []
    settings = get_or_create_settings(resolved_fallen.classroom_id)
    amt = settings.cascade_hp_damage or 0
    if amt <= 0:
        return []

    victim = resolved_fallen.character
    if not victim.clan_id:
        return []

    mates = (
        Character.query.filter_by(clan_id=victim.clan_id, is_active=True)
        .filter(Character.id != victim.id)
        .all()
    )

    from app.services import protection

    new_ids: List[int] = []
    outcomes = {}
    guardians_to_check: List[Character] = []
    for m in mates:
        outcome = protection.apply_protected_hp_loss(m, amt)
        outcomes[m.id] = outcome
        if outcome.guardian is not None:
            outcome.guardian.gain_experience(protection.guard_xp(amt))
            db.session.add(outcome.guardian)
            guardians_to_check.append(outcome.guardian)
        if outcome.absorbed or outcome.redirected:
            _log_hp_protected(m, None, None, outcome, commit=False)
    db.session.flush()

    for g in guardians_to_check:
        if g.health == 0 and not get_active_awaiting_fallen(g.id):
            fe = initiate_fall(
                g,
                resolved_fallen.classroom_id,
                incident=None,
                trigger=FallenTriggerSource.CASCADE,
            )
            if fe:
                new_ids.append(fe.id)

    for m in mates:
        if m.health == 0 and outcomes[m.id].applied > 0 and not get_active_awaiting_fallen(m.id):
            fe = initiate_fall(
                m,
                resolved_fallen.classroom_id,
                incident=None,
                trigger=FallenTriggerSource.CASCADE,
            )
            if fe:
                new_ids.append(fe.id)
    db.session.flush()
    return new_ids
