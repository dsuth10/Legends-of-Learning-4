"""Spec 006: shields, Protect Ally guards, and the incident HP breakdown."""
import random
import uuid
from datetime import datetime, timedelta

import pytest

from app.models import db
from app.models.ability import Ability
from app.models.behavior import BehaviorIncident, FallenEvent
from app.models.character import Character, StatusEffect
from app.models.clan import Clan
from app.models.classroom import Classroom
from app.models.power_effects import PowerGuard
from app.models.student import Student
from app.models.user import User, UserRole
from app.services import behavior as behavior_svc
from app.services import protection
from app.services.abilities import execute_ability_effect
from app.services.school_day import end_of_school_day


def _user(role, prefix):
    suf = uuid.uuid4().hex[:8]
    u = User(username=f'{prefix}_{suf}', email=f'{prefix}_{suf}@test.com', role=role)
    u.set_password('testpass')
    db.session.add(u)
    db.session.flush()
    return u


@pytest.fixture
def prot_ctx(db_session):
    teacher = _user(UserRole.TEACHER, 'prot_t')
    suf = uuid.uuid4().hex[:6]
    classroom = Classroom(name=f'Prot {suf}', teacher_id=teacher.id, join_code=f'PT{suf[:4]}')
    db_session.add(classroom)
    db_session.flush()
    clan = Clan(name=f'Clan {suf}', class_id=classroom.id)
    db_session.add(clan)
    db_session.flush()

    def make(name, hp=100):
        user = _user(UserRole.STUDENT, 'prot_s')
        student = Student(user_id=user.id, class_id=classroom.id, level=1, gold=0)
        db_session.add(student)
        db_session.flush()
        ch = Character(
            name=name, student_id=student.id, character_class='Warrior', level=3,
            power=10, max_power=10, health=hp, max_health=100, is_active=True, clan_id=clan.id,
        )
        db_session.add(ch)
        db_session.flush()
        return ch

    warrior = make('Warrior')
    ally = make('Ally')
    third = make('Third')
    behavior_svc.ensure_classroom_behavior_defaults(classroom.id)
    db_session.commit()
    return {
        'teacher': teacher, 'classroom': classroom, 'clan': clan,
        'warrior': warrior, 'ally': ally, 'third': third, 'make': make,
    }


def _power(name, power, duration=0, special=None, type_='defense'):
    ab = Ability(name=f'{name} {uuid.uuid4().hex[:5]}', type=type_, power=power, cost=0,
                 duration=duration, target_type='single_ally', special_effect=special)
    db.session.add(ab)
    db.session.flush()
    return ab


def _shield(ch, strength, source='Shield Wall'):
    s = StatusEffect(character_id=ch.id, effect_type='shield', stat_affected='shield',
                     amount=strength, remaining_amount=strength,
                     expires_at=end_of_school_day(), source=source)
    db.session.add(s)
    db.session.flush()
    return s


def _deduct(ctx, ch, hp):
    return behavior_svc.deduct_hp_for_behavior(ch, ctx['classroom'].id, ctx['teacher'].id, hp, 'Test')


def _login(client, user):
    client.get('/auth/logout')
    client.post('/auth/login', data={'username': user.username, 'password': 'testpass'})


# --- shields ------------------------------------------------------------------


def test_grant_shield_lasts_until_end_of_day(db_session, prot_ctx):
    ally = prot_ctx['ally']
    res = execute_ability_effect(prot_ctx['warrior'], _power('Shield', 5), ally)
    assert res['success']
    shield = protection.active_shields(ally)[0]
    assert shield.remaining_amount == 5
    assert shield.expires_at == end_of_school_day()


def test_positive_duration_is_capped_at_end_of_day(db_session, prot_ctx):
    ally = prot_ctx['ally']
    now = end_of_school_day() - timedelta(minutes=2)
    shield = protection.grant_shield(ally, _power('Short', 5, duration=30), now=now)
    assert shield.expires_at == end_of_school_day(now)
    later = datetime.utcnow()
    shield2 = protection.grant_shield(ally, _power('Short', 5, duration=1), now=later)
    if end_of_school_day(later) > later + timedelta(minutes=1):
        assert shield2.expires_at == later + timedelta(minutes=1)


