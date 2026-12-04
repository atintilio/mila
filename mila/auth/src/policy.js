// Regras puras (sem banco): senhas, tokens e permissões por papel. Testadas em test/policy.test.js.
import crypto from "node:crypto";

export const ROLES = ["master", "super_admin", "user"];

// scrypt: N=2^15, r=8, p=1 (~32 MiB por hash). Formato versionado para permitir subir o custo depois.
const N = 1 << 15, R = 8, P = 1, KEYLEN = 64, MAXMEM = 64 * 1024 * 1024;

export function hashPassword(password) {
  const salt = crypto.randomBytes(16);
  const key = crypto.scryptSync(password, salt, KEYLEN, { N, r: R, p: P, maxmem: MAXMEM });
  return `scrypt$${N}$${R}$${P}$${salt.toString("base64")}$${key.toString("base64")}`;
}

export function verifyPassword(password, stored) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 6 || parts[0] !== "scrypt") return false;
  const [, n, r, p, saltB64, keyB64] = parts;
  const expected = Buffer.from(keyB64, "base64");
  const key = crypto.scryptSync(String(password), Buffer.from(saltB64, "base64"), expected.length, { N: +n, r: +r, p: +p, maxmem: MAXMEM });
  return crypto.timingSafeEqual(key, expected);
}

// Hash descartável para e-mails inexistentes: o login leva o mesmo tempo com ou sem conta.
export const DUMMY_HASH = hashPassword(crypto.randomBytes(18).toString("base64"));

const COMMON = new Set([
  "123456789012", "senha1234567", "senhasenha12", "qwertyuiop12", "password1234", "passwordpassword",
  "mudar1234567", "admin1234567", "administrador", "minhasenha123", "brasil123456", "abcdefghijkl",
  "iloveyou1234", "welcome12345", "letmein12345", "trocar123456", "mila12345678", "argusprime123",
]);

// Política: 12 a 128 caracteres (frases-senha são bem-vindas), sem conter o e-mail e fora das senhas comuns.
export function passwordProblem(password, email = "") {
  if (typeof password !== "string") return "Informe uma senha.";
  if (password.length < 12) return "Use pelo menos 12 caracteres. Uma frase curta funciona bem.";
  if (password.length > 128) return "Use no máximo 128 caracteres.";
  const lower = password.toLowerCase();
  const local = String(email).toLowerCase().split("@")[0];
  if (local.length >= 3 && lower.includes(local)) return "A senha não pode conter o seu e-mail.";
  if (COMMON.has(lower) || new Set(lower).size < 5) return "Essa senha é fácil de adivinhar. Escolha outra.";
  return null;
}

export const newToken = () => crypto.randomBytes(32).toString("base64url");
export const sha256 = (value) => crypto.createHash("sha256").update(String(value)).digest("hex");

export function normalizeEmail(value) {
  const email = String(value || "").trim().toLowerCase();
  return /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/.test(email) ? email : null;
}

/**
 * Pode `actor` fazer `action` em `target`?
 * - master: convida super_admin e user; define status e papel de qualquer um, menos de si; exclui qualquer um, menos o master.
 * - super_admin: convida user; edita nome e exclui apenas contas user; nunca toca no master.
 * - user: só o próprio nome.
 * O master nunca é excluído nem tem papel/status alterados (reforçado por trigger no banco).
 */
export function can(actor, action, target = {}, change = {}) {
  if (!actor || actor.status !== "active") return false;
  const isMaster = actor.role === "master", isSuper = actor.role === "super_admin";
  const self = target.id && target.id === actor.id;
  switch (action) {
    case "list": return isMaster || isSuper;
    case "invite":
      return (isMaster && (change.role === "super_admin" || change.role === "user")) || (isSuper && change.role === "user");
    case "rename": return Boolean(self) || isMaster || (isSuper && target.role === "user");
    case "set_status": return isMaster && target.role !== "master";
    case "set_role": return isMaster && target.role !== "master" && (change.role === "super_admin" || change.role === "user");
    case "delete": return target.role !== "master" && (isMaster || (isSuper && target.role === "user"));
    default: return false;
  }
}
