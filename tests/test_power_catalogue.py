"""Spec 006: catalogue keys, corrected effects, sync, and icon resolution."""
import uuid
from datetime import datetime, timedelta

import pytest

from app.models import db
from app.models.ability import Ability, CharacterAbility
from app.models.character import Character, StatusEffect
from app.models.clan import Clan
from app.models.classroom import Classroom
from app.models.power_effects import PowerGuard, PrivilegeRequest
from app.models.student import Student
from app.models.user import User, UserRole
from app.services import power_catalogue
from app.services.abilities import execute_ability_effect
from app.services.power_catalogue import catalogue_key_for, icon_url_for, sync_default_powers


def _catalogue():
    from app.models.ability_data import ABILITY_DATA

    return ABILITY_DATA


def _user(role, prefix):
    suf = uuid.uuid4().hex[:8]
    u = User(username=f'{prefix}_{suf}', email=f'{prefix}_{suf}@test.com', role=role)
    u.set_password('testpass')
    db.session.add(u)
    db.session.flush()
    return u


def _seed_pre_feature(db_session):
    """Rows as an old database holds them: no keys, old types/descriptions."""
    rows = {}
    for item in _catalogue():
        row = Ability(
            name=item['name'], type=item['type'], description='Old description.',
            level_requirement=item['level_requirement'], power=item['power'], cost=item['cost'],
            cooldown=item.get('cooldown', 0), duration=5, tier=item['tier'],
            class_restriction=item.get('class_restriction'), target_type=item.get('target_type', 'self'),
            pp_cost=item.get('pp_cost', 1), is_default=True, special_effect=item.get('special_effect'),
        )
        if item['name'] == 'Unbreakable':
            row.type = 'buff'
        if item['name'] == 'Protect Ally':
            row.special_effect = None
        db_session.add(row)
        rows[item['name']] = row
    db_session.flush()
    return rows


# --- keys ---------------------------------------------------------------------


def test_catalogue_keys_for_all_33():
    items = _catalogue()
    assert len(items) == 33
    keys = [i['catalogue_key'] for i in items]
    assert len(set(keys)) == 33
    for item in items:
        assert item['catalogue_key'] == catalogue_key_for(item['name'], item.get('class_restriction'))
    assert 'universal_teachers_pet' in keys
    assert 'druid_natures_touch' in keys
    assert 'druid_natures_blessing' in keys


# --- sync ---------------------------------------------------------------------


def test_sync_keys_and_corrects_pre_feature_rows(db_session):
    rows = _seed_pre_feature(db_session)
    teacher = _user(UserRole.TEACHER, 'cat_t')
    suf = uuid.uuid4().hex[:6]
    classroom = Classroom(name=f'C {suf}', teacher_id=teacher.id, join_code=f'CT{suf[:4]}')
    db_session.add(classroom)
    db_session.flush()
    user = _user(UserRole.STUDENT, 'cat_s')
    student = Student(user_id=user.id, class_id=classroom.id, level=1, gold=0)
    db_session.add(student)
    db_session.flush()
    ch = Character(name='Cat', student_id=student.id, character_class='Warrior', health=50,
                   max_health=100, power=5, max_power=10, is_active=True)
    db_session.add(ch)
    db_session.flush()
    learned = CharacterAbility(character_id=ch.id, ability_id=rows['Shield Wall'].id)
    db_session.add(learned)
    db_session.commit()
    ids_before = {name: r.id for name, r in rows.items()}

    report = sync_default_powers(db, Ability)
    assert report['keyed'] == 33 and report['updated'] == 33 and report['inserted'] == 0

    by_name = {i['name']: i for i in _catalogue()}
    for name, row_id in ids_before.items():
        row = Ability.query.get(row_id)
        item = by_name[name]
        assert row.catalogue_key == item['catalogue_key']
        assert row.description == item['description']
        assert row.type == item['type']
        assert row.duration == item['duration']
        assert (row.special_effect or None) == (item.get('special_effect') or None)
    assert CharacterAbility.query.filter_by(character_id=ch.id, ability_id=ids_before['Shield Wall']).first()

    again = sync_default_powers(db, Ability)
    assert again['keyed'] == 0 and again['updated'] == 0 and again['inserted'] == 0
    assert again['unchanged'] == 33


