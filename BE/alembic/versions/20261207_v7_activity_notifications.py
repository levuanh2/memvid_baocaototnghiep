"""Review spacing and user notifications for V7."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "20261207_v7_notify"
down_revision = "20261119_review_item_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Tests may create the current ORM schema, stamp an older revision, then upgrade.
    # Production upgrades also need to tolerate an interrupted/reapplied migration.
    op.execute("ALTER TABLE review_plan_items ADD COLUMN IF NOT EXISTS due_at TIMESTAMPTZ")
    op.execute("ALTER TABLE review_plan_items ADD COLUMN IF NOT EXISTS last_reviewed_at TIMESTAMPTZ")
    op.execute("ALTER TABLE review_plan_items ADD COLUMN IF NOT EXISTS spacing_step INTEGER NOT NULL DEFAULT 0")
    op.execute("""UPDATE review_plan_items SET due_at = created_at +
        CASE status WHEN 'critical_gap' THEN INTERVAL '0 day'
                    WHEN 'review_needed' THEN INTERVAL '1 day'
                    ELSE INTERVAL '3 days' END
        WHERE archived_at IS NULL AND due_at IS NULL""")
    op.create_index("ix_review_items_due_active", "review_plan_items", ["due_at"],
                    postgresql_where=sa.text("archived_at IS NULL"), if_not_exists=True)
    op.create_table("review_actions",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=False), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("review_item_id", UUID(as_uuid=False), sa.ForeignKey("review_plan_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("spacing_step", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_review_actions_user_key"),
        if_not_exists=True,
    )
    op.create_index("ix_review_actions_item", "review_actions", ["review_item_id"],
                    if_not_exists=True)
    op.execute('ALTER TABLE public."review_actions" ENABLE ROW LEVEL SECURITY')
    op.create_table("notifications",
        sa.Column("id", UUID(as_uuid=False), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=False), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.Text(), nullable=False),
        sa.Column("event_key", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", "event_key", name="uq_notifications_user_event"),
        if_not_exists=True,
    )
    op.create_index("ix_notifications_user_read", "notifications", ["user_id", "read_at"],
                    if_not_exists=True)
    op.execute('ALTER TABLE public."notifications" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.drop_index("ix_notifications_user_read", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_review_actions_item", table_name="review_actions")
    op.drop_table("review_actions")
    op.drop_index("ix_review_items_due_active", table_name="review_plan_items")
    op.drop_column("review_plan_items", "spacing_step")
    op.drop_column("review_plan_items", "last_reviewed_at")
    op.drop_column("review_plan_items", "due_at")
