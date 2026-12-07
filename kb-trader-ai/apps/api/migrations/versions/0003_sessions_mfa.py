from alembic import op
import sqlalchemy as sa

revision = "0003_sessions_mfa"
down_revision = "0002_user_is_admin"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("totp_secret_enc", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("mfa_last_step", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("recovery_hashes", sa.Text(), nullable=True))
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])


def downgrade():
    op.drop_index("ix_sessions_user_id", table_name="sessions")
    op.drop_table("sessions")
    for c in ("recovery_hashes", "mfa_last_step", "totp_secret_enc", "mfa_enabled"):
        op.drop_column("users", c)