def test_sync_skips_customised_and_never_changes_frozen_fields(db_session):
    rows = _seed_pre_feature(db_session)
    custom = rows['Music Pass']
    custom.is_customised = True
    custom.description = 'Teacher wording.'
    shield = rows['Shield Wall']
    shield.level_requirement = 2
    shield.name = 'Shield Wall'
    db_session.commit()

    report = sync_default_powers(db, Ability)
    assert report['skipped_customised'] == ['Music Pass']
    db_session.refresh(custom)
    db_session.refresh(shield)
    assert custom.description == 'Teacher wording.'
    assert custom.catalogue_key == 'universal_music_pass'
    assert shield.level_requirement == 2  # frozen field untouched


def test_sync_inserts_missing_default(db_session):
    rows = _seed_pre_feature(db_session)
    CharacterAbility.query.filter_by(ability_id=rows['Late Pass'].id).delete()
    db_session.delete(rows['Late Pass'])
    db_session.commit()
    report = sync_default_powers(db, Ability)
    assert report['inserted'] == 1
    row = Ability.query.filter_by(name='Late Pass').first()
    assert row.catalogue_key == 'universal_late_pass'
    pet = Ability.query.filter_by(name="Teacher's Pet").first()
    assert pet.prerequisite_id == row.id


def test_sync_powers_command_reports(app, db_session):
    _seed_pre_feature(db_session)
    db_session.commit()
    result = app.test_cli_runner().invoke(args=['sync-powers'])
    assert 'keyed 33, updated 33, inserted 0' in result.output
    result2 = app.test_cli_runner().invoke(args=['sync-powers'])
    assert 'updated 0' in result2.output and 'unchanged 33' in result2.output


# --- icons --------------------------------------------------------------------


def test_icon_url_when_file_exists(app, db_session, monkeypatch):
    power_catalogue.clear_icon_cache()
    row = Ability(name='Icon Test', type='heal', is_default=True, catalogue_key='druid_minor_heal')
    custom = Ability(name='No Key', type='heal', is_default=False)
    db_session.add_all([row, custom])
    db_session.commit()
    with app.test_request_context('/'):
        monkeypatch.setattr(power_catalogue.os.path, 'isfile', lambda p: p.endswith('druid_minor_heal.png'))
        assert icon_url_for(row) == '/static/images/powers/druid_minor_heal.png'
        assert icon_url_for(custom) is None
        power_catalogue.clear_icon_cache()
        monkeypatch.setattr(power_catalogue.os.path, 'isfile', lambda p: False)
        assert icon_url_for(row) is None
    power_catalogue.clear_icon_cache()


# --- 33-power outcome audit (SC-001) ------------------------------------------


@pytest.fixture
def audit_ctx(db_session):
    teacher = _user(UserRole.TEACHER, 'aud_t')
    suf = uuid.uuid4().hex[:6]
    classroom = Classroom(name=f'A {suf}', teacher_id=teacher.id, join_code=f'AU{suf[:4]}')
    db_session.add(classroom)
    db_session.flush()
    clan = Clan(name=f'Clan {suf}', class_id=classroom.id)
    db_session.add(clan)
    db_session.flush()

    def make(name, cls):
        user = _user(UserRole.STUDENT, 'aud_s')
        student = Student(user_id=user.id, class_id=classroom.id, level=1, gold=0)
        db_session.add(student)
        db_session.flush()
        ch = Character(name=name, student_id=student.id, character_class=cls, level=20,
                       health=50, max_health=100, power=5, max_power=30, is_active=True, clan_id=clan.id)
        db_session.add(ch)
        db_session.flush()
        return ch

    caster = make('Caster', 'Warrior')
    ally = make('Ally', 'Druid')
    db_session.commit()
    return {'classroom': classroom, 'caster': caster, 'ally': ally}


def _kind(item):
    if item['type'] == 'utility' and not item.get('special_effect'):
        return 'privilege'
    if item.get('special_effect') == 'guard':
        return 'guard'
    if item['type'] == 'defense':
        return 'shield'
    if item['type'] == 'buff':
        return 'focus'
    if item['type'] == 'heal':
        return 'heal'
    return 'special'


