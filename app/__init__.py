from flask import Flask
from dotenv import load_dotenv
from app.models import db, init_db  # Use the single db instance from app.models
from flask_login import LoginManager
from flask_migrate import Migrate
import os
import logging
from logging.handlers import RotatingFileHandler
from flask_jwt_extended import JWTManager

from app.models.db_config import get_sqlalchemy_config
from app.models.db_maintenance import check_db_version, start_weekly_integrity_check

# Initialize extensions
login_manager = LoginManager()
migrate = Migrate()

def create_app(config=None):
    load_dotenv()
    app = Flask(__name__, template_folder="templates", static_folder="../static")
    
    # Load database configuration
    app.config.update(get_sqlalchemy_config())
    
    # Additional configuration
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-key-change-in-production')
    app.config['SCHOOL_TIMEZONE'] = os.environ.get('SCHOOL_TIMEZONE', 'Australia/Brisbane')
    app.config['TEACHER_ACCESS_CODE'] = os.environ.get('TEACHER_ACCESS_CODE', 'default-secure-code-for-dev')
    
    # Session and cookie security settings
    app.config['PERMANENT_SESSION_LIFETIME'] = 3600  # 1 hour in seconds
    # Only use secure cookies in production (HTTPS required)
    # In development, set to False to allow HTTP
    app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', 'False').lower() == 'true'
    app.config['SESSION_COOKIE_HTTPONLY'] = True  # Prevent JS access to cookies
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # Mitigate CSRF
    # For production, ensure HTTPS is enforced (see Flask-Talisman or reverse proxy setup)
    
    # Override with passed config if any
    if config:
        app.config.update(config)

    # Require a real secret in production (not when running tests)
    if not app.config.get('TESTING') and os.environ.get('FLASK_ENV', '').lower() == 'production':
        sk = app.config.get('SECRET_KEY')
        if not sk or sk == 'dev-key-change-in-production':
            raise ValueError(
                'SECRET_KEY must be set to a secure value when FLASK_ENV=production.'
            )

    # Remove pool options for in-memory SQLite
    uri = app.config['SQLALCHEMY_DATABASE_URI']
    if uri.startswith('sqlite://'):
        engine_options = app.config.get('SQLALCHEMY_ENGINE_OPTIONS', {})
        engine_options['connect_args'] = {'check_same_thread': False}
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options
    if uri.startswith('sqlite:///:memory:'):
        engine_options = app.config.get('SQLALCHEMY_ENGINE_OPTIONS', {})
        for k in ['pool_size', 'max_overflow', 'pool_timeout']:
            engine_options.pop(k, None)
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options
    
    # Initialize extensions
    # Initialize extensions
    # db.init_app(app) # Moved to init_db
    init_db(app) # Register models and init db
    login_manager.init_app(app)
    migrate.init_app(app, db)
    jwt = JWTManager(app)
    
    # Configure login
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'info'
    
    # Flask-Login user loader
    from app.models.user import User
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))
    
    # Register user lookup loader for JWT
    @jwt.user_lookup_loader
    def user_lookup_callback(_jwt_header, jwt_data):
        identity = jwt_data["sub"]
        return User.query.get(identity)
    
    # Register blueprints
    from app.routes import init_app
    init_app(app)

    # --- DB maintenance: version check (production / non-test only) ---
    if not app.config.get('TESTING') and not app.debug:
        try:
            check_db_version(app)
        except Exception as exc:
            app.logger.warning('DB version check skipped: %s', exc)
    # start_weekly_integrity_check(app)  # optional: enable for long-running prod processes
    # --------------------------------------------------------------

    # Configure logging
    if not app.debug:
        # Production logging: log to file
        if not os.path.exists('logs'):
            os.mkdir('logs')
        file_handler = RotatingFileHandler('logs/legends_of_learning.log', maxBytes=10240000, backupCount=10)
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('Legends of Learning startup')
    else:
        # Development logging: log to console with more detail
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        console_handler.setLevel(logging.DEBUG)
        app.logger.addHandler(console_handler)
        app.logger.setLevel(logging.DEBUG)
    
    # Set logging level for SQLAlchemy to reduce noise
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)

    # Register CLI commands
    from app.commands import seed_db_command, sync_powers_command, sync_equipment_command
    app.cli.add_command(seed_db_command)
    app.cli.add_command(sync_powers_command)
    app.cli.add_command(sync_equipment_command)

    # --- Populate Equipment Table from Hardcoded Data (if empty) ---
    from app.models.equipment_data import EQUIPMENT_DATA
    from app.models.equipment import Equipment
    from sqlalchemy import inspect
    with app.app_context():
        inspector = inspect(db.engine)
        if inspector.has_table(Equipment.__tablename__):
            equipment_columns = {column['name'] for column in inspector.get_columns(Equipment.__tablename__)}
            # Keep app startup safe while Alembic is about to add newer nullable
            # catalogue columns to an existing database. count(Equipment.id)
            # emits only that column, whereas query.count() selects the whole model.
            equipment_count = db.session.query(db.func.count(Equipment.id)).scalar()
            # Do not seed through the ORM until migrations have added every mapped
            # column. This lets `flask db upgrade` initialise an older/empty DB.
            if equipment_count == 0 and 'catalogue_key' in equipment_columns:
                for item in EQUIPMENT_DATA:
                    type_value = item['type'].value if hasattr(item['type'], 'value') else item['type']
                    slot_value = item['slot'].value if hasattr(item['slot'], 'value') else item['slot']
                    eq = Equipment(
                        name=item['name'],
                        description=item['description'],
                        type=type_value,
                        slot=slot_value,
                        cost=item['cost'],
                        level_requirement=item['level_requirement'],
                        health_bonus=item['health_bonus'],
                        power_bonus=item['power_bonus'],
                        defense_bonus=item['defense_bonus'],
                        rarity=item['rarity'],
                        image_url=item['image_url'],
                        class_restriction=item.get('class_restriction'),
                        **({'catalogue_key': item['catalogue_key']} if 'catalogue_key' in equipment_columns else {}),
                    )
                    db.session.add(eq)
                db.session.commit()
    # --------------------------------------------------------------

    # --- Populate default Powers (abilities) if empty ---
    from app.models.ability import Ability
    from app.models.ability_data import seed_default_abilities
    with app.app_context():
        inspector = inspect(db.engine)
        if inspector.has_table(Ability.__tablename__):
            seed_default_abilities(db, Ability)
    # --------------------------------------------------------------

    return app
