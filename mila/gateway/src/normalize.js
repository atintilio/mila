import crypto from "node:crypto";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function stableUuid(value) {
  const h = crypto.createHash("sha256").update(value).digest("hex");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-5${h.slice(13, 16)}-${((parseInt(h[16], 16) & 3) | 8).toString(16)}${h.slice(17, 20)}-${h.slice(20, 32)}`;
}
const pick = (...values) => values.find((v) => v !== undefined && v !== null && String(v).trim() !== "");
const text = (value) => value == null ? null : typeof value === "string" ? value : JSON.stringify(value);

export function normalizeSellbird(body) {
  const raw = pick(body.event_id, body.id, body.message_id, body.data?.id);
  if (!raw) throw new Error("event_id ausente");
  const emailRaw = pick(body.lead?.email, body.contact?.email, body.sender?.email, body.from_email, body.from);
  const phoneRaw = pick(body.lead?.phone, body.contact?.phone, body.sender?.phone, body.from_phone);
  const email = emailRaw && String(emailRaw).includes("@") ? String(emailRaw).trim().toLowerCase() : null;
  const digits = phoneRaw ? String(phoneRaw).replace(/@.*$/, "").replace(/\D/g, "") : "";
  const phone = digits.length >= 8 ? `+${digits}` : null;
  if (!email && !phone) throw new Error("contato sem e-mail ou telefone");
  const domainRaw = pick(body.company_domain, body.lead?.company_domain, body.company?.domain);
  const domain = domainRaw ? String(domainRaw).trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0] : null;
  const eventId = UUID_RE.test(String(raw)) ? String(raw).toLowerCase() : stableUuid(`sellbird:${raw}`);
  return { event_id: eventId, channel: "email", event_type: pick(body.event, body.type), company_domain: domain, company_name: domain, person_email: email, person_phone: phone, person_name: pick(body.lead?.name, body.contact?.name, body.sender?.name), content: text(pick(body.text, body.message?.text, body.message, body.body, body.content)), occurred_at: new Date(pick(body.occurred_at, body.received_at, body.timestamp) || Date.now()).toISOString(), account_key: domain || email || phone, raw_payload: body };
}

export function normalizeWa(body) {
  if (body.event !== "message.received" || body.data?.isGroup) return null;
  const msgId = body.data?.key?.id;
  if (!msgId) throw new Error("key.id ausente");
  const from = String(body.data?.from || "");
  const digits = from.replace(/@.*$/, "").replace(/\D/g, "");
  if (digits.length < 8) throw new Error("número de origem inválido");
  return { event_id: stableUuid(`wa-akg:${body.sessionId}:${msgId}`), channel: "whatsapp", event_type: body.event, company_domain: null, company_name: null, person_email: null, person_phone: `+${digits}`, person_name: body.data?.pushName || null, content: text(pick(body.data?.content, body.data?.caption)), occurred_at: new Date(body.timestamp || Date.now()).toISOString(), account_key: `+${digits}`, raw_payload: body };
}

export function validHmac(body, header, secret) {
  const expected = `sha256=${crypto.createHmac("sha256", secret).update(JSON.stringify(body)).digest("hex")}`;
  return Boolean(secret && header && header.length === expected.length && crypto.timingSafeEqual(Buffer.from(header), Buffer.from(expected)));
}
