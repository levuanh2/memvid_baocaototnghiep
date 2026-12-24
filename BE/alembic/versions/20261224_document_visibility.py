"""SEC-04 S1: explicit document visibility, private by default.

No policy, grant, route or anonymous feature flag changes. A database default
backfills every pre-existing row and also applies to inserts omitting the field.
The revision is replay-safe for tests that stamp an earlier revision while
retaining the current schema; replay never resets an existing explicit value.
"""
from alembic import op

revision = "20261224_document_visibility"
down_revision = "20261208_v7_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS "
        "visibility VARCHAR(7) NOT NULL DEFAULT 'private'"
    )
    # Re-establish the exact constraint/default on replay, rather than trust a
    # same-named constraint or an earlier partial schema. Transactional DDL:
    # invalid data causes rollback, not silent acceptance or a broadening.
    op.execute("ALTER TABLE documents ALTER COLUMN visibility SET DEFAULT 'private'")
    op.execute("ALTER TABLE documents ALTER COLUMN visibility SET NOT NULL")
    op.execute("ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_visibility")
    op.create_check_constraint(
        "ck_documents_visibility", "documents",
        "visibility IN ('private', 'public')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_documents_visibility", "documents", type_="check")
    op.drop_column("documents", "visibility")
