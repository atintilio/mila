import http from "node:http";
import pg from "pg";
import { normalizeSellbird, normalizeWa, validHmac } from "./normalize.js";

const port = Number(process.env.PORT || 5678);
const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });
const json = (res, status, body) => { const out = JSON.stringify(body); res.writeHead(status, { "content-type": "application/json", "content-length": Buffer.byteLength(out) }); res.end(out); };
async function body(req) { let raw = ""; for await (const chunk of req) { raw += chunk; if (raw.length > 1024 * 1024) throw new Error("payload grande demais"); } return JSON.parse(raw || "{}"); }
async function save(event) {
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    let companyId = null;
    if (event.company_domain) {
      const c = await client.query("INSERT INTO companies (name, domain) VALUES ($1, $2) ON CONFLICT (domain) DO UPDATE SET name = EXCLUDED.name RETURNING id", [event.company_name || event.company_domain, event.company_domain]);
      companyId = c.rows[0].id;
    }
    const existing = await client.query("SELECT id FROM people WHERE ($1::text IS NOT NULL AND email = $1) OR ($2::text IS NOT NULL AND phone = $2) LIMIT 1", [event.person_email, event.person_phone]);
    let personId = existing.rows[0]?.id || null;
    if (!personId) {
      const p = await client.query("INSERT INTO people (company_id, email, phone, name) VALUES ($1, $2, $3, $4) RETURNING id", [companyId, event.person_email, event.person_phone, event.person_name]);
      personId = p.rows[0].id;
    }
    const inserted = await client.query("INSERT INTO interactions (event_id, company_id, person_id, channel, content, occurred_at, raw_payload) VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT (event_id) DO NOTHING RETURNING id", [event.event_id, companyId, personId, event.channel, event.content, event.occurred_at, event.raw_payload]);
    await client.query("COMMIT");
    return inserted.rowCount === 1;
  } catch (error) { await client.query("ROLLBACK"); throw error; } finally { client.release(); }
}
async function notifyLoren(event) {
  const base = process.env.LOREN_API_URL || "http://127.0.0.1:3000";
  const key = process.env.LOREN_API_KEY || "";
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const response = await fetch(`${base}/api/memory/${encodeURIComponent(event.account_key)}/notes`, { method: "POST", headers: { authorization: `Bearer ${key}`, "content-type": "application/json" }, body: JSON.stringify({ kind: "interaction", source_event_id: event.event_id, text: event.content || "(sem texto)", person_key: event.account_key }) });
      if (response.ok) return;
      throw new Error(`Loren HTTP ${response.status}`);
    } catch (error) { if (attempt === 3) throw error; await new Promise((resolve) => setTimeout(resolve, 500 * attempt)); }
  }
}
async function handle(req, res) {
  if (req.method === "GET" && req.url === "/health") return json(res, 200, { ok: true });
  if (req.method !== "POST") return json(res, 405, { error: "método não permitido" });
  try {
    const payload = await body(req);
    let event;
    if (req.url === "/webhook/sellbird") {
      if (req.headers["x-webhook-secret"] !== process.env.WEBHOOK_SHARED_SECRET) return json(res, 401, { error: "segredo inválido" });
      event = normalizeSellbird(payload);
    } else if (req.url === "/webhook/wa-akg") {
      if (!validHmac(payload, String(req.headers["x-webhook-signature"] || ""), process.env.WA_AKG_WEBHOOK_SECRET || "")) return json(res, 401, { error: "assinatura inválida" });
      event = normalizeWa(payload);
      if (!event) return json(res, 200, { ignored: true });
    } else return json(res, 404, { error: "rota não encontrada" });
    const inserted = await save(event);
    if (inserted) await notifyLoren(event);
    return json(res, 200, { ok: true, inserted, event_id: event.event_id });
  } catch (error) { console.error("[gateway]", error); return json(res, 400, { error: error.message }); }
}
http.createServer(handle).listen(port, "0.0.0.0", () => console.log(`[gateway] ouvindo na porta ${port}`));
