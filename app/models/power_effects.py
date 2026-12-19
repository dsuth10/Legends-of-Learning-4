"""Privilege requests, per-classroom privilege settings, and Protect Ally guards (spec 006)."""

from __future__ import annotations

from app.models import db
from app.models.base import Base


class PrivilegeRequestStatus:
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

    TERMINAL = (APPROVED, DENIED, CANCELLED, EXPIRED)


class PrivilegeRequest(Base):
    """One use of a classroom-privilege power awaiting or having received a teacher decision."""

    __tablename__ = "privilege_requests"

    id = db.Column(db.Integer, primary_key=True)
    character_id = db.Column(
        db.Integer, db.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False
    )
    classroom_id = db.Column(
        db.Integer, db.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False
    )
    ability_id = db.Column(
        db.Integer, db.ForeignKey("abilities.id", ondelete="SET NULL"), nullable=True
    )
    ability_name = db.Column(db.String(64), nullable=False)
    ability_description = db.Column(db.Text, nullable=True)
    scope = db.Column(db.String(16), nullable=False, default="individual")
    clan_id = db.Column(db.Integer, db.ForeignKey("clans.id", ondelete="SET NULL"), nullable=True)
    cost_held = db.Column(db.Integer, nullable=False, default=0)
    previous_last_used_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(16), nullable=False, default=PrivilegeRequestStatus.PENDING)
    expires_at = db.Column(db.DateTime, nullable=False)
    decided_at = db.Column(db.DateTime, nullable=True)
    decided_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    denial_reason = db.Column(db.String(200), nullable=True)

    character = db.relationship("Character", foreign_keys=[character_id])
    classroom = db.relationship("Classroom", foreign_keys=[classroom_id])
    ability = db.relationship("Ability", foreign_keys=[ability_id])
    clan = db.relationship("Clan", foreign_keys=[clan_id])
    decided_by = db.relationship("User", foreign_keys=[decided_by_user_id])

    __table_args__ = (
        db.Index("idx_priv_req_class_status_created", "classroom_id", "status", "created_at"),
        db.Index("idx_priv_req_char_status", "character_id", "status"),
        db.Index(
            "uq_priv_req_pending_char_ability",
            "character_id",
            "ability_id",
            unique=True,
            sqlite_where=db.text("status = 'pending'"),
            postgresql_where=db.text("status = 'pending'"),
        ),
    )

    def __repr__(self):
        return f"<PrivilegeRequest {self.id} {self.ability_name} {self.status}>"


class ClassroomPrivilegeSetting(Base):
    """Whether a privilege power is enabled in a classroom. No row means enabled."""

    __tablename__ = "classroom_privilege_settings"

    id = db.Column(db.Integer, primary_key=True)
    classroom_id = db.Column(
        db.Integer, db.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ability_id = db.Column(
        db.Integer, db.ForeignKey("abilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    updated_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    ability = db.relationship("Ability", foreign_keys=[ability_id])

    __table_args__ = (
        db.UniqueConstraint("classroom_id", "ability_id", name="uq_class_privilege_setting"),
    )


class PowerGuardStatus:
    ACTIVE = "active"
    USED = "used"
    REPLACED = "replaced"


class PowerGuard(Base):
    """One-use Protect Ally link: the guardian takes the protected character's next HP loss."""

    __tablename__ = "power_guards"

    id = db.Column(db.Integer, primary_key=True)
    guardian_character_id = db.Column(
        db.Integer, db.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    protected_character_id = db.Column(
        db.Integer, db.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False
    )
    ability_id = db.Column(
        db.Integer, db.ForeignKey("abilities.id", ondelete="SET NULL"), nullable=True
    )
    source = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(16), nullable=False, default=PowerGuardStatus.ACTIVE)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    incident_id = db.Column(
        db.Integer, db.ForeignKey("behavior_incidents.id", ondelete="SET NULL"), nullable=True
    )

    guardian = db.relationship("Character", foreign_keys=[guardian_character_id])
    protected = db.relationship("Character", foreign_keys=[protected_character_id])

    __table_args__ = (
        db.Index(
            "idx_power_guard_protected_active", "protected_character_id", "status", "expires_at"
        ),
    )

    def __repr__(self):
        return f"<PowerGuard {self.guardian_character_id}->{self.protected_character_id} {self.status}>"
