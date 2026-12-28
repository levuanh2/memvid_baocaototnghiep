"""SEC-04 S2: unassigned document revision and read-only catalog generation.

No operator publication/withdrawal writer or runtime anonymous reader.
Existing documents remain private with NULL revision. Historical test stamp
replay preserves assigned values and the existing singleton generation.
"""
from alembic import op

revision = "20261224_public_catalog"
down_revision = "20261224_document_visibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS visibility_revision BIGINT")
    op.execute("ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_public_revision")
    op.create_check_constraint("ck_documents_public_revision", "documents",
                               "visibility <> 'public' OR visibility_revision IS NOT NULL")
    op.execute(
        "CREATE TABLE IF NOT EXISTS public_catalog_generation ("
        "singleton INTEGER PRIMARY KEY CONSTRAINT ck_public_catalog_singleton CHECK (singleton = 1), "
        "generation BIGINT NOT NULL CONSTRAINT ck_public_catalog_generation_nonnegative CHECK (generation >= 0))"
    )
    op.execute("ALTER TABLE public_catalog_generation ENABLE ROW LEVEL SECURITY")
    op.execute("INSERT INTO public_catalog_generation(singleton,generation) VALUES (1,0) "
               "ON CONFLICT (singleton) DO NOTHING")


def downgrade() -> None:
    # Disposable schema roundtrip only; no production publication recovery promise.
    op.drop_table("public_catalog_generation")
    op.drop_constraint("ck_documents_public_revision", "documents", type_="check")
    op.drop_column("documents", "visibility_revision")