@pytest.mark.parametrize('item', _catalogue(), ids=[i['name'] for i in _catalogue()])
def test_every_default_power_matches_its_description(db_session, audit_ctx, item):
    caster, ally = audit_ctx['caster'], audit_ctx['ally']
    row = Ability(
        name=item['name'], type=item['type'], description=item['description'],
        level_requirement=item['level_requirement'], power=item['power'], cost=item['cost'],
        duration=item['duration'], tier=item['tier'], class_restriction=item.get('class_restriction'),
        target_type=item['target_type'], is_default=True, special_effect=item.get('special_effect'),
        catalogue_key=item['catalogue_key'],
    )
    db_session.add(row)
    db_session.flush()
    kind = _kind(item)
    targets = [ally] if item['target_type'] != 'self' else [caster]
    if item['target_type'] == 'all_allies':
        targets = [caster, ally]

    if kind == 'privilege':
        assert row.is_privilege
        assert 'teacher must approve' in item['description'].lower()
        return

    power_before = {t.id: t.power for t in targets}
    health_before = {t.id: t.health for t in targets}
    for target in targets:
        if item.get('special_effect') == 'revive':
            target.health = 0
        if item.get('special_effect') == 'cheat_death':
            pytest.skip('Cheat Death needs a fallen event; covered by behavior tests')
        res = execute_ability_effect(caster, row, target)
        assert res['success'], res['message']

    if kind == 'shield':
        for target in targets:
            shield = StatusEffect.query.filter_by(character_id=target.id, effect_type='shield').first()
            assert shield is not None and shield.remaining_amount == item['power']
            assert str(item['power']) in item['description']
    elif kind == 'guard':
        assert PowerGuard.query.filter_by(protected_character_id=ally.id, status='active').count() == 1
    elif kind == 'focus':
        for target in targets:
            assert target.power == min(target.max_power, power_before[target.id] + item['power'])
    elif kind == 'heal':
        for target in targets:
            if item.get('special_effect') == 'revive':
                assert target.health == 1
            elif item.get('special_effect') == 'full_heal':
                assert target.health == target.max_health
            else:
                assert target.health == min(target.max_health, health_before[target.id] + item['power'])
    elif kind == 'special':
        assert ally.power == ally.max_power  # Fountain of Mana
    db_session.rollback()


# --- corrected effects (US5) --------------------------------------------------


def test_focus_grants_capped_power_and_fails_when_full(db_session, audit_ctx):
    ally = audit_ctx['ally']
    spark = Ability(name='Focus', type='buff', power=8, duration=5)
    db_session.add(spark)
    db_session.flush()
    res = execute_ability_effect(audit_ctx['caster'], spark, ally)
    assert res['success'] and ally.power == 13
    ally.power = ally.max_power
    res = execute_ability_effect(audit_ctx['caster'], spark, ally)
    assert res['success'] is False and 'full power' in res['message']
    assert StatusEffect.query.filter_by(character_id=ally.id).count() == 0


def test_heal_refuses_fallen_target_and_group_heal_skips(db_session, audit_ctx):
    caster, ally = audit_ctx['caster'], audit_ctx['ally']
    ally.health = 0
    heal = Ability(name='Heal', type='heal', power=10)
    full = Ability(name='Full', type='heal', power=0, special_effect='full_heal')
    db_session.add_all([heal, full])
    db_session.flush()
    res = execute_ability_effect(caster, heal, ally)
    assert res['success'] is False and 'only Revive' in res['message']
    assert ally.health == 0
    res = execute_ability_effect(caster, full, ally)
    assert res['success'] is False and ally.health == 0
    res = execute_ability_effect(caster, full, caster)
    assert res['success'] and caster.health == caster.max_health


def test_use_route_refunds_failed_focus(client, db_session, audit_ctx):
    caster, ally = audit_ctx['caster'], audit_ctx['ally']
    ally.power = ally.max_power
    focus = Ability(name=f'Focus {uuid.uuid4().hex[:4]}', type='buff', power=5, cost=2, target_type='single_ally')
    db_session.add(focus)
    db_session.flush()
    db_session.add(CharacterAbility(character_id=caster.id, ability_id=focus.id, is_equipped=True))
    db_session.commit()
    user = User.query.get(Student.query.get(caster.student_id).user_id)
    client.post('/auth/login', data={'username': user.username, 'password': 'testpass'})
    before = caster.power
    res = client.post('/student/abilities/use', json={'ability_id': focus.id, 'target_id': ally.id})
    assert res.get_json()['success'] is False
    db_session.refresh(caster)
    assert caster.power == before
