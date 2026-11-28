"""SQLite: schema, conexão e utilidades."""
import sqlite3
import uuid
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  domain      TEXT,
  stage       TEXT NOT NULL DEFAULT 'prospect',
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_companies_domain
  ON companies(lower(domain)) WHERE domain IS NOT NULL AND domain <> '';

CREATE TABLE IF NOT EXISTS people (
  id          TEXT PRIMARY KEY,
  company_id  TEXT REFERENCES companies(id) ON DELETE SET NULL,
  name        TEXT,
  role        TEXT,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_people_company ON people(company_id);

-- Uma pessoa pode ter N identidades (e-mail, WhatsApp, ...). É isto que
-- permite o mesmo humano responder por dois canais sem duplicar cadastro.
CREATE TABLE IF NOT EXISTS person_identities (
  id          TEXT PRIMARY KEY,
  person_id   TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  channel     TEXT NOT NULL CHECK (channel IN ('email', 'whatsapp')),
  external_id TEXT NOT NULL,
  display     TEXT,
  created_at  TEXT NOT NULL,
  UNIQUE (channel, external_id)
);
CREATE INDEX IF NOT EXISTS idx_identities_person ON person_identities(person_id);

CREATE TABLE IF NOT EXISTS conversations (
  id                 TEXT PRIMARY KEY,
  person_id          TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  channel            TEXT NOT NULL CHECK (channel IN ('email', 'whatsapp')),
  external_thread_id TEXT,
  subject            TEXT,
  status             TEXT NOT NULL DEFAULT 'open'
                     CHECK (status IN ('open', 'closed')),
  last_message_at    TEXT,
  created_at         TEXT NOT NULL,
  UNIQUE (channel, external_thread_id)
);
CREATE INDEX IF NOT EXISTS idx_conv_person ON conversations(person_id);

CREATE TABLE IF NOT EXISTS messages (
  id              TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  direction       TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
  channel         TEXT NOT NULL,
  external_id     TEXT,
  body            TEXT,
  media_kind      TEXT,
  intent          TEXT,
  occurred_at     TEXT NOT NULL,
  received_at     TEXT NOT NULL,
  raw_event_id    TEXT,
  UNIQUE (channel, external_id)
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, occurred_at);

-- Log bruto de tudo que entra. É a fonte para reprocessar sem perder evento.
CREATE TABLE IF NOT EXISTS raw_events (
  id           TEXT PRIMARY KEY,
  source       TEXT NOT NULL,
  delivery_id  TEXT NOT NULL,
  event_type   TEXT,
  payload      TEXT NOT NULL,
  received_at  TEXT NOT NULL,
  processed_at TEXT,
  status       TEXT NOT NULL DEFAULT 'received',
  error        TEXT,
  UNIQUE (source, delivery_id)
);
CREATE INDEX IF NOT EXISTS idx_events_received ON raw_events(received_at DESC);

CREATE TABLE IF NOT EXISTS approvals (
  id              TEXT PRIMARY KEY,
  person_id       TEXT REFERENCES people(id) ON DELETE SET NULL,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
  channel         TEXT NOT NULL,
  draft_body      TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'rejected', 'sent', 'failed', 'needs_sellbird')),
  reason          TEXT,
  created_at      TEXT NOT NULL,
  decided_at      TEXT,
  decided_by      TEXT,
  sent_at         TEXT,
  error           TEXT
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status, created_at DESC);

CREATE TABLE IF NOT EXISTS account_facts (
  id                TEXT PRIMARY KEY,
  subject_type      TEXT NOT NULL CHECK (subject_type IN ('company', 'person')),
  subject_id        TEXT NOT NULL,
  kind              TEXT NOT NULL,
  key               TEXT NOT NULL,
  value             TEXT NOT NULL,
  confidence        REAL NOT NULL DEFAULT 1.0,
  source_message_id TEXT,
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL,
  UNIQUE (subject_type, subject_id, kind, key)
);

CREATE TABLE IF NOT EXISTS suppressions (
  id         TEXT PRIMARY KEY,
  channel    TEXT NOT NULL,
  value      TEXT NOT NULL,
  reason     TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (channel, value)
);

CREATE TABLE IF NOT EXISTS sending_accounts (
  id          TEXT PRIMARY KEY,
  channel     TEXT NOT NULL,
  label       TEXT,
  external_id TEXT,
  status      TEXT NOT NULL DEFAULT 'unknown',
  created_at  TEXT NOT NULL,
  UNIQUE (channel, external_id)
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def uid(prefix):
    return prefix + uuid.uuid4().hex[:16]


def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=8000")
    return conn


def init(path):
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
