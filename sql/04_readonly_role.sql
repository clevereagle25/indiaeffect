-- MANUAL ADMINISTRATOR TEMPLATE ONLY. Never an apply_schema.py migration.
-- Review docs/deployment.md first. Run with psql ON_ERROR_STOP enabled against
-- the application database as an administrator with CREATEROLE/grant authority.
-- This creates a NEW role, deliberately failing if the name is already in use.
-- No credentials belong here. Set the password interactively with \password
-- after successful COMMIT, then use this role only in Streamlit Cloud secrets.
\set ON_ERROR_STOP on
SELECT current_database() AS dashboard_database \gset

BEGIN;
CREATE ROLE indiaeffect_dashboard
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

GRANT CONNECT ON DATABASE :"dashboard_database" TO indiaeffect_dashboard;
GRANT USAGE ON SCHEMA public TO indiaeffect_dashboard;
GRANT SELECT ON TABLE
    public.vw_latest_kpis,
    public.vw_cpi_analytics,
    public.vw_gdp_analytics,
    public.vw_monetary_monthly,
    public.vw_pipeline_health,
    public.vw_cpi_components,
    public.vw_iip_analytics,
    public.vw_state_gsdp_analytics
TO indiaeffect_dashboard;

-- Defense in depth, not a substitute for object permissions: session defaults
-- can be changed by a client. The actual protection is the exact GRANT list.
ALTER ROLE indiaeffect_dashboard SET default_transaction_read_only = on;
ALTER ROLE indiaeffect_dashboard SET search_path = pg_catalog, public;

-- PUBLIC privileges are additive and apply even to NOINHERIT roles. Refuse to
-- commit if inherited access defeats the intended application-object boundary.
-- An administrator must review/remediate broad PUBLIC grants separately; this
-- template does not revoke shared privileges or change other applications.
DO $audit$
DECLARE
    allowed_views CONSTANT text[] := ARRAY[
        'vw_latest_kpis', 'vw_cpi_analytics', 'vw_gdp_analytics',
        'vw_monetary_monthly', 'vw_pipeline_health',
        'vw_cpi_components', 'vw_iip_analytics', 'vw_state_gsdp_analytics'
    ];
BEGIN
    IF has_database_privilege('indiaeffect_dashboard', current_database(), 'CREATE,TEMPORARY') THEN
        RAISE EXCEPTION 'Dashboard role inherits database CREATE/TEMPORARY. Review PUBLIC grants; no changes committed.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_namespace n
        WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
          AND has_schema_privilege('indiaeffect_dashboard', n.oid, 'CREATE')
    ) THEN
        RAISE EXCEPTION 'Dashboard role inherits schema CREATE. Review PUBLIC grants; no changes committed.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND (
              has_table_privilege('indiaeffect_dashboard', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
              OR has_any_column_privilege('indiaeffect_dashboard', c.oid, 'INSERT,UPDATE,REFERENCES')
              OR (
                  NOT (n.nspname = 'public' AND c.relkind = 'v' AND c.relname = ANY(allowed_views))
                  AND (has_table_privilege('indiaeffect_dashboard', c.oid, 'SELECT')
                       OR has_any_column_privilege('indiaeffect_dashboard', c.oid, 'SELECT'))
              )
          )
    ) THEN
        RAISE EXCEPTION 'Dashboard role can access other application relations or write columns. Review PUBLIC grants; no changes committed.';
    END IF;
    -- MAINTAIN exists from PostgreSQL 17; do not request an unknown privilege
    -- on the supported older servers. It is not part of a SELECT-only role.
    IF current_setting('server_version_num')::integer >= 170000 THEN
        IF EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
              AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
              AND has_table_privilege('indiaeffect_dashboard', c.oid, 'MAINTAIN')
        ) THEN
            RAISE EXCEPTION 'Dashboard role inherits MAINTAIN. Review PUBLIC grants; no changes committed.';
        END IF;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
          AND c.relkind = 'S'
          AND has_sequence_privilege('indiaeffect_dashboard', c.oid, 'SELECT,USAGE,UPDATE')
    ) THEN
        RAISE EXCEPTION 'Dashboard role inherits sequence access. Review PUBLIC grants; no changes committed.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
          AND p.prosecdef
          AND has_function_privilege('indiaeffect_dashboard', p.oid, 'EXECUTE')
    ) THEN
        RAISE EXCEPTION 'Dashboard role inherits SECURITY DEFINER function execution. Review PUBLIC grants; no changes committed.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = ANY(allowed_views)
          AND 'security_invoker=true' = ANY(COALESCE(c.reloptions, ARRAY[]::text[]))
    ) THEN
        RAISE EXCEPTION 'Analytics views must use owner permissions; do not grant base-table access to work around security_invoker.';
    END IF;
END;
$audit$;
COMMIT;

-- Next, in the same trusted psql session: \password indiaeffect_dashboard
-- The password is prompted privately and is never stored in this template.
