import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { createPool, createHandler, isAuthorized, validateNote, validateSummary } from "../src/server.js";

const DB = process.env.LOREN_TEST_DATABASE_URL;
const KEY = "k".repeat(40);
const EV1 = "11111111-1111-4111-8111-111111111111";
const EV2 = "22222222-2222-4222-8222-222222222222";

// Testes unitários (sem banco)
test("isAuthorized aceita só o token exato", () => {
  assert.equal(isAuthorized(`Bearer ${KEY}`, KEY), true);
  assert.equal(isAuthorized(`Bearer ${"x".repeat(40)}`, KEY), false);
  assert.equal(isAuthorized(undefined, KEY), false);
  assert.equal(isAuthorized(`Basic ${KEY}`, KEY), false);
});

test("validateNote rejeita kind inválido, texto vazio e UUID ruim", () => {
  assert.ok(validateNote({ kind: "x", text: "a" }));
  assert.ok(validateNote({ kind: "note", text: "   " }));
  assert.ok(validateNote({ kind: "note", text: "a", source_event_id: "nope" }));
  assert.equal(validateNote({ kind: "decision", text: "fechar até sexta", source_event_id: EV1 }), null);
});

test("validateSummary limita tamanho", () => {
  assert.ok(validateSummary({ summary: "x".repeat(20001) }));
  assert.equal(validateSummary({ summary: "ok" }), null);
});

// Testes de integração (precisam do PostgreSQL com as migrações aplicadas)
if (!DB) {
  test("integração pulada: defina LOREN_TEST_DATABASE_URL", { skip: true }, () => {});
} else {
  let pool, server, base;
  const call = async (method, path, body, auth = `Bearer ${KEY}`) => {
    const res = await fetch(base + path, {
      method,
      headers: { "content-type": "application/json", ...(auth ? { authorization: auth } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json() };
  };

  before(async () => {
    pool = createPool(DB);
    await pool.query("TRUNCATE account_summary_versions, account_notes, account_memory CASCADE");
    server = http.createServer(createHandler(pool, KEY));
    await new Promise((r) => server.listen(0, "127.0.0.1", r));
    base = `http://127.0.0.1:${server.address().port}`;
  });

  after(async () => {
    await new Promise((r) => server.close(r));
    await pool.end();
  });

  test("health responde sem auth", async () => {
    const r = await call("GET", "/health", null, null);
    assert.equal(r.status, 200);
  });

  test("rotas exigem token", async () => {
    const r = await call("GET", "/api/memory/acme.com.br", null, null);
    assert.equal(r.status, 401);
  });

  test("conta nova vem vazia", async () => {
    const r = await call("GET", "/api/memory/acme.com.br");
    assert.equal(r.status, 200);
    assert.equal(r.body.summary, "");
    assert.deepEqual(r.body.notes, []);
  });

  test("nota é gravada e o mesmo evento não duplica", async () => {
    const a = await call("POST", "/api/memory/acme.com.br/notes", { kind: "interaction", text: "Ana pediu demo", source_event_id: EV1 });
    assert.equal(a.status, 201);
    assert.equal(a.body.inserted, true);
    const b = await call("POST", "/api/memory/acme.com.br/notes", { kind: "interaction", text: "Ana pediu demo", source_event_id: EV1 });
    assert.equal(b.status, 200);
    assert.equal(b.body.inserted, false);
    const g = await call("GET", "/api/memory/acme.com.br");
    assert.equal(g.body.notes.length, 1);
  });

  test("notas sem evento de origem são todas gravadas", async () => {
    await call("POST", "/api/memory/acme.com.br/notes", { kind: "objection", text: "Preço alto para o trimestre", person_key: "+5511999990000" });
    await call("POST", "/api/memory/acme.com.br/notes", { kind: "next_step", text: "Enviar proposta até quinta" });
    const g = await call("GET", "/api/memory/acme.com.br");
    assert.equal(g.body.notes.length, 3);
    assert.equal(g.body.notes[0].kind, "next_step");
  });

  test("resumo é substituído e a versão anterior fica guardada", async () => {
    const r1 = await call("PUT", "/api/memory/acme.com.br/summary", { summary: "v1: decisor é o CFO" });
    assert.equal(r1.status, 200);
    const r2 = await call("PUT", "/api/memory/acme.com.br/summary", { summary: "v2: CFO aprovou piloto" });
    assert.equal(r2.status, 200);
    const g = await call("GET", "/api/memory/acme.com.br");
    assert.equal(g.body.summary, "v2: CFO aprovou piloto");
    const v = await pool.query("SELECT summary FROM account_summary_versions WHERE account_key = $1 ORDER BY id", ["acme.com.br"]);
    assert.deepEqual(v.rows.map((x) => x.summary), ["v1: decisor é o CFO"]);
  });

  test("chave de conta com caracteres inválidos é recusada", async () => {
    const r = await call("GET", "/api/memory/" + encodeURIComponent("../etc"));
    assert.equal(r.status, 400);
  });

  test("JSON inválido vira 400", async () => {
    const res = await fetch(base + "/api/memory/outra.com.br/notes", {
      method: "POST",
      headers: { authorization: `Bearer ${KEY}`, "content-type": "application/json" },
      body: "{ruim",
    });
    assert.equal(res.status, 400);
  });

  test("segundo evento de outra conta funciona e é independente", async () => {
    const r = await call("POST", "/api/memory/outra.com.br/notes", { kind: "note", text: "Conta nova", source_event_id: EV2 });
    assert.equal(r.status, 201);
    const g = await call("GET", "/api/memory/acme.com.br");
    assert.equal(g.body.notes.length, 3);
  });
}
