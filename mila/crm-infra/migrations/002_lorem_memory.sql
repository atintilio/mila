-- 002_loren_memory.sql
-- Memória de longo prazo por conta (serviço Loren). Fica no mesmo banco do CRM.
-- O histórico bruto continua em interactions; aqui fica o contexto que a Mila usa para conduzir a conta.

BEGIN;

CREATE TABLE IF NOT EXISTS account_memory (
    account_key        TEXT PRIMARY KEY,
    summary            TEXT NOT NULL DEFAULT '',
    summary_updated_at TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS account_notes (
    id              BIGSERIAL PRIMARY KEY,
    account_key     TEXT NOT NULL REFERENCES account_memory (account_key) ON DELETE RESTRICT,
    kind            TEXT NOT NULL CHECK (kind IN ('interaction', 'decision', 'objection', 'next_step', 'note')),
    person_key      TEXT,
    text            TEXT NOT NULL CHECK (char_length(text) BETWEEN 1 AND 4000),
    source_event_id UUID UNIQUE,              -- idempotência: o mesmo evento não gera duas notas
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS account_notes_account_idx ON account_notes (account_key, created_at DESC);

CREATE TABLE IF NOT EXISTS account_summary_versions (
    id           BIGSERIAL PRIMARY KEY,
    account_key  TEXT NOT NULL REFERENCES account_memory (account_key) ON DELETE RESTRICT,
    summary      TEXT NOT NULL,
    replaced_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMIT;
