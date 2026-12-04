// Mila web: serve a landing (../web) e a API de autenticação (/api/*) na mesma origem.
// Sessão em cookie HttpOnly + SameSite=Strict; token só em hash no banco; senhas com scrypt.
import http from "node:http";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";
import nodemailer from "nodemailer";
import { DUMMY_HASH, can, hashPassword, newToken, normalizeEmail, passwordProblem, sha256, verifyPassword } from "./policy.js";

const PORT = Number(process.env.PORT || 4100);
const APP_URL = (process.env.APP_URL || `http://localhost:${PORT}`).replace(/\/$/, "");
const APP_ORIGIN = new URL(APP_URL).origin;
const MASTER_EMAIL = normalizeEmail(process.env.MASTER_EMAIL);
const SECURE = APP_URL.startsWith("https://");
const COOKIE = SECURE ? "__Host-mila_sid" : "mila_sid";
const SESSION_HOURS = 12, INVITE_HOURS = 24, RESET_MINUTES = 30;
const WEB_ROOT = path.resolve(process.env.WEB_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), "../../web"));

const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });
const mailer = process.env.SMTP_URL ? nodemailer.createTransport(process.env.SMTP_URL) : null;

/* ---------------- utilitários HTTP ---------------- */
const BASE_HEADERS = {
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
  "x-frame-options": "DENY",
  "content-security-policy": "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
  ...(SECURE ? { "strict-transport-security": "max-age=31536000; includeSubDomains" } : {}),
};
function send(res, status, body, headers = {}) {
  const out = JSON.stringify(body);
  res.writeHead(status, { ...BASE_HEADERS, "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "content-length": Buffer.byteLength(out), ...headers });
  res.end(out);
}
async function readJson(req) {
  let raw = "";
  for await (const chunk of req) { raw += chunk; if (raw.length > 16 * 1024) throw Object.assign(new Error("payload grande demais"), { status: 413 }); }
  try { return JSON.parse(raw || "{}"); } catch { throw Object.assign(new Error("JSON inválido"), { status: 400 }); }
}
const clientIp = (req) => String(req.headers["x-real-ip"] || req.socket.remoteAddress || "");
function cookieValue(req) {
  for (const part of String(req.headers.cookie || "").split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === COOKIE) return v.join("=");
  }
  return null;
}
const sessionCookie = (token, maxAge) => `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${maxAge}${SECURE ? "; Secure" : ""}`;

/* ---------------- limitação de tentativas (memória do processo) ---------------- */
// shortcut: contadores em memória valem para uma única instância; mover para o Postgres se houver réplicas.
const buckets = new Map();
function limited(key, max, windowMs) {
  const now = Date.now(), b = buckets.get(key);
  if (!b || b.reset < now) { buckets.set(key, { n: 1, reset: now + windowMs }); return false; }
  b.n += 1;
  return b.n > max;
}
const clearLimit = (key) => buckets.delete(key);
const failures = (key) => { const b = buckets.get(key); return b && b.reset > Date.now() ? b.n : 0; };
setInterval(() => { const now = Date.now(); for (const [k, b] of buckets) if (b.reset < now) buckets.delete(k); }, 60_000).unref();

/* ---------------- e-mail ---------------- */
// Microsoft 365 (Graph, client credentials) — mesmo provedor do Reversa; tem prioridade sobre SMTP.
async function sendGraph(to, subject, text) {
  const { MS_TENANT_ID: tenant, MS_CLIENT_ID: id, MS_CLIENT_SECRET: secret, MS_GRAPH_USER_ID: sender } = process.env;
  const tok = await fetch(`https://login.microsoftonline.com/${encodeURIComponent(tenant)}/oauth2/v2.0/token`, {
    method: "POST",
    body: new URLSearchParams({ client_id: id, client_secret: secret, scope: "https://graph.microsoft.com/.default", grant_type: "client_credentials" }),
  });
  if (!tok.ok) throw new Error(`graph token ${tok.status}`);
  const { access_token } = await tok.json();
  const r = await fetch(`https://graph.microsoft.com/v1.0/users/${encodeURIComponent(sender)}/sendMail`, {
    method: "POST",
    headers: { authorization: `Bearer ${access_token}`, "content-type": "application/json" },
    body: JSON.stringify({ message: { subject, body: { contentType: "Text", content: text }, toRecipients: [{ emailAddress: { address: to } }] }, saveToSentItems: false }),
  });
  if (!r.ok) throw new Error(`graph sendMail ${r.status}`);
}
const graphReady = () => ["MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET", "MS_GRAPH_USER_ID"].every((k) => process.env[k]);

async function sendMail(to, subject, text) {
  if (graphReady()) {
    try { return await sendGraph(to, subject, text); }
    catch (e) { console.error(`[auth] falha no envio pelo Microsoft 365 (${e.message}); conteúdo vai para o log.`); }
  } else if (mailer) {
    return mailer.sendMail({ from: process.env.MAIL_FROM || "Mila <no-reply@localhost>", to, subject, text });
  }
  // Sem provedor (ou com falha) o link só aparece no log do servidor (acesso restrito à VPS).
  console.warn(`[auth] e-mail para ${to} não enviado. Conteúdo:\n${text}`);
}
async function createInvite(db, { purpose, email, role = null, invitedBy = null }) {
  const token = newToken();
  const ttl = purpose === "reset" ? `${RESET_MINUTES} minutes` : `${INVITE_HOURS} hours`;
  // Um convite ativo por e-mail e finalidade: o novo invalida o anterior.
  await db.query("UPDATE app_invites SET used_at = now() WHERE email = $1 AND purpose = $2 AND used_at IS NULL", [email, purpose]);
  await db.query(`INSERT INTO app_invites (token_hash, purpose, email, role, invited_by, expires_at) VALUES ($1, $2, $3, $4, $5, now() + interval '${ttl}')`, [sha256(token), purpose, email, role, invitedBy]);
  // O token vai no fragmento (#): não chega a logs de servidor nem a cabeçalhos Referer.
  return `${APP_URL}/login.html#${purpose === "reset" ? "redefinir" : "convite"}=${token}`;
}

/* ---------------- sessão ---------------- */
async function currentUser(req) {
  const token = cookieValue(req);
  if (!token) return null;
  const { rows } = await pool.query(
    `SELECT u.id, u.email, u.name, u.role, u.status FROM app_sessions s JOIN app_users u ON u.id = s.user_id
     WHERE s.token_hash = $1 AND s.expires_at > now() AND u.status = 'active'`, [sha256(token)]);
  return rows[0] || null;
}
async function startSession(db, req, res, userId) {
  const token = newToken();
  await db.query(`INSERT INTO app_sessions (token_hash, user_id, expires_at, ip, user_agent) VALUES ($1, $2, now() + interval '${SESSION_HOURS} hours', $3, $4)`,
    [sha256(token), userId, clientIp(req), String(req.headers["user-agent"] || "").slice(0, 300)]);
  await db.query("UPDATE app_users SET last_login_at = now() WHERE id = $1", [userId]);
  await db.query("DELETE FROM app_sessions WHERE expires_at < now()");
  return sessionCookie(token, SESSION_HOURS * 3600);
}
const publicUser = (u) => ({ id: u.id, email: u.email, name: u.name, role: u.role, status: u.status, created_at: u.created_at, last_login_at: u.last_login_at });

/* ---------------- rotas da API ---------------- */
const GENERIC_LOGIN = "E-mail ou senha incorretos.";

async function api(req, res, url) {
  const method = req.method;
  // Escrita: exige JSON e, quando o navegador informa, a mesma origem (defesa contra CSRF junto do SameSite=Strict).
  if (method !== "GET") {
    if (!String(req.headers["content-type"] || "").startsWith("application/json")) return send(res, 415, { error: "Envie JSON." });
    if (req.headers.origin && req.headers.origin !== APP_ORIGIN) return send(res, 403, { error: "Origem não permitida." });
  }
  const ip = clientIp(req);
  const route = `${method} ${url.pathname.replace(/\/[0-9a-f-]{36}$/, "/:id")}`;

  switch (route) {
    case "GET /api/auth/state": {
      const { rows } = await pool.query("SELECT count(*)::int AS n FROM app_users");
      return send(res, 200, { needs_setup: rows[0].n === 0 });
    }

    case "POST /api/auth/bootstrap": {
      // Primeiro acesso: com zero usuários, envia o convite de master ao MASTER_EMAIL do servidor.
      if (limited(`boot|${ip}`, 5, 3600_000)) return send(res, 429, { error: "Muitas tentativas. Tente de novo em uma hora." });
      if (!MASTER_EMAIL) return send(res, 503, { error: "O e-mail do master não está configurado no servidor." });
      const db = await pool.connect();
      try {
        await db.query("BEGIN");
        await db.query("LOCK TABLE app_users IN SHARE ROW EXCLUSIVE MODE");
        const users = await db.query("SELECT count(*)::int AS n FROM app_users");
        if (users.rows[0].n > 0) { await db.query("ROLLBACK"); return send(res, 409, { error: "A Mila já tem um master." }); }
        const recent = await db.query("SELECT 1 FROM app_invites WHERE purpose = 'setup' AND role = 'master' AND used_at IS NULL AND created_at > now() - interval '10 minutes'");
        if (recent.rowCount) { await db.query("ROLLBACK"); return send(res, 202, { ok: true }); }
        const link = await createInvite(db, { purpose: "setup", email: MASTER_EMAIL, role: "master" });
        await db.query("COMMIT");
        await sendMail(MASTER_EMAIL, "Mila: crie o usuário master",
          `Olá,\n\nAlguém abriu a Mila pela primeira vez e pediu a criação do usuário master.\nPara definir seu nome e senha, abra o link abaixo (válido por ${INVITE_HOURS} horas e de uso único):\n\n${link}\n\nSe não foi você, ignore este e-mail: sem o link, ninguém cria o master.\n`);
        return send(res, 202, { ok: true });
      } catch (e) { await db.query("ROLLBACK").catch(() => {}); throw e; } finally { db.release(); }
    }

    case "POST /api/auth/setup": {
      // Conclui convite (cria a conta) ou redefinição (troca a senha e encerra as outras sessões).
      if (limited(`setup|${ip}`, 20, 3600_000)) return send(res, 429, { error: "Muitas tentativas. Tente de novo mais tarde." });
      const { token, name, password } = await readJson(req);
      if (typeof token !== "string" || token.length < 20) return send(res, 400, { error: "Link inválido ou expirado." });
      const db = await pool.connect();
      try {
        await db.query("BEGIN");
        const inv = (await db.query("SELECT * FROM app_invites WHERE token_hash = $1 AND used_at IS NULL AND expires_at > now() FOR UPDATE", [sha256(token)])).rows[0];
        if (!inv) { await db.query("ROLLBACK"); return send(res, 400, { error: "Link inválido ou expirado. Peça um novo." }); }
        const problem = passwordProblem(password, inv.email);
        if (problem) { await db.query("ROLLBACK"); return send(res, 422, { error: problem, field: "password" }); }
        let userId;
        if (inv.purpose === "reset") {
          const u = (await db.query("UPDATE app_users SET password_hash = $1 WHERE email = $2 AND status = 'active' RETURNING id", [hashPassword(password), inv.email])).rows[0];
          if (!u) { await db.query("ROLLBACK"); return send(res, 400, { error: "Link inválido ou expirado. Peça um novo." }); }
          userId = u.id;
          await db.query("DELETE FROM app_sessions WHERE user_id = $1", [userId]);
        } else {
          const cleanName = String(name || "").trim().slice(0, 120);
          if (!cleanName) { await db.query("ROLLBACK"); return send(res, 422, { error: "Informe seu nome.", field: "name" }); }
          const exists = await db.query("SELECT 1 FROM app_users WHERE email = $1", [inv.email]);
          if (exists.rowCount) { await db.query("ROLLBACK"); return send(res, 409, { error: "Essa conta já existe. Entre com e-mail e senha." }); }
          const u = (await db.query("INSERT INTO app_users (email, name, role, password_hash, created_by) VALUES ($1, $2, $3, $4, $5) RETURNING id", [inv.email, cleanName, inv.role, hashPassword(password), inv.invited_by])).rows[0];
          userId = u.id;
        }
        await db.query("UPDATE app_invites SET used_at = now() WHERE token_hash = $1", [inv.token_hash]);
        const cookie = await startSession(db, req, res, userId);
        await db.query("COMMIT");
        return send(res, 200, { ok: true }, { "set-cookie": cookie });
      } catch (e) {
        await db.query("ROLLBACK").catch(() => {});
        if (e.code === "23505") return send(res, 409, { error: "Já existe um master. Entre com e-mail e senha." });
        throw e;
      } finally { db.release(); }
    }

    case "POST /api/auth/login": {
      const body = await readJson(req);
      const email = normalizeEmail(body.email);
      const key = `login|${ip}|${email}`;
      // 5 erros por e-mail+IP em 15 min, e 30 por IP: bloqueio temporário, mesma mensagem para conta existente ou não.
      if (limited(`ip|${ip}`, 30, 900_000) || failures(key) >= 5) return send(res, 429, { error: "Muitas tentativas. Aguarde 15 minutos ou redefina a senha." });
      const user = email ? (await pool.query("SELECT * FROM app_users WHERE email = $1", [email])).rows[0] : null;
      const okPassword = verifyPassword(String(body.password || ""), user ? user.password_hash : DUMMY_HASH);
      if (!user || !okPassword || user.status !== "active") {
        limited(key, 5, 900_000);
        return send(res, 401, { error: user && okPassword ? "Sua conta está suspensa. Fale com o master." : GENERIC_LOGIN });
      }
      clearLimit(key);
      const cookie = await startSession(pool, req, res, user.id);
      return send(res, 200, { user: publicUser(user) }, { "set-cookie": cookie });
    }

    case "POST /api/auth/logout": {
      const token = cookieValue(req);
      if (token) await pool.query("DELETE FROM app_sessions WHERE token_hash = $1", [sha256(token)]);
      return send(res, 200, { ok: true }, { "set-cookie": sessionCookie("", 0) });
    }

    case "POST /api/auth/forgot": {
      // Resposta sempre igual: não revela se o e-mail tem conta.
      const email = normalizeEmail((await readJson(req)).email);
      if (!limited(`forgot|${ip}`, 5, 3600_000) && email && !limited(`forgot|${email}`, 3, 3600_000)) {
        const user = (await pool.query("SELECT id FROM app_users WHERE email = $1 AND status = 'active'", [email])).rows[0];
        if (user) {
          const link = await createInvite(pool, { purpose: "reset", email });
          await sendMail(email, "Mila: redefinir senha", `Olá,\n\nPara criar uma nova senha, abra o link abaixo (válido por ${RESET_MINUTES} minutos e de uso único):\n\n${link}\n\nSe não foi você, ignore este e-mail. Sua senha atual continua valendo.\n`);
        }
      }
      return send(res, 202, { ok: true });
    }

    case "GET /api/auth/me": {
      const me = await currentUser(req);
      return me ? send(res, 200, { user: me }) : send(res, 401, { error: "Sessão expirada." });
    }
  }

  /* ----- gestão de usuários: exige sessão ----- */
  const me = await currentUser(req);
  if (!me) return send(res, 401, { error: "Sessão expirada. Entre de novo." });
  const id = url.pathname.split("/")[3];

  switch (route) {
    case "GET /api/users": {
      if (!can(me, "list")) return send(res, 403, { error: "Sem permissão." });
      const { rows } = await pool.query("SELECT * FROM app_users ORDER BY (role = 'master') DESC, (role = 'super_admin') DESC, created_at");
      const pending = await pool.query("SELECT email, role, created_at, expires_at FROM app_invites WHERE purpose = 'setup' AND used_at IS NULL AND expires_at > now() ORDER BY created_at DESC");
      return send(res, 200, { users: rows.map(publicUser), invites: pending.rows });
    }

    case "POST /api/users": {
      const body = await readJson(req);
      const email = normalizeEmail(body.email), role = String(body.role || "user");
      if (!email) return send(res, 422, { error: "Informe um e-mail válido.", field: "email" });
      if (!can(me, "invite", {}, { role })) return send(res, 403, { error: "Você não pode criar esse tipo de usuário." });
      if (limited(`invite|${me.id}`, 30, 3600_000)) return send(res, 429, { error: "Muitos convites em pouco tempo." });
      const exists = await pool.query("SELECT 1 FROM app_users WHERE email = $1", [email]);
      if (exists.rowCount) return send(res, 409, { error: "Já existe um usuário com esse e-mail." });
      const link = await createInvite(pool, { purpose: "setup", email, role, invitedBy: me.id });
      await sendMail(email, "Mila: seu convite de acesso",
        `Olá,\n\n${me.name} convidou você para a Mila como ${role === "super_admin" ? "super administrador" : "usuário"}.\nPara definir seu nome e senha, abra o link abaixo (válido por ${INVITE_HOURS} horas e de uso único):\n\n${link}\n`);
      return send(res, 201, { ok: true });
    }

    case "PATCH /api/users/:id": {
      const target = (await pool.query("SELECT * FROM app_users WHERE id = $1", [id])).rows[0];
      if (!target) return send(res, 404, { error: "Usuário não encontrado." });
      const body = await readJson(req);
      const sets = [], vals = [];
      if (body.name !== undefined) {
        const name = String(body.name).trim().slice(0, 120);
        if (!name) return send(res, 422, { error: "Informe o nome.", field: "name" });
        if (!can(me, "rename", target)) return send(res, 403, { error: "Sem permissão para alterar este usuário." });
        vals.push(name); sets.push(`name = $${vals.length}`);
      }
      if (body.status !== undefined) {
        if (!["active", "suspended"].includes(body.status) || !can(me, "set_status", target)) return send(res, 403, { error: "Só o master define o status, e o master não pode ser alterado." });
        vals.push(body.status); sets.push(`status = $${vals.length}`);
      }
      if (body.role !== undefined) {
        if (!can(me, "set_role", target, { role: body.role })) return send(res, 403, { error: "Só o master define papéis, e o master não pode ser alterado." });
        vals.push(body.role); sets.push(`role = $${vals.length}`);
      }
      if (!sets.length) return send(res, 400, { error: "Nada para alterar." });
      vals.push(id);
      const { rows } = await pool.query(`UPDATE app_users SET ${sets.join(", ")} WHERE id = $${vals.length} RETURNING *`, vals);
      if (body.status === "suspended") await pool.query("DELETE FROM app_sessions WHERE user_id = $1", [id]);
      return send(res, 200, { user: publicUser(rows[0]) });
    }

    case "DELETE /api/users/:id": {
      const target = (await pool.query("SELECT * FROM app_users WHERE id = $1", [id])).rows[0];
      if (!target) return send(res, 404, { error: "Usuário não encontrado." });
      if (!can(me, "delete", target)) return send(res, 403, { error: target.role === "master" ? "O master não pode ser excluído." : "Sem permissão para excluir este usuário." });
      await pool.query("DELETE FROM app_users WHERE id = $1", [id]);
      return send(res, 200, { ok: true });
    }
  }
  return send(res, 404, { error: "Rota não encontrada." });
}

/* ---------------- arquivos estáticos (landing, login, painel) ---------------- */
const TYPES = { ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".png": "image/png", ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8" };
async function serveStatic(req, res, url) {
  if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, { error: "método não permitido" });
  let rel = decodeURIComponent(url.pathname);
  if (rel.endsWith("/")) rel += "index.html";
  const file = path.resolve(WEB_ROOT, "." + rel);
  if (!file.startsWith(WEB_ROOT + path.sep)) return send(res, 404, { error: "não encontrado" });
  try {
    const data = await fs.readFile(file);
    const ext = path.extname(file);
    res.writeHead(200, { ...BASE_HEADERS, "content-type": TYPES[ext] || "application/octet-stream", "cache-control": ext === ".html" ? "no-cache" : "public, max-age=3600" });
    res.end(req.method === "HEAD" ? undefined : data);
  } catch {
    res.writeHead(404, { ...BASE_HEADERS, "content-type": "text/plain; charset=utf-8" });
    res.end("Página não encontrada.");
  }
}

http.createServer(async (req, res) => {
  const url = new URL(req.url, APP_URL);
  try {
    if (url.pathname === "/health") return send(res, 200, { ok: true });
    if (url.pathname.startsWith("/api/")) return await api(req, res, url);
    return await serveStatic(req, res, url);
  } catch (error) {
    if (error.status) return send(res, error.status, { error: error.message });
    console.error("[auth]", error);
    return send(res, 500, { error: "Erro interno. Tente de novo." });
  }
}).listen(PORT, "0.0.0.0", () => console.log(`[auth] ouvindo na porta ${PORT} (${APP_URL})`));
