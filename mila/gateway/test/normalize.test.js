import { test } from "node:test";
import assert from "node:assert/strict";
import { normalizeSellbird, normalizeWa } from "../src/normalize.js";

test("normaliza resposta Sellbird com id estável", () => {
  const event = normalizeSellbird({ id: "reply-1", from: "ana@acme.com", company_domain: "https://www.acme.com/x", text: "Olá" });
  assert.equal(event.channel, "email"); assert.equal(event.company_domain, "acme.com"); assert.equal(event.content, "Olá"); assert.match(event.event_id, /^[0-9a-f-]{36}$/);
});
test("ignora grupos WA e normaliza mensagem individual", () => {
  assert.equal(normalizeWa({ event: "message.received", data: { isGroup: true } }), null);
  const event = normalizeWa({ event: "message.received", sessionId: "s1", data: { key: { id: "m1" }, from: "5511999999999@s.whatsapp.net", content: "Oi" } });
  assert.equal(event.channel, "whatsapp"); assert.equal(event.person_phone, "+5511999999999");
});