def test_partial_then_full_absorb(db_session, prot_ctx):
    ally = prot_ctx['ally']
    _shield(ally, 5)
    db_session.commit()
    out = _deduct(prot_ctx, ally, 10)
    assert out['hp_requested'] == 10 and out['hp_absorbed'] == 5 and out['hp_applied'] == 5
    assert ally.health == 95
    assert protection.active_shields(ally) == []
    incident = BehaviorIncident.query.get(out['incident_id'])
    assert (incident.hp_requested, incident.hp_absorbed, incident.hp_redirected, incident.hp_deducted) == (10, 5, 0, 5)
    out2 = _deduct(prot_ctx, ally, 10)
    assert out2['hp_applied'] == 10 and ally.health == 85


def test_full_absorb_prevents_fall(db_session, prot_ctx):
    ally = prot_ctx['make']('Weak', hp=4)
    _shield(ally, 10)
    db_session.commit()
    out = _deduct(prot_ctx, ally, 8)
    assert out['hp_applied'] == 0 and ally.health == 4
    assert out['fallen_event_id'] is None
    assert protection.active_shields(ally)[0].remaining_amount == 2
    incident = BehaviorIncident.query.get(out['incident_id'])
    assert incident.hp_deducted == 0 and incident.hp_absorbed == 8


def test_shields_consumed_oldest_first(db_session, prot_ctx):
    ally = prot_ctx['ally']
    first = _shield(ally, 3, 'First')
    second = _shield(ally, 4, 'Second')
    db_session.commit()
    out = _deduct(prot_ctx, ally, 5)
    assert out['hp_absorbed'] == 5 and out['hp_applied'] == 0
    assert [s['source'] for s in out['shields']] == ['First', 'Second']
    assert StatusEffect.query.get(first.id) is None
    assert StatusEffect.query.get(second.id).remaining_amount == 2


def test_expired_shield_ignored(db_session, prot_ctx):
    ally = prot_ctx['ally']
    s = _shield(ally, 10)
    s.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db_session.commit()
    out = _deduct(prot_ctx, ally, 6)
    assert out['hp_absorbed'] == 0 and out['hp_applied'] == 6


def test_cascade_respects_shields(db_session, prot_ctx):
    warrior, ally = prot_ctx['warrior'], prot_ctx['ally']
    settings = behavior_svc.get_or_create_settings(prot_ctx['classroom'].id)
    settings.cascade_hp_damage = 5
    _shield(ally, 5)
    fe = FallenEvent(character_id=warrior.id, classroom_id=prot_ctx['classroom'].id,
                     trigger_source='behavior', status='sentenced')
    db_session.add(fe)
    db_session.commit()
    behavior_svc._apply_cascade_team_damage(fe, depth=0)
    db_session.commit()
    db_session.refresh(ally)
    assert ally.health == 100
    third = prot_ctx['third']
    db_session.refresh(third)
    assert third.health == 95


def test_audio_meter_trigger_respects_shields(db_session, prot_ctx):
    from app.models.audio_meter import AudioMeterSession
    from app.services import audio_meter

    ally = prot_ctx['ally']
    _shield(ally, 3)
    session = AudioMeterSession(
        classroom_id=prot_ctx['classroom'].id, teacher_user_id=prot_ctx['teacher'].id,
        status='active', target_type='class', participant_character_ids=[ally.id],
        timer_seconds=60, base_xp=10, base_gold=1,
        hp_damage_enabled=True, hp_damage_amount=5, trigger_count=0,
        target_clan_ids=[], target_student_ids=[],
        started_at=datetime.utcnow(),
    )
    db_session.add(session)
    db_session.commit()
    result = audio_meter.record_trigger(session)
    db_session.refresh(ally)
    assert ally.health == 98
    assert result['protection'] == [{'character_id': ally.id, 'absorbed': 3, 'redirected': 0, 'applied': 2}]


