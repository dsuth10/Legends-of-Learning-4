"""Spec 006: school day, privilege requests, refunds, and per-classroom settings."""
import uuid
from datetime import datetime, timedelta

import pytest

from app.models import db
from app.models.ability import Ability, CharacterAbility
from app.models.audit import AuditLog, EventType
from app.models.character import Character
from app.models.classroom import Classroom
from app.models.power_effects import PrivilegeRequest
from app.models.student import Student
from app.models.user import User, UserRole
from app.services import privileges
from app.services.school_day import end_of_school_day


def _user(role, prefix):
    suf = uuid.uuid4().hex[:8]
    u = User(username=f'{prefix}_{suf}', email=f'{prefix}_{suf}@test.com', role=role)
    u.set_password('testpass')
    db.session.add(u)
    db.session.flush()
    return u


def _student_in(classroom, name='Priv'):
    user = _user(UserRole.STUDENT, 'priv_s')
    student = Student(user_id=user.id, class_id=classroom.id, level=1, gold=0)
    db.session.add(student)
    db.session.flush()
    ch = Character(
        name=name, student_id=student.id, character_class='Warrior', level=3,
        power=10, max_power=10, health=100, max_health=100, is_active=True,
    )
    db.session.add(ch)
    db.session.flush()
    return user, student, ch


@pytest.fixture
def priv_ctx(db_session):
    teacher = _user(UserRole.TEACHER, 'priv_t')
    suf = uuid.uuid4().hex[:6]
    classroom = Classroom(name=f'Priv {suf}', teacher_id=teacher.id, join_code=f'PV{suf[:4]}')
    db.session.add(classroom)
    db.session.flush()
    user, student, ch = _student_in(classroom)
    for item_name in ('Seat Swap', 'Snack Time', 'Quick Rest'):
        _default(item_name)
    music = _default('Music Pass')
    ca = CharacterAbility(character_id=ch.id, ability_id=music.id, is_equipped=True)
    db.session.add(ca)
    db.session.commit()
    return {
        'teacher': teacher, 'classroom': classroom, 'user': user, 'student': student,
        'character': ch, 'music': music, 'ca': ca,
    }


def _default(name):
    """Default power by name, created from ABILITY_DATA (tests truncate seed rows)."""
    row = Ability.query.filter_by(name=name, is_default=True).first()
    if row is not None:
        return row
    from app.models.ability_data import ABILITY_DATA

    item = next(i for i in ABILITY_DATA if i['name'] == name)
    row = Ability(
        name=item['name'], type=item['type'], description=item.get('description'),
        level_requirement=item['level_requirement'], power=item['power'], cost=item['cost'],
        cooldown=item.get('cooldown', 0), duration=item.get('duration', 1), tier=item['tier'],
        class_restriction=item.get('class_restriction'), target_type=item.get('target_type', 'self'),
        pp_cost=item.get('pp_cost', 1), is_default=True, special_effect=item.get('special_effect'),
        catalogue_key=item.get('catalogue_key'),
    )
    db.session.add(row)
    db.session.flush()
    return row


def _login(client, user):
    client.get('/auth/logout')
    return client.post('/auth/login', data={'username': user.username, 'password': 'testpass'})


def _use(client, ability_id, context='powers'):
    return client.post(
        '/student/abilities/use',
        json={'ability_id': ability_id, 'target_id': None, 'context': context},
    )


# --- school day ---------------------------------------------------------------


def test_end_of_school_day_brisbane(app):
    with app.app_context():
        app.config['SCHOOL_TIMEZONE'] = 'Australia/Brisbane'
        # 09:00 Brisbane on 19 Dec = 23:00 UTC on 18 Dec; day ends 14:00 UTC on 19 Dec.
        assert end_of_school_day(datetime(2026, 12, 18, 23, 0)) == datetime(2026, 12, 19, 14, 0)
        # 23:59 Brisbane = 13:59 UTC; still ends at 14:00 UTC the same UTC day.
        assert end_of_school_day(datetime(2026, 12, 19, 13, 59)) == datetime(2026, 12, 19, 14, 0)
        # Exactly local midnight rolls to the following midnight.
        assert end_of_school_day(datetime(2026, 12, 19, 14, 0)) == datetime(2026, 12, 20, 14, 0)


def test_end_of_school_day_configured_zone(app):
    with app.app_context():
        app.config['SCHOOL_TIMEZONE'] = 'UTC'
        assert end_of_school_day(datetime(2026, 12, 19, 10, 0)) == datetime(2026, 12, 20, 0, 0)
        app.config['SCHOOL_TIMEZONE'] = 'Not/AZone'
        assert end_of_school_day(datetime(2026, 12, 18, 23, 0)) == datetime(2026, 12, 19, 14, 0)


