"""Teacher privilege request queue and per-classroom privilege settings (spec 006)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from flask import abort, jsonify, render_template, request
from flask_login import current_user, login_required
from pydantic import BaseModel, Field, ValidationError

from app.models.classroom import Classroom
from app.models.power_effects import PrivilegeRequest
from app.services import privileges
from app.services.school_day import to_school_local

from .blueprint import teacher_bp, teacher_required


class DenyRequestBody(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=200)


class PrivilegeSettingBody(BaseModel):
    ability_id: int
    enabled: bool


def _classroom_or_404(class_id: int) -> Classroom:
    classroom = Classroom.query.filter_by(id=class_id, teacher_id=current_user.id).first()
    if classroom is None:
        abort(404)
    return classroom


def _error(exc: privileges.PrivilegeError):
    payload = {"success": False, "message": exc.message, "code": exc.code}
    if exc.code in ("REQUEST_NOT_PENDING", "REQUEST_EXPIRED"):
        req_id = request.view_args.get("request_id") if request.view_args else None
        row = PrivilegeRequest.query.get(req_id) if req_id else None
        if row is not None:
            payload["request"] = privileges.serialize_request(row)
    return jsonify(payload), exc.status


def _local_stamp(iso_value):
    if not iso_value:
        return None
    local = to_school_local(datetime.fromisoformat(iso_value))
    return local.strftime("%Y-%m-%d %H:%M") if local else None


def _with_local_times(rows):
    for row in rows:
        row["created_local"] = _local_stamp(row.get("created_at"))
        row["decided_local"] = _local_stamp(row.get("decided_at"))
    return rows


@teacher_bp.route("/privileges", methods=["GET"])
@login_required
@teacher_required
def privileges_page():
    classes = (
        Classroom.query.filter_by(teacher_id=current_user.id, is_active=True)
        .order_by(Classroom.name)
        .all()
    )
    class_id = request.args.get("class_id", type=int)
    selected = None
    if class_id:
        selected = _classroom_or_404(class_id)
        classroom_ids = [selected.id]
    else:
        classroom_ids = [c.id for c in classes]
    queue = privileges.queue_for_classrooms(classroom_ids)
    settings = privileges.list_privilege_settings(selected) if selected else []
    return render_template(
        "teacher/privileges.html",
        classes=classes,
        selected_class=selected,
        pending=_with_local_times(queue["pending"]),
        history=_with_local_times(queue["history"]),
        privilege_settings=settings,
        to_local=to_school_local,
        active_page="privileges",
    )


@teacher_bp.route("/api/privileges/<int:request_id>/approve", methods=["POST"])
@login_required
@teacher_required
def api_privilege_approve(request_id):
    try:
        req = privileges.approve_request(request_id, current_user.id, user_id=current_user.id)
    except privileges.PrivilegeError as exc:
        return _error(exc)
    return jsonify(
        {
            "success": True,
            "request": privileges.serialize_request(req),
            "pending_count": privileges.pending_count_for_teacher(current_user.id),
        }
    )


@teacher_bp.route("/api/privileges/<int:request_id>/deny", methods=["POST"])
@login_required
@teacher_required
def api_privilege_deny(request_id):
    try:
        body = DenyRequestBody.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return jsonify(
            {"success": False, "message": "Reason must be 200 characters or fewer.", "code": "VALIDATION_ERROR"}
        ), 400
    try:
        req = privileges.deny_request(
            request_id, current_user.id, user_id=current_user.id, reason=body.reason
        )
    except privileges.PrivilegeError as exc:
        return _error(exc)
    return jsonify(
        {
            "success": True,
            "request": privileges.serialize_request(req),
            "refunded": req.cost_held,
            "pending_count": privileges.pending_count_for_teacher(current_user.id),
        }
    )


@teacher_bp.route("/api/classes/<int:class_id>/privilege-settings", methods=["GET"])
@login_required
@teacher_required
def api_privilege_settings_get(class_id):
    classroom = _classroom_or_404(class_id)
    return jsonify({"success": True, "data": privileges.list_privilege_settings(classroom)})


@teacher_bp.route("/api/classes/<int:class_id>/privilege-settings", methods=["POST"])
@login_required
@teacher_required
def api_privilege_settings_set(class_id):
    classroom = _classroom_or_404(class_id)
    try:
        body = PrivilegeSettingBody.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return jsonify(
            {"success": False, "message": "ability_id and enabled are required.", "code": "VALIDATION_ERROR"}
        ), 400
    try:
        data = privileges.set_privilege_enabled(classroom, body.ability_id, body.enabled, current_user.id)
    except privileges.PrivilegeError as exc:
        return _error(exc)
    return jsonify({"success": True, "data": data})
