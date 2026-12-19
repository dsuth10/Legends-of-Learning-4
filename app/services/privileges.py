"""Classroom privilege requests and per-classroom privilege settings (spec 006)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import or_

from app.models import db
from app.models.ability import Ability, CharacterAbility
from app.models.audit import AuditLog, EventType
from app.models.character import Character
from app.models.classroom import Classroom
from app.models.power_effects import (
    ClassroomPrivilegeSetting,
    PrivilegeRequest,
    PrivilegeRequestStatus as S,
)
from app.models.student import Student
from app.services.school_day import end_of_school_day, start_of_school_day

logger = logging.getLogger(__name__)

RECENT_DAYS = 14


class PrivilegeError(Exception):
    """Raised for request-flow failures. ``status`` is the HTTP status to return."""

    def __init__(self, message: str, code: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def _now(now: Optional[datetime]) -> datetime:
    return now or datetime.utcnow()


def _audit(event_type, data: Dict[str, Any], user_id, character_id) -> None:
    try:
        AuditLog.log_event(
            event_type, event_data=data, user_id=user_id, character_id=character_id, commit=False
        )
    except Exception as exc:  # pragma: no cover
        logger.warning("privilege audit failed: %s", exc)


# --- settings -----------------------------------------------------------------


def is_privilege_enabled(classroom_id: Optional[int], ability_id: int) -> bool:
    if classroom_id is None:
        return True
    row = ClassroomPrivilegeSetting.query.filter_by(
        classroom_id=classroom_id, ability_id=ability_id
    ).first()
    return True if row is None else bool(row.enabled)


def disabled_privilege_ids(classroom_id: Optional[int]) -> set:
    if classroom_id is None:
        return set()
    rows = ClassroomPrivilegeSetting.query.filter_by(classroom_id=classroom_id, enabled=False).all()
    return {r.ability_id for r in rows}


def privilege_powers_for_teacher(teacher_id: int) -> List[Ability]:
    rows = (
        Ability.query.filter(Ability.type == "utility")
        .filter(or_(Ability.is_default.is_(True), Ability.created_by_teacher_id == teacher_id))
        .order_by(Ability.class_restriction, Ability.level_requirement, Ability.name)
        .all()
    )
    return [a for a in rows if a.is_privilege]


def list_privilege_settings(classroom: Classroom) -> List[Dict[str, Any]]:
    disabled = disabled_privilege_ids(classroom.id)
    return [
        {
            "ability_id": a.id,
            "catalogue_key": a.catalogue_key,
            "name": a.name,
            "description": a.description,
            "class_restriction": a.class_restriction,
            "enabled": a.id not in disabled,
        }
        for a in privilege_powers_for_teacher(classroom.teacher_id)
    ]


def set_privilege_enabled(classroom: Classroom, ability_id: int, enabled: bool, user_id: int) -> Dict[str, Any]:
    ability = Ability.query.get(ability_id)
    if ability is None or not ability.is_privilege:
        raise PrivilegeError("That power is not a classroom privilege.", "NOT_A_PRIVILEGE", 400)
    if not ability.is_default and ability.created_by_teacher_id != classroom.teacher_id:
        raise PrivilegeError("That power is not a classroom privilege.", "NOT_A_PRIVILEGE", 400)
    row = ClassroomPrivilegeSetting.query.filter_by(
        classroom_id=classroom.id, ability_id=ability_id
    ).first()
    if row is None:
        row = ClassroomPrivilegeSetting(classroom_id=classroom.id, ability_id=ability_id)
    row.enabled = bool(enabled)
    row.updated_by_user_id = user_id
    db.session.add(row)
    db.session.commit()
    return {"ability_id": ability_id, "enabled": bool(enabled)}


# --- serialisation ------------------------------------------------------------


def serialize_request(req: PrivilegeRequest) -> Dict[str, Any]:
    character = req.character
    student = Student.query.get(character.student_id) if character else None
    user = student.user if student else None
    student_name = None
    if user is not None:
        student_name = user.full_name or user.display_name or user.username
    return {
        "id": req.id,
        "status": req.status,
        "ability_id": req.ability_id,
        "ability_name": req.ability_name,
        "ability_description": req.ability_description,
        "scope": req.scope,
        "clan_id": req.clan_id,
        "clan_name": req.clan.name if req.clan else None,
        "character_id": req.character_id,
        "character_name": character.name if character else None,
        "student_name": student_name,
        "classroom_id": req.classroom_id,
        "cost_held": req.cost_held,
        "created_at": req.created_at.isoformat() if req.created_at else None,
        "expires_at": req.expires_at.isoformat() if req.expires_at else None,
        "decided_at": req.decided_at.isoformat() if req.decided_at else None,
        "denial_reason": req.denial_reason,
    }


# --- lifecycle ----------------------------------------------------------------


def _refund(req: PrivilegeRequest) -> None:
    character = Character.query.get(req.character_id)
    if character is not None:
        max_power = character.max_power if character.max_power is not None else character.power
        character.power = min(max_power, (character.power or 0) + (req.cost_held or 0))
        db.session.add(character)
    if req.ability_id is not None:
        ca = CharacterAbility.query.filter_by(
            character_id=req.character_id, ability_id=req.ability_id
        ).first()
        if ca is not None:
            ca.last_used_at = req.previous_last_used_at
            db.session.add(ca)


def _transition(
    req: PrivilegeRequest,
    to_status: str,
    *,
    now: datetime,
    user_id: Optional[int],
    reason: Optional[str] = None,
    require_unexpired: bool = True,
) -> bool:
    """Conditional pending -> terminal transition. Returns True if this call won."""
    query = db.session.query(PrivilegeRequest).filter(
        PrivilegeRequest.id == req.id, PrivilegeRequest.status == S.PENDING
    )
    if require_unexpired:
        query = query.filter(PrivilegeRequest.expires_at > now)
    values = {"status": to_status, "decided_at": now, "decided_by_user_id": user_id}
    if reason is not None:
        values["denial_reason"] = reason
    won = query.update(values, synchronize_session=False) == 1
    if not won:
        return False
    db.session.refresh(req)
    refunded = 0
    if to_status in (S.DENIED, S.CANCELLED, S.EXPIRED):
        _refund(req)
        refunded = req.cost_held or 0
    _audit(
        EventType.PRIVILEGE_DECISION,
        {
            "request_id": req.id,
            "ability_name": req.ability_name,
            "from": S.PENDING,
            "to": to_status,
            "cost_refunded": refunded,
            "reason": reason,
        },
        user_id,
        req.character_id,
    )
    return True


def expire_stale(
    now: Optional[datetime] = None,
    *,
    classroom_ids: Optional[Iterable[int]] = None,
    character_id: Optional[int] = None,
) -> int:
    """Expire pending requests past ``expires_at`` and refund them. Commits. Idempotent."""
    now = _now(now)
    query = PrivilegeRequest.query.filter(
        PrivilegeRequest.status == S.PENDING, PrivilegeRequest.expires_at <= now
    )
    if classroom_ids is not None:
        ids = list(classroom_ids)
        if not ids:
            return 0
        query = query.filter(PrivilegeRequest.classroom_id.in_(ids))
    if character_id is not None:
        query = query.filter(PrivilegeRequest.character_id == character_id)
    count = 0
    for req in query.all():
        if _transition(req, S.EXPIRED, now=now, user_id=None, require_unexpired=False):
            count += 1
    if count:
        db.session.commit()
    return count


def pending_request_for(character_id: int, ability_id: int) -> Optional[PrivilegeRequest]:
    return PrivilegeRequest.query.filter_by(
        character_id=character_id, ability_id=ability_id, status=S.PENDING
    ).first()


def create_request(
    character: Character,
    char_ability: CharacterAbility,
    ability: Ability,
    classroom_id: int,
    *,
    user_id: Optional[int] = None,
    now: Optional[datetime] = None,
) -> PrivilegeRequest:
    """Hold the cost, start the cooldown, and create a pending request. Commits.

    Caller has already checked ownership, settings, cooldown, power and duplicates.
    """
    now = _now(now)
    cost = ability.cost or 0
    if (character.power or 0) < cost:
        raise PrivilegeError(
            f"Not enough power to use this ability (needs {cost}, you have {character.power}).",
            "NOT_ENOUGH_POWER",
        )
    scope = "clan" if (ability.target_type or "").lower() == "all_allies" else "individual"
    req = PrivilegeRequest(
        character_id=character.id,
        classroom_id=classroom_id,
        ability_id=ability.id,
        ability_name=ability.name,
        ability_description=ability.description,
        scope=scope,
        clan_id=character.clan_id if scope == "clan" else None,
        cost_held=cost,
        previous_last_used_at=char_ability.last_used_at,
        status=S.PENDING,
        expires_at=end_of_school_day(now),
    )
    character.power = (character.power or 0) - cost
    char_ability.last_used_at = now
    db.session.add_all([req, character, char_ability])
    db.session.flush()
    _audit(
        EventType.PRIVILEGE_REQUEST,
        {
            "request_id": req.id,
            "ability_id": ability.id,
            "ability_name": ability.name,
            "scope": scope,
            "cost_held": cost,
            "classroom_id": classroom_id,
        },
        user_id,
        character.id,
    )
    db.session.commit()
    return req


def _teacher_request_or_error(request_id: int, teacher_id: int) -> PrivilegeRequest:
    req = PrivilegeRequest.query.get(request_id)
    if req is None:
        raise PrivilegeError("Request not found.", "NOT_FOUND", 404)
    classroom = Classroom.query.get(req.classroom_id)
    if classroom is None or classroom.teacher_id != teacher_id:
        raise PrivilegeError("Request not found.", "NOT_FOUND", 404)
    return req


def _decide(req: PrivilegeRequest, to_status: str, user_id: int, now: datetime, reason=None) -> PrivilegeRequest:
    if req.status != S.PENDING:
        raise PrivilegeError("This request has already been decided.", "REQUEST_NOT_PENDING", 409)
    if req.expires_at <= now:
        _transition(req, S.EXPIRED, now=now, user_id=None, require_unexpired=False)
        db.session.commit()
        raise PrivilegeError("This request expired at the end of the school day.", "REQUEST_EXPIRED", 409)
    if not _transition(req, to_status, now=now, user_id=user_id, reason=reason):
        db.session.rollback()
        raise PrivilegeError("This request has already been decided.", "REQUEST_NOT_PENDING", 409)
    db.session.commit()
    return req


def approve_request(request_id: int, teacher_id: int, *, user_id: int, now: Optional[datetime] = None):
    req = _teacher_request_or_error(request_id, teacher_id)
    return _decide(req, S.APPROVED, user_id, _now(now))


def deny_request(
    request_id: int,
    teacher_id: int,
    *,
    user_id: int,
    reason: Optional[str] = None,
    now: Optional[datetime] = None,
):
    req = _teacher_request_or_error(request_id, teacher_id)
    reason = (reason or "").strip() or None
    if reason and len(reason) > 200:
        raise PrivilegeError("Reason must be 200 characters or fewer.", "VALIDATION_ERROR", 400)
    return _decide(req, S.DENIED, user_id, _now(now), reason=reason)


def cancel_request(request_id: int, character: Character, *, user_id: int, now: Optional[datetime] = None):
    req = PrivilegeRequest.query.get(request_id)
    if req is None or req.character_id != character.id:
        raise PrivilegeError("Request not found.", "NOT_FOUND", 404)
    now = _now(now)
    expire_stale(now, character_id=character.id)
    db.session.refresh(req)
    if req.status != S.PENDING:
        raise PrivilegeError("This request can no longer be cancelled.", "REQUEST_NOT_PENDING", 409)
    if not _transition(req, S.CANCELLED, now=now, user_id=user_id):
        db.session.rollback()
        raise PrivilegeError("This request can no longer be cancelled.", "REQUEST_NOT_PENDING", 409)
    db.session.commit()
    return req


# --- queries ------------------------------------------------------------------


def teacher_classroom_ids(teacher_id: int) -> List[int]:
    return [c.id for c in Classroom.query.filter_by(teacher_id=teacher_id).all()]


def pending_count_for_teacher(teacher_id: int, now: Optional[datetime] = None) -> int:
    ids = teacher_classroom_ids(teacher_id)
    if not ids:
        return 0
    expire_stale(now, classroom_ids=ids)
    return PrivilegeRequest.query.filter(
        PrivilegeRequest.classroom_id.in_(ids), PrivilegeRequest.status == S.PENDING
    ).count()


def list_for_character(character_id: int, now: Optional[datetime] = None) -> Dict[str, List[Dict[str, Any]]]:
    now = _now(now)
    expire_stale(now, character_id=character_id)
    since = now - timedelta(days=RECENT_DAYS)
    rows = (
        PrivilegeRequest.query.filter(PrivilegeRequest.character_id == character_id)
        .filter(or_(PrivilegeRequest.status == S.PENDING, PrivilegeRequest.created_at >= since))
        .order_by(PrivilegeRequest.created_at.desc(), PrivilegeRequest.id.desc())
        .all()
    )
    return {
        "pending": [serialize_request(r) for r in rows if r.status == S.PENDING],
        "recent": [serialize_request(r) for r in rows if r.status != S.PENDING],
    }


def pending_by_ability(character_id: int) -> Dict[int, Dict[str, Any]]:
    rows = PrivilegeRequest.query.filter_by(character_id=character_id, status=S.PENDING).all()
    return {r.ability_id: serialize_request(r) for r in rows if r.ability_id is not None}


def queue_for_classrooms(classroom_ids: List[int], now: Optional[datetime] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Pending queue (oldest first) and today's history for the teacher page."""
    now = _now(now)
    if not classroom_ids:
        return {"pending": [], "history": []}
    expire_stale(now, classroom_ids=classroom_ids)
    pending = (
        PrivilegeRequest.query.filter(
            PrivilegeRequest.classroom_id.in_(classroom_ids), PrivilegeRequest.status == S.PENDING
        )
        .order_by(PrivilegeRequest.created_at.asc(), PrivilegeRequest.id.asc())
        .all()
    )
    history = (
        PrivilegeRequest.query.filter(
            PrivilegeRequest.classroom_id.in_(classroom_ids),
            PrivilegeRequest.status != S.PENDING,
            PrivilegeRequest.decided_at >= start_of_school_day(now),
        )
        .order_by(PrivilegeRequest.decided_at.desc())
        .all()
    )
    return {
        "pending": [serialize_request(r) for r in pending],
        "history": [serialize_request(r) for r in history],
    }
