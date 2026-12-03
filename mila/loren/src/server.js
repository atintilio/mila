// Loren — memória de longo prazo por conta, usada pela Mila.
//
// O CRM (tabela interactions) guarda o histórico bruto. O Loren guarda o contexto que
// a Mila usa para conduzir a conta: resumo vivo, decisões, objeções, próximos passos.
//
// Rotas (todas exigem Authorization: Bearer <LOREN_API_KEY>):
//   GET  /health
//   GET  /api/memory/:account             -> resumo + últimas notas
//   POST /api/memory/:account/notes       -> adiciona uma nota (idempotente por source_event_id)
//   PUT  /api/memory/:account/summary     -> substitui o resumo (a versão anterior é guardada)

import http from "node:http";
import crypto from "node:crypto";
import pg from "pg";

const DATABASE_URL = process.env.DATABASE_URL;
const LOREN_API_KEY = process.env.LOREN_API_KEY || "";
const PORT = Number(process.env.PORT || 3000);


export const KINDS = ["interaction", "decision", "objection", "next_step", "note"];
const MAX_BODY_BYTES = 64 * 1024;
const MAX_SUMMARY_CHARS = 20000;
const KEY_RE = /^[\p{L}\p{N}@+._:\-]{1,200}$/u;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function createPool(url = DATABASE_URL) {
  return new pg.Pool({ connectionString: url, max: 5 });
}

export function isAuthorized(authHeader, expectedKey = LOREN_API_KEY) {
  const header = String(authHeader || "");
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  const a = Buffer.from(token);
  const b = Buffer.from(expectedKey);
  return a.length === b.length && a.length > 0 && crypto.timingSafeEqual(a, b);
}

export function validateNote(body) {
  if (!body || typeof body !== "object") return "corpo inválido";
  if (!KINDS.includes(body.kind)) return `kind deve ser um de: ${KINDS.join(", ")}`;
  if (typeof body.text !== "string" || body.text.trim().length < 1 || body.text.length > 4000) return "text deve ter entre 1 e 4000 caracteres";
  if (body.source_event_id !== undefined && body.source_event_id !== null && !UUID_RE.test(String(body.source_event_id))) return "source_event_id deve ser um UUID";
  if (body.person_key !== undefined && body.person_key !== null && (typeof body.person_key !== "string" || body.person_key.length > 200)) return "person_key inválido";
  return null;
}

export function validateSummary(body) {
  if (!body || typeof body.summary !== "string") return "summary é obrigatório";
  if (body.summary.length > MAX_SUMMARY_CHARS) return `summary excede ${MAX_SUMMARY_CHARS} caracteres`;
  return null;
}

function send(res, status, body) {
  const payload = JSON.stringify(body);
  res.writeHead(status, { "content-type": "application/json; charset=utf-8", "content-length": Buffer.byteLength(payload) });
  res.end(payload);
}

async function readJson(req) {
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY_BYTES) throw Object.assign(new Error("corpo grande demais"), { status: 413 });
    chunks.push(chunk);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
  } catch {
    throw Object.assign(new Error("JSON inválido"), { status: 400 });
  }
}

export function createHandler(pool, apiKey = LOREN_API_KEY) {
  return async function handler(req, res) {
    try {
      const url = new URL(req.url, "http://loren");
      if (req.method === "GET" && url.pathname === "/health") return send(res, 200, { ok: true });

      if (!isAuthorized(req.headers.authorization, apiKey)) return send(res, 401, { error: "não autorizado" });

      const m = url.pathname.match(/^\/api\/memory\/([^/]+)(\/notes|\/summary)?$/);
      if (!m) return send(res, 404, { error: "rota não encontrada" });

      let accountKey;
      try {
        accountKey = decodeURIComponent(m[1]);
      } catch {
        return send(res, 400, { error: "chave da conta inválida" });
      }
      if (!KEY_RE.test(accountKey)) return send(res, 400, { error: "chave da conta inválida" });
      const sub = m[2] || "";

      if (req.method === "GET" && sub === "") {
        const [acc, notes] = await Promise.all([
          pool.query("SELECT summary, summary_updated_at FROM account_memory WHERE account_key = $1", [accountKey]),
          pool.query(
            "SELECT id, kind, person_key, text, source_event_id, created_at FROM account_notes WHERE account_key = $1 ORDER BY created_at DESC, id DESC LIMIT 50",
            [accountKey]
          ),
        ]);
        const row = acc.rows[0] || { summary: "", summary_updated_at: null };
        return send(res, 200, { account_key: accountKey, summary: row.summary, summary_updated_at: row.summary_updated_at, notes: notes.rows });
      }

      if (req.method === "POST" && sub === "/notes") {
        const body = await readJson(req);
        const err = validateNote(body);
        if (err) return send(res, 400, { error: err });
        const client = await pool.connect();
        try {
          await client.query("BEGIN");
          await client.query("INSERT INTO account_memory (account_key) VALUES ($1) ON CONFLICT (account_key) DO NOTHING", [accountKey]);
          const ins = await client.query(
            `INSERT INTO account_notes (account_key, kind, person_key, text, source_event_id)
             VALUES ($1, $2, $3, $4, $5)
             ON CONFLICT (source_event_id) DO NOTHING
             RETURNING id`,
            [accountKey, body.kind, body.person_key ?? null, body.text.trim(), body.source_event_id ?? null]
          );
          await client.query("COMMIT");
          return send(res, ins.rowCount === 1 ? 201 : 200, { inserted: ins.rowCount === 1, id: ins.rows[0]?.id ?? null });
        } catch (e) {
          await client.query("ROLLBACK");
          throw e;
        } finally {
          client.release();
        }
      }

      if (req.method === "PUT" && sub === "/summary") {
        const body = await readJson(req);
        const err = validateSummary(body);
        if (err) return send(res, 400, { error: err });
        const client = await pool.connect();
        try {
          await client.query("BEGIN");
          await client.query("INSERT INTO account_memory (account_key) VALUES ($1) ON CONFLICT (account_key) DO NOTHING", [accountKey]);
          const cur = await client.query("SELECT summary FROM account_memory WHERE account_key = $1 FOR UPDATE", [accountKey]);
          const previous = cur.rows[0]?.summary;
          if (previous) {
            await client.query("INSERT INTO account_summary_versions (account_key, summary) VALUES ($1, $2)", [accountKey, previous]);
          }
          await client.query(
            "UPDATE account_memory SET summary = $2, summary_updated_at = now() WHERE account_key = $1",
            [accountKey, body.summary]
          );
          await client.query("COMMIT");
          return send(res, 200, { ok: true });
        } catch (e) {
          await client.query("ROLLBACK");
          throw e;
        } finally {
          client.release();
        }
      }

      return send(res, 405, { error: "método não permitido" });
    } catch (e) {
      const status = e.status || 500;
      if (status === 500) console.error("[loren] erro:", e.message);
      return send(res, status, { error: status === 500 ? "erro interno" : e.message });
    }
  };
}

// Inicialização só quando executado diretamente (permite importar nos testes).
if (process.argv[1] && process.argv[1].endsWith("server.js") && !process.env.LOREN_NO_LISTEN) {
  if (!DATABASE_URL) throw new Error("DATABASE_URL é obrigatório");
  if (LOREN_API_KEY.length < 32) throw new Error("LOREN_API_KEY é obrigatória (mínimo de 32 caracteres)");
  const pool = createPool();
  http.createServer(createHandler(pool)).listen(PORT, "0.0.0.0", () => {
    console.log(`[loren] ouvindo na porta ${PORT}`);
  });
}
