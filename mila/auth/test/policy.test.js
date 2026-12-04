import test from "node:test";
import assert from "node:assert/strict";
import { can, hashPassword, normalizeEmail, passwordProblem, verifyPassword } from "../src/policy.js";

const master = { id: "m", role: "master", status: "active" };
const sup = { id: "s", role: "super_admin", status: "active" };
const user = { id: "u", role: "user", status: "active" };
const other = { id: "u2", role: "user", status: "active" };
const sup2 = { id: "s2", role: "super_admin", status: "active" };

test("hash e verificação de senha", () => {
  const h = hashPassword("uma frase longa de teste");
  assert.match(h, /^scrypt\$32768\$8\$1\$/);
  assert.equal(verifyPassword("uma frase longa de teste", h), true);
  assert.equal(verifyPassword("uma frase longa de testE", h), false);
  assert.equal(verifyPassword("x", "lixo"), false);
});

test("política de senha", () => {
  assert.ok(passwordProblem("curta"));
  assert.ok(passwordProblem("fulano-segura-2026", "fulano@empresa.com.br"));
  assert.ok(passwordProblem("aaaaaaaaaaaaaa"));
  assert.ok(passwordProblem("senha1234567"));
  assert.equal(passwordProblem("café com leite às sete", "a@b.com"), null);
});

test("normalização de e-mail", () => {
  assert.equal(normalizeEmail("  Ana@Empresa.COM.br "), "ana@empresa.com.br");
  assert.equal(normalizeEmail("sem-arroba"), null);
});

test("master: cria, define status e papel, nunca altera nem exclui o master", () => {
  assert.ok(can(master, "invite", {}, { role: "super_admin" }));
  assert.ok(can(master, "invite", {}, { role: "user" }));
  assert.ok(!can(master, "invite", {}, { role: "master" }));
  assert.ok(can(master, "set_status", sup));
  assert.ok(!can(master, "set_status", master));
  assert.ok(can(master, "set_role", user, { role: "super_admin" }));
  assert.ok(!can(master, "set_role", user, { role: "master" }));
  assert.ok(can(master, "delete", sup));
  assert.ok(!can(master, "delete", master));
  assert.ok(can(master, "rename", master));
});

test("super admin: cria users, não toca no master nem em outro super admin, não define status", () => {
  assert.ok(can(sup, "invite", {}, { role: "user" }));
  assert.ok(!can(sup, "invite", {}, { role: "super_admin" }));
  assert.ok(!can(sup, "delete", master));
  assert.ok(!can(sup, "rename", master));
  assert.ok(!can(sup, "set_status", master));
  assert.ok(!can(sup, "set_role", master, { role: "user" }));
  assert.ok(!can(sup, "set_status", user));
  assert.ok(!can(sup, "delete", sup2));
  assert.ok(can(sup, "delete", user));
  assert.ok(can(sup, "rename", user));
  assert.ok(can(sup, "list"));
});

test("user: só o próprio nome; conta suspensa não faz nada", () => {
  assert.ok(can(user, "rename", user));
  assert.ok(!can(user, "rename", other));
  assert.ok(!can(user, "list"));
  assert.ok(!can(user, "invite", {}, { role: "user" }));
  assert.ok(!can({ ...master, status: "suspended" }, "list"));
});
