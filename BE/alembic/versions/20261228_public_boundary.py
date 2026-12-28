"""SEC-04 S6b durable worker incarnation registry (default off, no role grant)."""
from alembic import op

revision = "20261228_public_boundary"
down_revision = "20261227_public_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS public.public_serving_workers (
      holder UUID PRIMARY KEY,
      supervisor UUID NOT NULL,
      acknowledged_generation BIGINT CHECK (acknowledged_generation >= 0),
      registered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      reaped_at TIMESTAMPTZ
    )""")
    op.execute("ALTER TABLE public.public_serving_workers ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.public_serving_workers FROM PUBLIC")
    op.execute("""
    DO $$ DECLARE role_name TEXT; BEGIN
      FOR role_name IN SELECT rolname FROM pg_roles
      WHERE rolname IN ('studymap_app','studymap_readonly','anon','authenticated','service_role')
      LOOP
        EXECUTE format('REVOKE ALL ON public.public_serving_workers FROM %I', role_name);
      END LOOP;
    END $$""")
    op.execute("ALTER TABLE public.public_generation_leases DROP CONSTRAINT IF EXISTS public_generation_leases_state_check")
    op.execute("ALTER TABLE public.public_generation_leases ADD CONSTRAINT public_generation_leases_state_check "
               "CHECK (state IN ('outstanding','acked','ended','fenced'))")


def downgrade() -> None:
    # A used registry (even entirely reaped) must not be reset into unregistered mode.
    op.execute("""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM public.public_serving_workers)
         OR EXISTS (SELECT 1 FROM public.public_generation_leases WHERE state='fenced')
      THEN RAISE EXCEPTION 'public serving worker history downgrade refused'; END IF;
    END $$""")
    op.execute("ALTER TABLE public.public_generation_leases DROP CONSTRAINT IF EXISTS public_generation_leases_state_check")
    op.execute("ALTER TABLE public.public_generation_leases ADD CONSTRAINT public_generation_leases_state_check "
               "CHECK (state IN ('outstanding','acked','ended'))")
    op.drop_table("public_serving_workers")