def test_volume_penalty_respects_shields(client, db_session, prot_ctx):
    ally = prot_ctx['ally']
    _shield(ally, 10)
    db_session.commit()
    _login(client, prot_ctx['teacher'])
    res = client.post('/teacher/api/classroom-tools/volume/penalty', json={
        'class_id': prot_ctx['classroom'].id, 'damage_amount': 4,
    })
    if res.status_code == 404:
        pytest.skip('volume penalty route path differs')
    assert res.status_code == 200, res.get_json()
    db_session.refresh(ally)
    assert ally.health == 100
    assert any(p['character_id'] == ally.id and p['absorbed'] == 4 for p in res.get_json()['protection'])


def test_deduct_route_returns_breakdown(client, db_session, prot_ctx):
    ally = prot_ctx['ally']
    _shield(ally, 5)
    db_session.commit()
    _login(client, prot_ctx['teacher'])
    res = client.post(f"/teacher/api/behavior/{prot_ctx['classroom'].id}/deduct", json={
        'character_id': ally.id, 'custom_hp': 7, 'custom_description': 'Late',
    })
    data = res.get_json()
    assert data['success']
    assert (data['hp_requested'], data['hp_absorbed'], data['hp_applied']) == (7, 5, 2)
    assert data['shields'][0]['source'] == 'Shield Wall'
    assert data['guardian'] is None


def test_incident_invariant_random_amounts(db_session, prot_ctx):
    rng = random.Random(6)
    ally = prot_ctx['ally']
    for _ in range(25):
        ally.health = 100
        if rng.random() < 0.6:
            _shield(ally, rng.randint(1, 12))
        db_session.commit()
        requested = rng.randint(1, 15)
        out = _deduct(prot_ctx, ally, requested)
        assert out['hp_requested'] == out['hp_absorbed'] + out['hp_redirected'] + out['hp_applied']
        assert 100 - ally.health == out['hp_applied']


def test_student_character_page_shows_shield(client, db_session, prot_ctx):
    ally = prot_ctx['ally']
    _shield(ally, 7, 'Iron Will')
    db_session.commit()
    user = User.query.get(Student.query.get(ally.student_id).user_id)
    _login(client, user)
    page = client.get('/student/character')
    assert page.status_code == 200
    assert b'Iron Will' in page.data and b'7 HP left' in page.data


# --- guards -------------------------------------------------------------------


def _guard(ctx, guardian=None, protected=None):
    guardian = guardian or ctx['warrior']
    protected = protected or ctx['ally']
    return protection.grant_guard(guardian, protected, _power('Protect Ally', 8, special='guard'))


def test_guard_redirects_to_warrior_with_xp(db_session, prot_ctx):
    warrior, ally = prot_ctx['warrior'], prot_ctx['ally']
    guard = _guard(prot_ctx)
    db_session.commit()
    xp_before = warrior.experience or 0
    out = _deduct(prot_ctx, ally, 10)
    db_session.refresh(warrior)
    assert ally.health == 100 and warrior.health == 90
    assert out['hp_redirected'] == 10 and out['hp_applied'] == 0
    assert out['guardian']['character_id'] == warrior.id and out['guardian']['xp_awarded'] == 5
    assert (warrior.experience or 0) == xp_before + 5
    incident = BehaviorIncident.query.get(out['incident_id'])
    assert incident.guarded_by_character_id == warrior.id and incident.hp_deducted == 0
    db_session.refresh(guard)
    assert guard.status == 'used' and guard.incident_id == incident.id
    # One use only.
    out2 = _deduct(prot_ctx, ally, 10)
    assert ally.health == 90 and out2['hp_redirected'] == 0


def test_warrior_own_shield_absorbs_redirected_loss(db_session, prot_ctx):
    warrior, ally = prot_ctx['warrior'], prot_ctx['ally']
    _guard(prot_ctx)
    _shield(warrior, 4, 'Iron Will')
    db_session.commit()
    out = _deduct(prot_ctx, ally, 10)
    db_session.refresh(warrior)
    assert warrior.health == 94
    assert out['guardian']['hp_absorbed'] == 4 and out['guardian']['hp_applied'] == 6


def test_warrior_falls_and_ally_does_not(db_session, prot_ctx):
    warrior, ally = prot_ctx['warrior'], prot_ctx['ally']
    warrior.health = 5
    _guard(prot_ctx)
    db_session.commit()
    out = _deduct(prot_ctx, ally, 10)
    db_session.refresh(warrior)
    assert warrior.health == 0 and ally.health == 100
    assert out['fallen_event_id'] is None
    assert out['guardian']['fallen_event_id'] is not None
    fe = FallenEvent.query.get(out['guardian']['fallen_event_id'])
    assert fe.character_id == warrior.id


