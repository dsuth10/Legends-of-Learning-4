from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta

from app.models import db
from app.models.character import Character
from app.models.ability import Ability, CharacterAbility
from app.models.audit import AuditLog
from app.routes.teacher.blueprint import student_required
from app.services.abilities import apply_ability_usage_multi
from app.services.powers import resolve_power_targets
from app.services import privileges

bp = Blueprint('student_abilities', __name__, url_prefix='/student/abilities')


def _active_character():
    student = current_user.student_profile
    if not student:
        return None, None
    return student, Character.query.filter_by(student_id=student.id, is_active=True).first()


def _character_payload(character):
    return {
        'id': character.id,
        'name': character.name,
        'health': character.health,
        'max_health': character.max_health,
        'power': character.power,
        'max_power': character.max_power,
        'level': character.level,
        'experience': character.experience,
    }


def _privilege_error(exc):
    return jsonify({'success': False, 'message': exc.message, 'code': exc.code}), exc.status


def _use_privilege(student, character, char_ability, ability, context):
    """Privilege powers create a teacher-approved request instead of resolving instantly."""
    now = datetime.utcnow()
    privileges.expire_stale(now, character_id=character.id)

    if context == 'battle':
        return jsonify({
            'success': False,
            'message': 'Privilege powers cannot be requested during a battle.',
            'code': 'PRIVILEGE_IN_BATTLE',
        }), 400

    if not privileges.is_privilege_enabled(student.class_id, ability.id):
        return jsonify({
            'success': False,
            'message': f"Your teacher hasn't enabled {ability.name} in this class.",
            'code': 'PRIVILEGE_DISABLED',
        }), 400

    if privileges.pending_request_for(character.id, ability.id):
        return jsonify({
            'success': False,
            'message': f'You already have a {ability.name} request waiting for your teacher.',
            'code': 'REQUEST_PENDING',
        }), 409

    if char_ability.last_used_at:
        cooldown = ability.cooldown or 0
        elapsed = (now - char_ability.last_used_at).total_seconds()
        if elapsed < cooldown:
            return jsonify({
                'success': False,
                'message': f'Ability is on cooldown for {int(cooldown - elapsed)} more seconds.',
            }), 400

    if student.class_id is None:
        return jsonify({'success': False, 'message': 'You are not in a classroom.'}), 400

    # Team privileges need a clan, matching resolve_power_targets for all_allies.
    if (ability.target_type or 'self').lower() == 'all_allies' and not character.clan_id:
        return jsonify({'success': False, 'message': 'You must be in a clan to use this team power.'}), 400

    try:
        req = privileges.create_request(
            character, char_ability, ability, student.class_id, user_id=current_user.id, now=now
        )
    except privileges.PrivilegeError as exc:
        return _privilege_error(exc)

    return jsonify({
        'success': True,
        'pending': True,
        'message': f'{ability.name} requested. {req.cost_held} power is on hold until your teacher decides.',
        'request': privileges.serialize_request(req),
        'character': _character_payload(character),
    })


@bp.route('/use', methods=['POST'])
@login_required
@student_required
def use_ability():
    data = request.get_json() or {}
    ability_id = data.get('ability_id')
    target_id = data.get('target_id')
    context = data.get('context', 'general')

    student, character = _active_character()
    if not character:
        return jsonify({'success': False, 'message': 'No active character found.'}), 400

    character.regenerate_power()
    db.session.add(character)
    db.session.commit()

    char_ability = CharacterAbility.query.filter_by(character_id=character.id, ability_id=ability_id).first()
    if not char_ability or not char_ability.is_equipped:
        return jsonify({'success': False, 'message': 'Ability not equipped or not owned.'}), 400

    ability = char_ability.ability

    if ability.is_privilege:
        return _use_privilege(student, character, char_ability, ability, context)

    now = datetime.utcnow()
    if char_ability.last_used_at:
        cooldown = ability.cooldown or 0
        elapsed = (now - char_ability.last_used_at).total_seconds()
        if elapsed < cooldown:
            return jsonify(
                {
                    'success': False,
                    'message': f'Ability is on cooldown for {int(cooldown - elapsed)} more seconds.',
                }
            ), 400

    cost = ability.cost or 0
    if character.power < cost:
        return jsonify(
            {
                'success': False,
                'message': f'Not enough power to use this ability (needs {cost}, you have {character.power}).',
            }
        ), 400

    if target_id is None:
        target_id = character.id

    try:
        targets = resolve_power_targets(character, ability, int(target_id))
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400

    character.power -= cost
    db.session.add(character)
    db.session.flush()

    result = apply_ability_usage_multi(current_user, character, ability, targets, context, commit=True)

    if not result.get('success'):
        character.power += cost
        db.session.add(character)
        db.session.commit()

    return jsonify(result)


@bp.route('/requests', methods=['GET'])
@login_required
@student_required
def list_requests():
    _, character = _active_character()
    if not character:
        return jsonify({'success': False, 'message': 'No active character found.'}), 400
    return jsonify({'success': True, 'data': privileges.list_for_character(character.id)})


@bp.route('/requests/<int:request_id>/cancel', methods=['POST'])
@login_required
@student_required
def cancel_request(request_id):
    _, character = _active_character()
    if not character:
        return jsonify({'success': False, 'message': 'No active character found.'}), 400
    try:
        req = privileges.cancel_request(request_id, character, user_id=current_user.id)
    except privileges.PrivilegeError as exc:
        payload = {'success': False, 'message': exc.message, 'code': exc.code}
        if exc.code == 'REQUEST_NOT_PENDING':
            from app.models.power_effects import PrivilegeRequest

            row = PrivilegeRequest.query.get(request_id)
            if row is not None:
                payload['request'] = privileges.serialize_request(row)
        return jsonify(payload), exc.status
    db.session.refresh(character)
    return jsonify({
        'success': True,
        'message': f'Request cancelled. {req.cost_held} power returned.',
        'request': privileges.serialize_request(req),
        'character': _character_payload(character),
    })
