"""SEC-04 S6b default-off trusted publication ledger; no public route or role grant."""
from alembic import op

revision = "20261227_public_publication"
down_revision = "20261224_public_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS ck_documents_visibility")
    op.execute("ALTER TABLE public.documents ALTER COLUMN visibility TYPE VARCHAR(11)")
    op.create_check_constraint("ck_documents_visibility", "documents",
                               "visibility IN ('private', 'public', 'withdrawing')")
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS ck_documents_public_revision")
    op.create_check_constraint("ck_documents_public_revision", "documents",
                               "visibility = 'private' OR visibility_revision IS NOT NULL")
    # Existing S1/S2 has no trusted public publisher. Do not silently bless
    # historical manual visibility changes with a new authoritative manifest.
    op.execute("""
    CREATE TABLE IF NOT EXISTS public.public_projection_manifests (
      generation BIGINT PRIMARY KEY CHECK (generation >= 0),
      manifest_sha256 VARCHAR(64) NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
      manifest JSONB NOT NULL,
      operation VARCHAR(16) NOT NULL CHECK (operation IN ('publish','withdraw_start','withdraw_finish')),
      document_id UUID NOT NULL,
      actor_role TEXT NOT NULL DEFAULT current_user,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("""
    CREATE TABLE IF NOT EXISTS public.public_generation_leases (
      unit_id UUID NOT NULL,
      grant_id UUID NOT NULL,
      document_id UUID NOT NULL,
      generation BIGINT NOT NULL REFERENCES public.public_projection_manifests(generation),
      visibility_revision BIGINT NOT NULL CHECK (visibility_revision >= 0),
      holder UUID NOT NULL,
      state VARCHAR(12) NOT NULL DEFAULT 'outstanding' CHECK (state IN ('outstanding','acked','ended')),
      granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      closed_at TIMESTAMPTZ,
      CHECK ((state='outstanding') = (closed_at IS NULL)),
      PRIMARY KEY (unit_id,document_id)
    )""")
    op.execute("ALTER TABLE public.public_generation_leases ADD COLUMN IF NOT EXISTS grant_id UUID")
    op.execute("ALTER TABLE public.public_generation_leases ALTER COLUMN grant_id SET NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_public_generation_leases_outstanding "
               "ON public.public_generation_leases(document_id) WHERE state='outstanding'")
    for name in ("public_projection_manifests", "public_generation_leases"):
        op.execute(f"ALTER TABLE public.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{name} FROM PUBLIC")
    op.execute("""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM public.documents WHERE visibility <> 'private')
         AND NOT EXISTS (
           SELECT 1 FROM public.public_catalog_generation g
           JOIN public.public_projection_manifests m ON m.generation=g.generation
           WHERE g.singleton=1
         )
      THEN RAISE EXCEPTION 'existing public projection lacks trusted manifest'; END IF;
    END $$""")
    # Published source identity/content cannot be changed through ordinary
    # upload/reprocess/delete paths. Withdraw first; private rows are unchanged.
    op.execute("""
    CREATE OR REPLACE FUNCTION public.sec04_freeze_public_document()
    RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
      IF OLD.visibility IN ('public','withdrawing') THEN
        IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'withdraw public document first'; END IF;
        IF ROW(NEW.id,NEW.user_id,NEW.title,NEW.file_type,NEW.file_path,NEW.status,
               NEW.metadata_json,NEW.file_size,NEW.page_count,NEW.char_count,NEW.chunk_count)
           IS DISTINCT FROM
           ROW(OLD.id,OLD.user_id,OLD.title,OLD.file_type,OLD.file_path,OLD.status,
               OLD.metadata_json,OLD.file_size,OLD.page_count,OLD.char_count,OLD.chunk_count)
        THEN RAISE EXCEPTION 'withdraw public document before content changes'; END IF;
      END IF;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
      RETURN NEW;
    END $$""")
    op.execute("""
    CREATE OR REPLACE FUNCTION public.sec04_freeze_public_chunk()
    RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    DECLARE source UUID; dest UUID; v TEXT;
    BEGIN
      IF TG_OP <> 'INSERT' THEN source := OLD.document_id; END IF;
      IF TG_OP <> 'DELETE' THEN dest := NEW.document_id; END IF;
      -- Same document row lock that the publisher obtains exclusively;
      -- every private chunk mutation also participates in publication ordering.
      -- KEY SHARE avoids unnecessarily conflicting with ordinary non-key
      -- document updates; the publisher takes FOR UPDATE, which conflicts.
      FOR v IN SELECT visibility FROM public.documents
               WHERE id=source OR id=dest ORDER BY id FOR KEY SHARE
      LOOP
        IF v <> 'private' THEN RAISE EXCEPTION 'withdraw public document before chunk changes'; END IF;
      END LOOP;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
      RETURN NEW;
    END $$""")
    for function in ("sec04_freeze_public_document", "sec04_freeze_public_chunk"):
        op.execute(f"REVOKE ALL ON FUNCTION public.{function}() FROM PUBLIC")
    # Supabase may grant existing/default rights on new public objects. Restrict
    # these two ledgers and trigger functions even before the normal role step.
    op.execute("""
    DO $$ DECLARE role_name TEXT; BEGIN
      FOR role_name IN SELECT rolname FROM pg_roles
                       WHERE rolname IN ('studymap_app','anon','authenticated','service_role')
      LOOP
        EXECUTE format('REVOKE ALL ON public.public_projection_manifests, public.public_generation_leases FROM %I', role_name);
        EXECUTE format('REVOKE ALL ON FUNCTION public.sec04_freeze_public_document(), public.sec04_freeze_public_chunk() FROM %I', role_name);
      END LOOP;
    END $$""")
    op.execute("DROP TRIGGER IF EXISTS sec04_freeze_document ON public.documents")
    op.execute("CREATE TRIGGER sec04_freeze_document BEFORE UPDATE OR DELETE ON public.documents "
               "FOR EACH ROW EXECUTE FUNCTION public.sec04_freeze_public_document()")
    op.execute("DROP TRIGGER IF EXISTS sec04_freeze_chunk ON public.document_chunks")
    op.execute("CREATE TRIGGER sec04_freeze_chunk BEFORE INSERT OR UPDATE OR DELETE ON public.document_chunks "
               "FOR EACH ROW EXECUTE FUNCTION public.sec04_freeze_public_chunk()")


def downgrade() -> None:
    # Never reset a used generation or discard unresolved publication claims.
    op.execute("""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM public.public_projection_manifests)
        OR EXISTS (SELECT 1 FROM public.public_generation_leases)
        OR EXISTS (SELECT 1 FROM public.documents WHERE visibility <> 'private')
        OR EXISTS (SELECT 1 FROM public.public_catalog_generation WHERE generation <> 0)
      THEN RAISE EXCEPTION 'publication ledger downgrade refused'; END IF;
    END $$""")
    op.execute("DROP TRIGGER sec04_freeze_chunk ON public.document_chunks")
    op.execute("DROP TRIGGER sec04_freeze_document ON public.documents")
    op.execute("DROP FUNCTION public.sec04_freeze_public_chunk()")
    op.execute("DROP FUNCTION public.sec04_freeze_public_document()")
    op.drop_table("public_generation_leases")
    op.drop_table("public_projection_manifests")
    op.drop_constraint("ck_documents_visibility", "documents", type_="check")
    op.execute("ALTER TABLE public.documents ALTER COLUMN visibility TYPE VARCHAR(7)")
    op.create_check_constraint("ck_documents_visibility", "documents", "visibility IN ('private','public')")
    op.drop_constraint("ck_documents_public_revision", "documents", type_="check")
    op.create_check_constraint("ck_documents_public_revision", "documents",
                               "visibility <> 'public' OR visibility_revision IS NOT NULL")