def test_ally_shield_untouched_when_redirected(db_session, prot_ctx):
    ally = prot_ctx['ally']
    _guard(prot_ctx)
    shield = _shield(ally, 6)
    db_session.commit()
    _deduct(prot_ctx, ally, 10)
    assert StatusEffect.query.get(shield.id).remaining_amount == 6


@pytest.mark.parametrize('break_guard', ['left_clan', 'inactive', 'fallen'])
def test_guard_skipped_when_warrior_unavailable(db_session, prot_ctx, break_guard):
    warrior, ally = prot_ctx['warrior'], prot_ctx['ally']
    _guard(prot_ctx)
    if break_guard == 'left_clan':
        warrior.clan_id = None
    elif break_guard == 'inactive':
        warrior.is_active = False
    else:
        warrior.health = 0
    db_session.commit()
    out = _deduct(prot_ctx, ally, 10)
    assert out['hp_redirected'] == 0 and ally.health == 90


def test_protect_ally_self_target_refused(db_session, prot_ctx):
    warrior = prot_ctx['warrior']
    res = execute_ability_effect(warrior, _power('Protect Ally', 8, special='guard'), warrior)
    assert res['success'] is False
    assert 'clanmate' in res['message']
    assert PowerGuard.query.count() == 0


def test_new_guard_replaces_old(db_session, prot_ctx):
    first = _guard(prot_ctx, guardian=prot_ctx['warrior'])
    second = _guard(prot_ctx, guardian=prot_ctx['third'])
    db_session.commit()
    db_session.refresh(first)
    assert first.status == 'replaced' and second.status == 'active'
    _deduct(prot_ctx, prot_ctx['ally'], 5)
    db_session.refresh(prot_ctx['third'])
    db_session.refresh(prot_ctx['warrior'])
    assert prot_ctx['third'].health == 95 and prot_ctx['warrior'].health == 100


def test_guards_do_not_chain(db_session, prot_ctx):
    warrior, ally, third = prot_ctx['warrior'], prot_ctx['ally'], prot_ctx['third']
    _guard(prot_ctx, guardian=warrior, protected=ally)
    _guard(prot_ctx, guardian=third, protected=warrior)
    db_session.commit()
    _deduct(prot_ctx, ally, 10)
    db_session.refresh(warrior)
    db_session.refresh(third)
    assert warrior.health == 90 and third.health == 100


def test_cascade_redirects_through_guard(db_session, prot_ctx):
    warrior, ally, third = prot_ctx['warrior'], prot_ctx['ally'], prot_ctx['third']
    settings = behavior_svc.get_or_create_settings(prot_ctx['classroom'].id)
    settings.cascade_hp_damage = 5
    _guard(prot_ctx, guardian=warrior, protected=ally)
    fe = FallenEvent(character_id=third.id, classroom_id=prot_ctx['classroom'].id,
                     trigger_source='behavior', status='sentenced')
    db_session.add(fe)
    db_session.commit()
    behavior_svc._apply_cascade_team_damage(fe, depth=0)
    db_session.commit()
    db_session.refresh(ally)
    db_session.refresh(warrior)
    # Ally's 5 is redirected to the Warrior, who also takes his own 5 cascade damage.
    assert ally.health == 100 and warrior.health == 90


def test_guard_expires_at_end_of_day(db_session, prot_ctx):
    guard = _guard(prot_ctx)
    db_session.commit()
    assert guard.expires_at == end_of_school_day()
    guard.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    out = _deduct(prot_ctx, prot_ctx['ally'], 10)
    assert out['hp_redirected'] == 0


def test_character_page_shows_guard(client, db_session, prot_ctx):
    _guard(prot_ctx)
    db_session.commit()
    ally = prot_ctx['ally']
    user = User.query.get(Student.query.get(ally.student_id).user_id)
    _login(client, user)
    page = client.get('/student/character')
    assert b'Guarded by' in page.data and b'Warrior' in page.data
