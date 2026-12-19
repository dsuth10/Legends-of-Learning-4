from flask import Blueprint, abort
from flask_login import current_user
from functools import wraps
from app.models.user import UserRole

teacher_bp = Blueprint('teacher', __name__, url_prefix='/teacher')

def teacher_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != UserRole.TEACHER:
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

def student_required(f):
    """
    Decorator to restrict access to students only.
    Usage: @login_required @student_required above a view function.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != UserRole.STUDENT:
            abort(403)
        return f(*args, **kwargs)
    return decorated_function 

@teacher_bp.app_context_processor
def _inject_pending_privilege_count():
    """Pending privilege requests for the signed-in teacher (nav badge)."""
    try:
        from app.models.user import UserRole

        if current_user.is_authenticated and current_user.role == UserRole.TEACHER:
            from app.services import privileges

            return {"pending_privilege_count": privileges.pending_count_for_teacher(current_user.id)}
    except Exception:  # pragma: no cover - never break page rendering for a badge
        pass
    return {"pending_privilege_count": 0}
