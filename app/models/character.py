from datetime import datetime, timedelta, timezone
import re
from typing import List, Optional
from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pydantic import BaseModel, Field

from app.models import db
from app.models.base import Base

DEFAULT_PORTRAIT_URL = "/static/avatars/default.svg"

class Character(Base):
    """Character model representing a student's game avatar."""
    
    __tablename__ = 'characters'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    level = db.Column(db.Integer, default=1, nullable=False)
    experience = db.Column(db.Integer, default=0, nullable=False)
    health = db.Column(db.Integer, default=100, nullable=False)
    max_health = db.Column(db.Integer, default=100, nullable=False)
    power = db.Column(db.Integer, default=10, nullable=False)
    defense = db.Column(db.Integer, default=10, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    character_class = db.Column(db.String(32), nullable=False, default='Adventurer')
    gold = db.Column(db.Integer, default=0, nullable=False)
    # Spendable power resource (activation cost); max_power is regen cap and grows on level-up
    max_power = db.Column(db.Integer, default=10, nullable=False)
    power_points = db.Column(db.Integer, default=0, nullable=False)  # PP to learn new powers
    last_power_regen = db.Column(DateTime, nullable=True)
    
    # New fields for character creation customization
    gender = db.Column(db.String(16), nullable=True)
    avatar_url = db.Column(db.String(256), nullable=True)
    
    # Foreign Keys
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False)
    clan_id = db.Column(db.Integer, db.ForeignKey('clans.id', ondelete='SET NULL'), nullable=True)
    
    # Relationships
    student = db.relationship('Student', backref=db.backref('characters', lazy='dynamic', cascade='all, delete-orphan'))
    clan = db.relationship('Clan', foreign_keys=[clan_id], backref=db.backref('members', lazy='dynamic', foreign_keys='Character.clan_id'))
    purchases = db.relationship(
        'ShopPurchase', back_populates='character', cascade='all, delete-orphan'
    )
    abilities = db.relationship('CharacterAbility', back_populates='character', lazy='dynamic')
    
    __table_args__ = (
        db.Index('idx_character_student', 'student_id'),  # For looking up student's characters
        db.Index('idx_character_clan', 'clan_id'),  # For clan member lookups
    )
    
    def __init__(self, name, student_id, **kwargs):
        super().__init__(**kwargs)
        self.name = name
        self.student_id = student_id
    
    def gain_experience(self, amount):
        """Add experience points and handle level ups."""
        self.experience += amount
        # Simple level up formula: level = experience // 1000
        new_level = (self.experience // 1000) + 1
        if new_level > self.level:
            self.level_up(new_level)
    
    def level_up(self, new_level):
        """Handle the level up process."""
        levels_gained = new_level - self.level
        self.level = new_level
        # Increase stats with each level
        self.max_health += 10 * levels_gained
        self.health = self.max_health  # Heal to full on level up
        self.max_power += 2 * levels_gained
        self.power = min(self.max_power, self.power + 2 * levels_gained)
        self.defense += 2 * levels_gained
        self.power_points += levels_gained  # 1 PP per level gained
        self.save()

    def regenerate_power(self, now=None):
        """Passive regen: +1 power per full hour, up to max_power. Does not commit."""
        if now is None:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
        if self.last_power_regen is None:
            self.last_power_regen = now
            return self
        delta = now - self.last_power_regen
        hours = int(delta.total_seconds() // 3600)
        if hours <= 0:
            return self
        self.power = min(self.max_power, self.power + hours)
        self.last_power_regen = self.last_power_regen + timedelta(hours=hours)
        return self
    
    def heal(self, amount):
        """Heal the character by the specified amount."""
        self.health = min(self.health + amount, self.max_health)
        self.save()
    
    def take_damage(self, amount):
        """Apply damage to the character."""
        self.health = max(0, self.health - amount)
        self.save()
        return self.health > 0  # Return True if still alive
    
    def join_clan(self, clan):
        """Join a clan if not already in one."""
        if self.clan_id:
            raise ValueError("Character is already in a clan")
        self.clan = clan
        self.save()
    
    def leave_clan(self):
        """Leave the current clan."""
        self.clan = None
        self.save()
    
    def __repr__(self):
        return f'<Character {self.name} ({self.character_class}) (Level {self.level})>'

    @property
    def learned_abilities(self):
        """Alias for abilities relationship."""
        return self.abilities
    
    @property
    def portrait_level(self):
        """Returns the portrait level tier (1, 2, or 3) based on character level."""
        if self.level <= 10:
            return 1
        elif self.level <= 20:
            return 2
        else:
            return 3
    
    @property
    def portrait_url(self):
        """Resolve the selected class portrait at the character's current level."""
        char_class = (self.character_class or "").strip().lower()
        if char_class not in {"warrior", "sorcerer", "druid"}:
            return DEFAULT_PORTRAIT_URL

        appearance_gender = None
        option = 1
        stored_url = (self.avatar_url or "").strip()
        full_portrait = re.fullmatch(
            r"/static/images/characters/(?P<class>warrior|sorcerer|druid)/"
            r"(?P<gender>male|female)/level[123]/(?P<option>[123])_"
            r"(?P=class)_(?P=gender)_level[123]\.png",
            stored_url,
        )
        if full_portrait and full_portrait.group("class") == char_class:
            appearance_gender = full_portrait.group("gender")
            option = int(full_portrait.group("option"))
        else:
            # Older creation forms stored compact class_m/class_f avatar URLs.
            legacy_avatar = re.fullmatch(
                r"/static/avatars/(warrior|sorcerer|druid)_([mf])\.png",
                stored_url,
            )
            if legacy_avatar:
                appearance_gender = "male" if legacy_avatar.group(2) == "m" else "female"
            elif (self.gender or "").strip().lower() in {"male", "female"}:
                appearance_gender = self.gender.strip().lower()

        # "Other" is an identity choice, not a request to substitute male art.
        # A selected appearance is stored in avatar_url; otherwise use the neutral fallback.
        if appearance_gender is None:
            return DEFAULT_PORTRAIT_URL

        level_tier = self.portrait_level
        return (
            f"/static/images/characters/{char_class}/{appearance_gender}/level{level_tier}/"
            f"{option}_{char_class}_{appearance_gender}_level{level_tier}.png"
        )

    @staticmethod
    def portrait_selection_url(character_class, appearance_gender, option):
        """Return a canonical level-one URL to persist an appearance selection."""
        char_class = (character_class or "").strip().lower()
        appearance_gender = (appearance_gender or "").strip().lower()
        try:
            option = int(option)
        except (TypeError, ValueError):
            return None
        if char_class not in {"warrior", "sorcerer", "druid"}:
            return None
        if appearance_gender not in {"male", "female"} or option not in {1, 2, 3}:
            return None
        return (
            f"/static/images/characters/{char_class}/{appearance_gender}/level1/"
            f"{option}_{char_class}_{appearance_gender}_level1.png"
        )

    @classmethod
    def normalise_portrait_selection(
        cls, character_class, identity_gender, avatar_url=None,
        appearance_gender=None, option=None,
    ):
        """Validate new choices and translate older compact avatar values."""
        selected_url = cls.portrait_selection_url(
            character_class, appearance_gender, option
        )
        if selected_url:
            return selected_url

        stored_url = (avatar_url or "").strip()
        full_portrait = re.fullmatch(
            r"/static/images/characters/(?P<class>warrior|sorcerer|druid)/"
            r"(?P<gender>male|female)/level[123]/(?P<option>[123])_"
            r"(?P=class)_(?P=gender)_level[123]\.png",
            stored_url,
        )
        char_class = (character_class or "").strip().lower()
        if full_portrait and full_portrait.group("class") == char_class:
            return cls.portrait_selection_url(
                char_class, full_portrait.group("gender"), full_portrait.group("option")
            )

        compact = re.fullmatch(
            r"/static/avatars/(warrior|sorcerer|druid)_([mf])\.png",
            stored_url,
        )
        if compact:
            selected_gender = "male" if compact.group(2) == "m" else "female"
            return cls.portrait_selection_url(char_class, selected_gender, 1)

        if (identity_gender or "").strip().lower() in {"male", "female"}:
            return cls.portrait_selection_url(char_class, identity_gender, 1)
        return None
    
    @property
    def background_url(self):
        """Returns the backdrop image path based on character level.
        
        Format: /static/images/Backgrounds/Core Level Backgrounds/Level {n}.png
        """
        level_tier = self.portrait_level
        return f'/static/images/Backgrounds/Core Level Backgrounds/Level {level_tier}.png'

    # Helper properties for equipped items
    # Note: These are for UI display only. Stat calculations use ALL equipped items from all slots.
    @property
    def equipped_weapon(self):
        """Get the first equipped weapon (for UI display). Returns None if no weapon is equipped."""
        from app.models.equipment import Inventory, Equipment
        return Inventory.query.join(Equipment).filter(
            Inventory.character_id == self.id,
            Inventory.is_equipped == True,
            Equipment.type == 'weapon'
        ).first()

    @property
    def equipped_armor(self):
        """Get the first equipped armor (for UI display). Returns None if no armor is equipped."""
        from app.models.equipment import Inventory, Equipment
        return Inventory.query.join(Equipment).filter(
            Inventory.character_id == self.id,
            Inventory.is_equipped == True,
            Equipment.type == 'armor'
        ).first()

    @property
    def equipped_accessory(self):
        """Get the first equipped accessory (for UI display). Returns None if no accessory is equipped."""
        from app.models.equipment import Inventory, Equipment
        return Inventory.query.join(Equipment).filter(
            Inventory.character_id == self.id,
            Inventory.is_equipped == True,
            Equipment.type == 'accessory'
        ).first()

    @property
    def total_health(self):
        bonus = 0
        # Sum bonuses from ALL equipped items (all slots: MAIN_HAND, OFF_HAND, HEAD, CHEST, LEGS, FEET, NECK, RING)
        for item in self.inventory_items.filter_by(is_equipped=True):
            if item and item.equipment and hasattr(item.equipment, 'health_bonus'):
                bonus += item.equipment.health_bonus
        # Add active status effects
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        effect_bonus = sum(
            effect.amount for effect in self.status_effects.filter(
                StatusEffect.stat_affected == 'health',
                StatusEffect.expires_at > now
            )
        )
        return self.health + bonus + effect_bonus

    @property
    def total_power(self):
        bonus = 0
        # Sum bonuses from ALL equipped items (all slots: MAIN_HAND, OFF_HAND, HEAD, CHEST, LEGS, FEET, NECK, RING)
        for item in self.inventory_items.filter_by(is_equipped=True):
            if item and item.equipment and hasattr(item.equipment, 'power_bonus'):
                bonus += item.equipment.power_bonus
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        effect_bonus = sum(
            effect.amount for effect in self.status_effects.filter(
                StatusEffect.stat_affected == 'power',
                StatusEffect.expires_at > now
            )
        )
        return self.power + bonus + effect_bonus

    @property
    def total_defense(self):
        bonus = 0
        # Sum bonuses from ALL equipped items (all slots: MAIN_HAND, OFF_HAND, HEAD, CHEST, LEGS, FEET, NECK, RING)
        for item in self.inventory_items.filter_by(is_equipped=True):
            if item and item.equipment and hasattr(item.equipment, 'defense_bonus'):
                bonus += item.equipment.defense_bonus
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        effect_bonus = sum(
            effect.amount for effect in self.status_effects.filter(
                StatusEffect.stat_affected == 'defense',
                StatusEffect.expires_at > now
            )
        )
        return self.defense + bonus + effect_bonus

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "level": self.level,
            "avatar_url": self.avatar_url,
            "character_class": self.character_class,
            "is_active": self.is_active,
        }

# Pydantic models for validation
class CharacterBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    level: int = Field(default=1, ge=1)
    experience: int = Field(default=0, ge=0)
    health: int = Field(default=100, ge=0)
    max_health: int = Field(default=100, ge=0)
    power: int = Field(default=10, ge=0)
    defense: int = Field(default=10, ge=0)
    is_active: bool = Field(default=True)

class CharacterCreate(CharacterBase):
    pass

class CharacterUpdate(CharacterBase):
    pass

class CharacterRead(CharacterBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class StatusEffect(Base):
    __tablename__ = 'status_effects'
    id = db.Column(db.Integer, primary_key=True)
    character_id = db.Column(db.Integer, db.ForeignKey('characters.id', ondelete='CASCADE'), nullable=False)
    effect_type = db.Column(db.String(32), nullable=False)  # e.g., 'buff', 'debuff', 'protect'
    stat_affected = db.Column(db.String(32), nullable=False)  # e.g., 'defense', 'power', 'health'
    amount = db.Column(db.Integer, nullable=False)
    expires_at = db.Column(DateTime, nullable=False)
    source = db.Column(db.String(64), nullable=True)  # Ability or character name
    # Shields (effect_type='shield'): HP the shield can still absorb; None for other effects
    remaining_amount = db.Column(db.Integer, nullable=True)

    character = db.relationship('Character', back_populates='status_effects')

    __table_args__ = (
        db.Index('idx_status_effects_char_type_exp', 'character_id', 'effect_type', 'expires_at'),
    )

    def is_active(self):
        return self.expires_at > datetime.now(timezone.utc).replace(tzinfo=None)

    def to_dict(self):
        return {
            'effect_type': self.effect_type,
            'stat_affected': self.stat_affected,
            'amount': self.amount,
            'expires_at': self.expires_at.isoformat(),
            'source': self.source
        }

Character.status_effects = db.relationship('StatusEffect', back_populates='character', lazy='dynamic', cascade='all, delete-orphan')
