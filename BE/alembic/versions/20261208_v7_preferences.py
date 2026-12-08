"""User preferences for the V7 settings page."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "20261208_v7_preferences"
down_revision = "20261207_v7_notify"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("user_preferences",
        sa.Column("user_id", UUID(as_uuid=False), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("major", sa.String(120)),
        sa.Column("goal", sa.String(120)),
        sa.Column("notify_review_due", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_ingest", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_jobs", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        if_not_exists=True,
    )
    op.execute('ALTER TABLE public."user_preferences" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.drop_table("user_preferences")
