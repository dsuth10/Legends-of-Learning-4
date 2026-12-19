from flask_sqlalchemy import SQLAlchemy

from app.models.base import Base  # <-- Re-export Base
from .db_config import db
from app.models.achievement_badge import AchievementBadge
from app.models.clan_progress import ClanProgressHistory
# from app.models.item import Item  # Remove legacy Item model import

__all__ = [
    'db',
    'Base',
]

def init_db(app):
    db.init_app(app)
    
    # Import models here to ensure they are registered with SQLAlchemy
    from app.models.base import Base
    from app.models.user import User, UserRole
    from app.models.classroom import Classroom, class_students
    from app.models.character import Character
    from app.models.clan import Clan
    from app.models.equipment import Equipment, EquipmentType, EquipmentSlot, Inventory
    from app.models.ability import Ability, AbilityType, CharacterAbility
    from app.models.student import Student
    from app.models.teacher import Teacher
    from app.models.assist_log import AssistLog
    from app.models.education import QuestionSet, Question
    from app.models.battle import Monster, Battle
    from app.models.shop_config import ShopItemOverride
    from app.models.quest import Quest, QuestLog, Reward, Consequence
    from app.models.shop import ShopPurchase
    from app.models.audit import AuditLog
    from app.models.classroom_tool import ClassroomToolConfig
    from app.models.audio_meter import AudioMeterSession, AudioMeterSessionStatus
    from app.models.behavior import (
        ClassroomBehaviorSettings,
        BehaviorInfraction,
        CursedDieFace,
        BehaviorIncident,
        FallenEvent,
        FallenStatus,
        FallenTriggerSource,
    )
    from app.models.power_effects import (
        PrivilegeRequest,
        ClassroomPrivilegeSetting,
        PowerGuard,
    )
    from app.models.adventure import (
        Adventure,
        AdventureNode,
        AdventureEdge,
        NodeReward,
        NodeConsequence,
    )
    from app.models.adventure_progress import (
        AdventureAssignment,
        CharacterAdventureProgress,
        CharacterNodeProgress,
    )
    # AchievementBadge, ClanProgressHistory imported at module level
    # from app.models.clan_progress import ClanProgressHistory  # Already imported at top level
    
    # Create tables
    # with app.app_context():
    #     db.create_all()

