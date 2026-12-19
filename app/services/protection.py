"""Shields and Protect Ally guards for behaviour-type HP loss (spec 006).

``apply_protected_hp_loss`` never commits; the caller owns the transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.models import db
from app.models.character import Character, StatusEffect
from app.models.power_effects import PowerGuard, PowerGuardStatus
from app.services.school_day import end_of_school_day

SHIELD_EFFECT = "shield"


def _now(now: Optional[datetime]) -> datetime:
    return now or datetime.utcnow()


@dataclass
class HpLossOutcome:
    requested: int
    absorbed: int = 0
    redirected: int = 0
    applied: int = 0
    guardian: Optional[Character] = None
    guardian_outcome: Optional["HpLossOutcome"] = None
    guard: Optional[PowerGuard] = None
    shields_consumed: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "requested": self.requested,
            "absorbed": self.absorbed,
            "redirected": self.redirected,
            "applied": self.applied,
            "shields": list(self.shields_consumed),
        }


def shield_expiry(ability, now: datetime) -> datetime:
    """End of school day, or sooner when the power has a positive duration (minutes)."""
    end = end_of_school_day(now)
    minutes = getattr(ability, "duration", 0) or 0
    if minutes > 0:
        return min(now + timedelta(minutes=minutes), end)
    return end


def grant_shield(target: Character, ability, now: Optional[datetime] = None) -> StatusEffect:
    now = _now(now)
    strength = max(0, int(ability.power or 0))
    effect = StatusEffect(
        character_id=target.id,
        effect_type=SHIELD_EFFECT,
        stat_affected=SHIELD_EFFECT,
        amount=strength,
        remaining_amount=strength,
        expires_at=shield_expiry(ability, now),
        source=ability.name,
    )
    db.session.add(effect)
    db.session.flush()
    return effect


def active_shields(character: Character, now: Optional[datetime] = None) -> List[StatusEffect]:
    now = _now(now)
    return (
        StatusEffect.query.filter(
            StatusEffect.character_id == character.id,
            StatusEffect.effect_type == SHIELD_EFFECT,
            StatusEffect.expires_at > now,
        )
        .order_by(StatusEffect.id.asc())
        .all()
    )


def _remaining(shield: StatusEffect) -> int:
    return shield.remaining_amount if shield.remaining_amount is not None else (shield.amount or 0)


def _absorb(character: Character, amount: int, now: datetime, outcome: HpLossOutcome) -> int:
    """Consume shields oldest first. Returns HP left to apply."""
    left = amount
    for shield in active_shields(character, now):
        if left <= 0:
            break
        remaining = _remaining(shield)
        if remaining <= 0:
            db.session.delete(shield)
            continue
        used = min(remaining, left)
        left -= used
        outcome.absorbed += used
        remaining -= used
        outcome.shields_consumed.append(
            {"source": shield.source, "absorbed": used, "remaining": remaining}
        )
        if remaining <= 0:
            db.session.delete(shield)
        else:
            shield.remaining_amount = remaining
            db.session.add(shield)
    db.session.flush()
    return left


# --- guards -------------------------------------------------------------------


def grant_guard(guardian: Character, protected: Character, ability, now: Optional[datetime] = None) -> PowerGuard:
    """Create a guard; any existing active guard on ``protected`` becomes replaced."""
    now = _now(now)
    for old in PowerGuard.query.filter_by(
        protected_character_id=protected.id, status=PowerGuardStatus.ACTIVE
    ).all():
        old.status = PowerGuardStatus.REPLACED
        db.session.add(old)
    guard = PowerGuard(
        guardian_character_id=guardian.id,
        protected_character_id=protected.id,
        ability_id=getattr(ability, "id", None),
        source=ability.name,
        status=PowerGuardStatus.ACTIVE,
        expires_at=end_of_school_day(now),
    )
    db.session.add(guard)
    db.session.flush()
    return guard


def _guard_valid(guard: PowerGuard, protected: Character) -> bool:
    guardian = Character.query.get(guard.guardian_character_id)
    if guardian is None or not guardian.is_active:
        return False
    if not guardian.clan_id or guardian.clan_id != protected.clan_id:
        return False
    if (guardian.health or 0) <= 0:
        return False
    return True


def active_guard_for(protected: Character, now: Optional[datetime] = None) -> Optional[PowerGuard]:
    """The active, unexpired, currently valid guard on ``protected`` (or None)."""
    now = _now(now)
    guards = (
        PowerGuard.query.filter(
            PowerGuard.protected_character_id == protected.id,
            PowerGuard.status == PowerGuardStatus.ACTIVE,
            PowerGuard.expires_at > now,
        )
        .order_by(PowerGuard.id.desc())
        .all()
    )
    for guard in guards:
        if _guard_valid(guard, protected):
            return guard
    return None


def outgoing_guards(guardian: Character, now: Optional[datetime] = None) -> List[PowerGuard]:
    now = _now(now)
    return PowerGuard.query.filter(
        PowerGuard.guardian_character_id == guardian.id,
        PowerGuard.status == PowerGuardStatus.ACTIVE,
        PowerGuard.expires_at > now,
    ).all()


def protection_summary(character: Character, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Shields and guards for the student character page."""
    now = _now(now)
    incoming = active_guard_for(character, now)
    return {
        "active_shields": [
            {"source": s.source, "remaining": _remaining(s), "starting": s.amount}
            for s in active_shields(character, now)
            if _remaining(s) > 0
        ],
        "incoming_guard": (
            {
                "guardian_name": incoming.guardian.name if incoming.guardian else "A teammate",
                "source": incoming.source,
            }
            if incoming
            else None
        ),
        "outgoing_guards": [
            {"protected_name": g.protected.name if g.protected else "A teammate", "source": g.source}
            for g in outgoing_guards(character, now)
        ],
    }


# --- HP loss ------------------------------------------------------------------


def apply_protected_hp_loss(
    character: Character,
    amount: int,
    *,
    allow_redirect: bool = True,
    now: Optional[datetime] = None,
) -> HpLossOutcome:
    """Apply HP loss after guard redirect and shield absorption. Does not commit."""
    now = _now(now)
    amount = max(0, int(amount or 0))
    outcome = HpLossOutcome(requested=amount)
    if amount == 0:
        return outcome

    if allow_redirect:
        guard = active_guard_for(character, now)
        if guard is not None:
            guardian = Character.query.get(guard.guardian_character_id)
            guard.status = PowerGuardStatus.USED
            guard.used_at = now
            db.session.add(guard)
            db.session.flush()
            guardian_outcome = apply_protected_hp_loss(
                guardian, amount, allow_redirect=False, now=now
            )
            outcome.redirected = amount
            outcome.guardian = guardian
            outcome.guardian_outcome = guardian_outcome
            outcome.guard = guard
            return outcome

    left = _absorb(character, amount, now, outcome)
    if left > 0:
        character.health = max(0, (character.health or 0) - left)
        db.session.add(character)
    outcome.applied = left
    db.session.flush()
    return outcome


def guard_xp(amount: int) -> int:
    """XP for a Warrior who took a redirected hit (mirrors heal assist XP, floor 1)."""
    return max(1, int(amount) // 2)
