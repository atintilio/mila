-- 001_crm_schema.sql
-- Esquema do CRM (fonte da verdade). Executado automaticamente pelo container
-- postgres apenas no primeiro start (volume vazio). Evoluções futuras: 002_*.sql, 003_*.sql...
-- Requer PostgreSQL 13+ (gen_random_uuid nativo).

BEGIN;

CREATE TABLE IF NOT EXISTS companies (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL,
    domain      TEXT UNIQUE,
    stage       TEXT NOT NULL DEFAULT 'lead',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT companies_domain_lower CHECK (domain IS NULL OR domain = lower(domain))
);

CREATE TABLE IF NOT EXISTS people (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  UUID REFERENCES companies (id) ON DELETE RESTRICT,
    email       TEXT UNIQUE,
    phone       TEXT UNIQUE,
    name        TEXT,
    role        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT people_has_identifier CHECK (email IS NOT NULL OR phone IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS people_company_idx ON people (company_id);

CREATE TABLE IF NOT EXISTS interactions (
    id           SERIAL PRIMARY KEY,
    company_id   UUID REFERENCES companies (id) ON DELETE RESTRICT,
    person_id    UUID REFERENCES people (id) ON DELETE RESTRICT,
    event_id     UUID NOT NULL UNIQUE,              -- idempotência: cada evento entra uma única vez
    channel      TEXT NOT NULL CHECK (channel IN ('email', 'whatsapp')),
    content      TEXT,
    occurred_at  TIMESTAMPTZ NOT NULL,
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_payload  JSONB                              -- payload original do webhook (auditoria)
);
CREATE INDEX IF NOT EXISTS interactions_company_idx ON interactions (company_id, occurred_at);
CREATE INDEX IF NOT EXISTS interactions_person_idx  ON interactions (person_id, occurred_at);

-- Append-only: UPDATE, DELETE e TRUNCATE são bloqueados no próprio banco.
CREATE OR REPLACE FUNCTION interactions_block_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'interactions é append-only: operação % não permitida', TG_OP;
END;
$$;

DROP TRIGGER IF EXISTS interactions_no_update_delete ON interactions;
CREATE TRIGGER interactions_no_update_delete
    BEFORE UPDATE OR DELETE ON interactions
    FOR EACH ROW EXECUTE FUNCTION interactions_block_mutation();

DROP TRIGGER IF EXISTS interactions_no_truncate ON interactions;
CREATE TRIGGER interactions_no_truncate
    BEFORE TRUNCATE ON interactions
    FOR EACH STATEMENT EXECUTE FUNCTION interactions_block_mutation();

CREATE TABLE IF NOT EXISTS wa_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  TEXT NOT NULL UNIQUE,
    phone       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'connected', 'disconnected', 'blocked'))
);

COMMIT;