# --- service lifecycle --------------------------------------------------------


def test_request_holds_cost_and_snapshots(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    before = ch.power
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    assert ch.power == before - music.cost
    assert ca.last_used_at is not None
    assert req.status == 'pending'
    assert req.ability_name == 'Music Pass'
    assert req.expires_at == end_of_school_day(req.created_at) or req.expires_at > datetime.utcnow()
    log = AuditLog.query.filter_by(event_type=EventType.PRIVILEGE_REQUEST.value).first()
    assert log is not None and log.event_data['request_id'] == req.id


def test_approve_keeps_cost(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    held = ch.power
    privileges.approve_request(req.id, priv_ctx['teacher'].id, user_id=priv_ctx['teacher'].id)
    db_session.refresh(ch)
    assert ch.power == held
    assert PrivilegeRequest.query.get(req.id).status == 'approved'
    with pytest.raises(privileges.PrivilegeError) as exc:
        privileges.deny_request(req.id, priv_ctx['teacher'].id, user_id=priv_ctx['teacher'].id)
    assert exc.value.status == 409


def test_deny_refunds_capped_and_restores_cooldown(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    earlier = datetime.utcnow() - timedelta(hours=2)
    ca.last_used_at = earlier
    db_session.commit()
    start = ch.power
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    # Power regenerates while pending; refund must not exceed max.
    ch.power = ch.max_power - 1
    db_session.commit()
    privileges.deny_request(req.id, priv_ctx['teacher'].id, user_id=priv_ctx['teacher'].id, reason=' Later ')
    db_session.refresh(ch)
    db_session.refresh(ca)
    row = PrivilegeRequest.query.get(req.id)
    assert row.status == 'denied' and row.denial_reason == 'Later'
    assert ch.power == ch.max_power
    assert ca.last_used_at == earlier
    assert start == 10


def test_cancel_and_expire_refund(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    start = ch.power
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    privileges.cancel_request(req.id, ch, user_id=priv_ctx['user'].id)
    db_session.refresh(ch)
    assert ch.power == start
    assert PrivilegeRequest.query.get(req.id).status == 'cancelled'

    req2 = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    assert ch.power == start - music.cost
    future = req2.expires_at + timedelta(minutes=1)
    assert privileges.expire_stale(future, character_id=ch.id) == 1
    db_session.refresh(ch)
    assert ch.power == start
    assert PrivilegeRequest.query.get(req2.id).status == 'expired'
    assert privileges.expire_stale(future, character_id=ch.id) == 0


def test_decision_after_expiry_expires_instead(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    start = ch.power
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    with pytest.raises(privileges.PrivilegeError) as exc:
        privileges.approve_request(
            req.id, priv_ctx['teacher'].id, user_id=priv_ctx['teacher'].id,
            now=req.expires_at + timedelta(seconds=1),
        )
    assert exc.value.code == 'REQUEST_EXPIRED'
    db_session.refresh(ch)
    assert ch.power == start
    assert PrivilegeRequest.query.get(req.id).status == 'expired'


def test_other_teacher_cannot_decide(db_session, priv_ctx):
    ch, ca, music = priv_ctx['character'], priv_ctx['ca'], priv_ctx['music']
    req = privileges.create_request(ch, ca, music, priv_ctx['classroom'].id)
    other = _user(UserRole.TEACHER, 'priv_other')
    db_session.commit()
    with pytest.raises(privileges.PrivilegeError) as exc:
        privileges.approve_request(req.id, other.id, user_id=other.id)
    assert exc.value.status == 404


def test_snapshot_survives_power_delete(db_session, priv_ctx):
    teacher = priv_ctx['teacher']
    custom = Ability(
        name=f'Custom Priv {uuid.uuid4().hex[:5]}', type='utility', cost=2,
        target_type='self', is_default=False, created_by_teacher_id=teacher.id,
    )
    db_session.add(custom)
    db_session.flush()
    ch = priv_ctx['character']
    ca = CharacterAbility(character_id=ch.id, ability_id=custom.id, is_equipped=True)
    db_session.add(ca)
    db_session.commit()
    req = privileges.create_request(ch, ca, custom, priv_ctx['classroom'].id)
    name = custom.name
    CharacterAbility.query.filter_by(ability_id=custom.id).delete()
    db_session.delete(custom)
    db_session.commit()
    row = PrivilegeRequest.query.get(req.id)
    # SQLite FK enforcement is off in tests; the snapshot must survive regardless.
    assert row.ability_name == name and row.ability_description == custom.description
    privileges.approve_request(req.id, teacher.id, user_id=teacher.id)
    assert PrivilegeRequest.query.get(req.id).status == 'approved'


def test_clan_privilege_creates_one_clan_request(client, db_session, priv_ctx):
    from app.models.clan import Clan

    ch = priv_ctx['character']
    clan = Clan(name=f'Clan {uuid.uuid4().hex[:5]}', class_id=priv_ctx['classroom'].id)
    db_session.add(clan)
    db_session.flush()
    ch.clan_id = clan.id
    frontal = _default('Frontal Assault')
    db_session.add(CharacterAbility(character_id=ch.id, ability_id=frontal.id, is_equipped=True))
    db_session.commit()
    _login(client, priv_ctx['user'])
    res = _use(client, frontal.id)
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body['pending'] is True
    assert body['request']['scope'] == 'clan'
    assert PrivilegeRequest.query.filter_by(character_id=ch.id).count() == 1


# --- HTTP ---------------------------------------------------------------------


def test_use_privilege_creates_pending_and_duplicate_409(client, db_session, priv_ctx):
    ch, music = priv_ctx['character'], priv_ctx['music']
    _login(client, priv_ctx['user'])
    res = _use(client, music.id)
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] and data['pending']
    db_session.refresh(ch)
    assert ch.power == 10 - music.cost
    dup = _use(client, music.id)
    assert dup.status_code == 409
    assert dup.get_json()['code'] == 'REQUEST_PENDING'
    db_session.refresh(ch)
    assert ch.power == 10 - music.cost


def test_privilege_in_battle_rejected(client, db_session, priv_ctx):
    _login(client, priv_ctx['user'])
    res = _use(client, priv_ctx['music'].id, context='battle')
    assert res.status_code == 400
    assert res.get_json()['code'] == 'PRIVILEGE_IN_BATTLE'


def test_student_requests_list_and_cancel(client, db_session, priv_ctx):
    ch, music = priv_ctx['character'], priv_ctx['music']
    _login(client, priv_ctx['user'])
    req_id = _use(client, music.id).get_json()['request']['id']
    listing = client.get('/student/abilities/requests').get_json()
    assert [r['id'] for r in listing['data']['pending']] == [req_id]

    _, _, other_ch = _student_in(priv_ctx['classroom'], name='Other')
    other_user = User.query.get(Student.query.get(other_ch.student_id).user_id)
    db_session.commit()
    _login(client, other_user)
    assert client.post(f'/student/abilities/requests/{req_id}/cancel').status_code == 404

    _login(client, priv_ctx['user'])
    res = client.post(f'/student/abilities/requests/{req_id}/cancel')
    assert res.status_code == 200
    db_session.refresh(ch)
    assert ch.power == 10
    again = client.post(f'/student/abilities/requests/{req_id}/cancel')
    assert again.status_code == 409


def test_teacher_queue_badge_approve_deny(client, db_session, priv_ctx):
    ch, music = priv_ctx['character'], priv_ctx['music']
    _login(client, priv_ctx['user'])
    req_id = _use(client, music.id).get_json()['request']['id']

    _login(client, priv_ctx['teacher'])
    page = client.get('/teacher/privileges')
    assert page.status_code == 200
    assert b'Music Pass' in page.data
    powers_page = client.get('/teacher/powers')
    assert b'data-privilege-badge' in powers_page.data

    bad = client.post(f'/teacher/api/privileges/{req_id}/deny', json={'reason': 'x' * 201})
    assert bad.status_code == 400

    other = _user(UserRole.TEACHER, 'priv_t2')
    db_session.commit()
    _login(client, other)
    assert client.post(f'/teacher/api/privileges/{req_id}/approve').status_code == 404

    _login(client, priv_ctx['teacher'])
    ok = client.post(f'/teacher/api/privileges/{req_id}/deny', json={'reason': 'Not today'})
    assert ok.status_code == 200
    assert ok.get_json()['refunded'] == music.cost
    again = client.post(f'/teacher/api/privileges/{req_id}/approve')
    assert again.status_code == 409
    db_session.refresh(ch)
    assert ch.power == 10

    _login(client, priv_ctx['user'])
    recent = client.get('/student/abilities/requests').get_json()['data']['recent']
    assert recent[0]['status'] == 'denied' and recent[0]['denial_reason'] == 'Not today'


def test_teacher_page_expires_stale(client, db_session, priv_ctx):
    ch, music = priv_ctx['character'], priv_ctx['music']
    _login(client, priv_ctx['user'])
    req_id = _use(client, music.id).get_json()['request']['id']
    row = PrivilegeRequest.query.get(req_id)
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db_session.commit()
    _login(client, priv_ctx['teacher'])
    client.get('/teacher/privileges')
    assert PrivilegeRequest.query.get(req_id).status == 'expired'
    db_session.refresh(ch)
    assert ch.power == 10


def test_student_powers_page_shows_pending(client, db_session, priv_ctx):
    _login(client, priv_ctx['user'])
    _use(client, priv_ctx['music'].id)
    page = client.get('/student/powers')
    assert page.status_code == 200
    assert b'Waiting for teacher' in page.data
    assert b'My requests' in page.data


# --- settings (US2) -----------------------------------------------------------


def test_settings_default_enabled_and_disable(client, db_session, priv_ctx):
    classroom, music, ch = priv_ctx['classroom'], priv_ctx['music'], priv_ctx['character']
    _login(client, priv_ctx['teacher'])
    listing = client.get(f'/teacher/api/classes/{classroom.id}/privilege-settings').get_json()['data']
    assert listing and all(item['enabled'] for item in listing)
    assert any(item['name'] == 'Music Pass' for item in listing)

    res = client.post(
        f'/teacher/api/classes/{classroom.id}/privilege-settings',
        json={'ability_id': music.id, 'enabled': False},
    )
    assert res.status_code == 200

    _login(client, priv_ctx['user'])
    use = _use(client, music.id)
    assert use.status_code == 400
    assert use.get_json()['code'] == 'PRIVILEGE_DISABLED'
    db_session.refresh(ch)
    db_session.refresh(priv_ctx['ca'])
    assert ch.power == 10
    assert priv_ctx['ca'].last_used_at is None
    page = client.get('/student/powers')
    assert b'Unavailable in this class' in page.data


def test_disable_is_per_classroom_and_keeps_pending(client, db_session, priv_ctx):
    classroom, music = priv_ctx['classroom'], priv_ctx['music']
    _login(client, priv_ctx['user'])
    req_id = _use(client, music.id).get_json()['request']['id']

    teacher = priv_ctx['teacher']
    suf = uuid.uuid4().hex[:6]
    other_class = Classroom(name=f'Other {suf}', teacher_id=teacher.id, join_code=f'OT{suf[:4]}')
    db_session.add(other_class)
    db_session.flush()
    other_user, _, other_ch = _student_in(other_class, name='Elsewhere')
    db_session.add(CharacterAbility(character_id=other_ch.id, ability_id=music.id, is_equipped=True))
    db_session.commit()

    _login(client, teacher)
    client.post(
        f'/teacher/api/classes/{classroom.id}/privilege-settings',
        json={'ability_id': music.id, 'enabled': False},
    )
    # Existing pending request is still decidable.
    assert client.post(f'/teacher/api/privileges/{req_id}/approve').status_code == 200

    _login(client, other_user)
    assert _use(client, music.id).status_code == 200


def test_settings_reject_non_privilege_and_other_teacher(client, db_session, priv_ctx):
    classroom = priv_ctx['classroom']
    heal = _default('Minor Heal')
    _default('Cheat Death')
    _login(client, priv_ctx['teacher'])
    res = client.post(
        f'/teacher/api/classes/{classroom.id}/privilege-settings',
        json={'ability_id': heal.id, 'enabled': False},
    )
    assert res.status_code == 400
    assert res.get_json()['code'] == 'NOT_A_PRIVILEGE'

    other = _user(UserRole.TEACHER, 'priv_t3')
    db_session.commit()
    _login(client, other)
    assert client.get(f'/teacher/api/classes/{classroom.id}/privilege-settings').status_code == 404


def test_settings_include_own_custom_privilege_only(client, db_session, priv_ctx):
    teacher = priv_ctx['teacher']
    mine = Ability(name=f'Mine {uuid.uuid4().hex[:5]}', type='utility', cost=1, is_default=False,
                   created_by_teacher_id=teacher.id)
    stranger = _user(UserRole.TEACHER, 'priv_t4')
    theirs = Ability(name=f'Theirs {uuid.uuid4().hex[:5]}', type='utility', cost=1, is_default=False,
                     created_by_teacher_id=stranger.id)
    db_session.add_all([mine, theirs])
    db_session.commit()
    _login(client, teacher)
    names = {i['name'] for i in client.get(
        f"/teacher/api/classes/{priv_ctx['classroom'].id}/privilege-settings").get_json()['data']}
    assert mine.name in names
    assert theirs.name not in names
    assert 'Cheat Death' not in names  # special-effect utility is not a privilege
