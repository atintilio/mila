-- 003_auth.sql
-- Usuários do painel da Mila, sessões e convites (primeiro acesso, novos usuários e redefinição de senha).
-- Papéis: master (único, criado pelo convite de primeiro acesso), super_admin e user.
-- O master é protegido também no banco: não pode ser excluído nem ter papel, status ou e-mail alterados.
-- Idempotente. Aplicar com:
--   docker compose -f docker-compose.prod.yml exec -T postgres psql -U "$POSTGRES_USER" -d crm -f - < crm-infra/migrations/003_auth.sql

BEGIN;

CREATE TABLE IF NOT EXISTS app_users (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email          TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    name           TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    role           TEXT NOT NULL CHECK (role IN ('master', 'super_admin', 'user')),
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
    password_hash  TEXT NOT NULL,
    created_by     UUID REFERENCES app_users (id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at  TIMESTAMPTZ
);
-- No máximo um master.
CREATE UNIQUE INDEX IF NOT EXISTS app_users_one_master ON app_users (role) WHERE role = 'master';

CREATE TABLE IF NOT EXISTS app_sessions (
    token_hash  TEXT PRIMARY KEY,               -- SHA-256 do token; o token puro só existe no cookie
    user_id     UUID NOT NULL REFERENCES app_users (id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    ip          TEXT,
    user_agent  TEXT
);
CREATE INDEX IF NOT EXISTS app_sessions_user_idx ON app_sessions (user_id);

CREATE TABLE IF NOT EXISTS app_invites (
    token_hash  TEXT PRIMARY KEY,               -- SHA-256 do token enviado por e-mail
    purpose     TEXT NOT NULL CHECK (purpose IN ('setup', 'reset')),
    email       TEXT NOT NULL CHECK (email = lower(email)),
    role        TEXT CHECK (role IN ('master', 'super_admin', 'user')),
    invited_by  UUID REFERENCES app_users (id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    used_at     TIMESTAMPTZ,
    CONSTRAINT app_invites_setup_has_role CHECK (purpose = 'reset' OR role IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS app_invites_email_idx ON app_invites (email);

CREATE OR REPLACE FUNCTION app_users_protect_master() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND OLD.role = 'master' THEN
        RAISE EXCEPTION 'o usuário master não pode ser excluído';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF OLD.role = 'master' AND (NEW.role <> 'master' OR NEW.status <> 'active' OR NEW.email <> OLD.email) THEN
            RAISE EXCEPTION 'o usuário master não pode ter papel, status ou e-mail alterados';
        END IF;
        IF OLD.role <> 'master' AND NEW.role = 'master' THEN
            RAISE EXCEPTION 'promoção a master não é permitida';
        END IF;
        NEW.updated_at := now();
        RETURN NEW;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS app_users_protect_master ON app_users;
CREATE TRIGGER app_users_protect_master
    BEFORE UPDATE OR DELETE ON app_users
    FOR EACH ROW EXECUTE FUNCTION app_users_protect_master();

COMMIT;
