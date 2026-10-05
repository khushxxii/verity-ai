"""Full-text matching that can use its index.

The planner evaluates a row-level security policy before any operator that is not marked
leakproof, and `@@` is not. Under the policy, the GIN index on `chunks.search_vector` is therefore
never used, and each search reads every passage of the organisation. This function runs as the
owner of the table, whom the policy does not apply to, and makes the same tenant check itself. It
takes the tenant from the same transaction setting, never from an argument.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION match_chunks(query tsquery, model text)
        RETURNS TABLE (chunk_id uuid, score real)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        ROWS 1000
        AS $$
            -- 1 dampens the advantage of long passages.
            SELECT id, ts_rank_cd(search_vector, query, 1)
            FROM public.chunks
            WHERE search_vector @@ query
              AND embedding_model = model
              AND organisation_id
                  = NULLIF(current_setting('app.current_organisation', true), '')::uuid
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION match_chunks(tsquery, text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION match_chunks(tsquery, text) TO verity_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION match_chunks(tsquery, text)")
