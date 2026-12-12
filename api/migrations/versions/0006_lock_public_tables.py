"""lock public tables from the Supabase REST roles

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12

The web app never reads tables directly; all data goes through FastAPI, which
connects as the table owner (postgres, BYPASSRLS). Supabase still exposes the
public schema over PostgREST with the public anon key, so RLS is enabled with
no policies (deny all) and the anon/authenticated grants are revoked, including
for tables created later. Postgres only; a no-op on SQLite.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLES_EXIST = "exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated')"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        f"""
        do $$ declare r record; begin
          for r in select tablename from pg_tables where schemaname = 'public' loop
            execute format('alter table public.%I enable row level security', r.tablename);
          end loop;
          if {_ROLES_EXIST} then
            revoke all on all tables in schema public from anon, authenticated;
            revoke all on all sequences in schema public from anon, authenticated;
            alter default privileges in schema public revoke all on tables from anon, authenticated;
            alter default privileges in schema public revoke all on sequences from anon, authenticated;
          end if;
        end $$;
        """
    )


def downgrade() -> None:
    # Re-opening the tables to the public anon key is never wanted; downgrade keeps them locked.
    pass
