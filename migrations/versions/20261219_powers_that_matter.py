"""Powers that matter (spec 006): privilege requests, shields, guards, catalogue keys.

After upgrading, run ``flask sync-powers`` so existing default powers receive the
corrected effects and descriptions. The migration only changes schema and keys.
"""
from alembic import op
import sqlalchemy as sa

revision = "20261219_powers_that_matter"
down_revision = "20260923_equipment_catalogue_keys"
branch_labels = None
depends_on = None


def _columns(inspector, table):
    if table not in inspector.get_table_names():
        return set()
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    # --- abilities: stable key + customised flag ---
    ability_cols = _columns(inspector, "abilities")
    if ability_cols:
        with op.batch_alter_table("abilities") as batch:
            if "catalogue_key" not in ability_cols:
                batch.add_column(sa.Column("catalogue_key", sa.String(length=64), nullable=True))
            if "is_customised" not in ability_cols:
                batch.add_column(
                    sa.Column("is_customised", sa.Boolean(), nullable=False, server_default=sa.false())
                )
        op.create_index("ix_abilities_catalogue_key", "abilities", ["catalogue_key"], unique=True)

        from app.models.ability_data import ABILITY_DATA

        rows = bind.execute(
            sa.text(
                "SELECT id, name, class_restriction FROM abilities "
                "WHERE is_default = :t AND catalogue_key IS NULL"
            ),
            {"t": True},
        ).mappings().all()
        by_identity = {(r["name"], r["class_restriction"]): r["id"] for r in rows}
        for item in ABILITY_DATA:
            row_id = by_identity.get((item["name"], item.get("class_restriction")))
            if row_id is not None and item.get("catalogue_key"):
                bind.execute(
                    sa.text("UPDATE abilities SET catalogue_key = :k WHERE id = :id"),
                    {"k": item["catalogue_key"], "id": row_id},
                )

    # --- status_effects: shield remaining strength ---
    if "remaining_amount" not in _columns(inspector, "status_effects"):
        with op.batch_alter_table("status_effects") as batch:
            batch.add_column(sa.Column("remaining_amount", sa.Integer(), nullable=True))
    if "status_effects" in tables:
        op.create_index(
            "idx_status_effects_char_type_exp",
            "status_effects",
            ["character_id", "effect_type", "expires_at"],
        )

    # --- behavior_incidents: protection breakdown ---
    incident_cols = _columns(inspector, "behavior_incidents")
    if incident_cols:
        with op.batch_alter_table("behavior_incidents") as batch:
            for col in ("hp_requested", "hp_absorbed", "hp_redirected"):
                if col not in incident_cols:
                    batch.add_column(
                        sa.Column(col, sa.Integer(), nullable=False, server_default="0")
                    )
            if "guarded_by_character_id" not in incident_cols:
                batch.add_column(sa.Column("guarded_by_character_id", sa.Integer(), nullable=True))
        bind.execute(
            sa.text(
                "UPDATE behavior_incidents SET hp_requested = hp_deducted "
                "WHERE hp_requested = 0 AND hp_deducted > 0"
            )
        )
        op.create_index(
            "ix_behavior_incidents_guarded_by_character_id",
            "behavior_incidents",
            ["guarded_by_character_id"],
        )

    # --- new tables ---
    if "privilege_requests" not in tables:
        op.create_table(
            "privilege_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("character_id", sa.Integer(), sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
            sa.Column("classroom_id", sa.Integer(), sa.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ability_id", sa.Integer(), sa.ForeignKey("abilities.id", ondelete="SET NULL"), nullable=True),
            sa.Column("ability_name", sa.String(length=64), nullable=False),
            sa.Column("ability_description", sa.Text(), nullable=True),
            sa.Column("scope", sa.String(length=16), nullable=False),
            sa.Column("clan_id", sa.Integer(), sa.ForeignKey("clans.id", ondelete="SET NULL"), nullable=True),
            sa.Column("cost_held", sa.Integer(), nullable=False),
            sa.Column("previous_last_used_at", sa.DateTime(), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("decided_at", sa.DateTime(), nullable=True),
            sa.Column("decided_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("denial_reason", sa.String(length=200), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "idx_priv_req_class_status_created",
            "privilege_requests",
            ["classroom_id", "status", "created_at"],
        )
        op.create_index("idx_priv_req_char_status", "privilege_requests", ["character_id", "status"])
        op.create_index(
            "uq_priv_req_pending_char_ability",
            "privilege_requests",
            ["character_id", "ability_id"],
            unique=True,
            sqlite_where=sa.text("status = 'pending'"),
            postgresql_where=sa.text("status = 'pending'"),
        )

    if "classroom_privilege_settings" not in tables:
        op.create_table(
            "classroom_privilege_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("classroom_id", sa.Integer(), sa.ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ability_id", sa.Integer(), sa.ForeignKey("abilities.id", ondelete="CASCADE"), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("classroom_id", "ability_id", name="uq_class_privilege_setting"),
        )
        op.create_index(
            "ix_classroom_privilege_settings_classroom_id", "classroom_privilege_settings", ["classroom_id"]
        )
        op.create_index(
            "ix_classroom_privilege_settings_ability_id", "classroom_privilege_settings", ["ability_id"]
        )

    if "power_guards" not in tables:
        op.create_table(
            "power_guards",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("guardian_character_id", sa.Integer(), sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
            sa.Column("protected_character_id", sa.Integer(), sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ability_id", sa.Integer(), sa.ForeignKey("abilities.id", ondelete="SET NULL"), nullable=True),
            sa.Column("source", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("incident_id", sa.Integer(), sa.ForeignKey("behavior_incidents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_power_guards_guardian_character_id", "power_guards", ["guardian_character_id"])
        op.create_index(
            "idx_power_guard_protected_active",
            "power_guards",
            ["protected_character_id", "status", "expires_at"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    for table in ("power_guards", "classroom_privilege_settings", "privilege_requests"):
        if table in tables:
            op.drop_table(table)

    incident_cols = _columns(inspector, "behavior_incidents")
    if "guarded_by_character_id" in incident_cols:
        op.drop_index("ix_behavior_incidents_guarded_by_character_id", table_name="behavior_incidents")
        with op.batch_alter_table("behavior_incidents") as batch:
            for col in ("guarded_by_character_id", "hp_redirected", "hp_absorbed", "hp_requested"):
                if col in incident_cols:
                    batch.drop_column(col)

    if "status_effects" in tables:
        op.drop_index("idx_status_effects_char_type_exp", table_name="status_effects")
        if "remaining_amount" in _columns(inspector, "status_effects"):
            with op.batch_alter_table("status_effects") as batch:
                batch.drop_column("remaining_amount")

    ability_cols = _columns(inspector, "abilities")
    if "catalogue_key" in ability_cols:
        op.drop_index("ix_abilities_catalogue_key", table_name="abilities")
        with op.batch_alter_table("abilities") as batch:
            batch.drop_column("catalogue_key")
            if "is_customised" in ability_cols:
                batch.drop_column("is_customised")
