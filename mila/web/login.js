/* Mila — login, primeiro acesso (convite do master), convite/redefinição e "esqueci a senha". */
(function () {
  "use strict";
  var api = window.milaApi;
  var msg = document.querySelector("[data-msg]");
  var title = document.getElementById("auth-title"), sub = document.getElementById("auth-sub"), eyebrow = document.getElementById("auth-eyebrow");
  var views = Array.prototype.slice.call(document.querySelectorAll("[data-view]"));
  var COPY = {
    login: ["Painel", "Entrar na Mila", "Use o e-mail e a senha da sua conta."],
    first: ["Primeiro acesso", "Vamos criar o master", "A Mila ainda não tem usuários. O master é a conta que cria usuários e define o status de cada um."],
    convite: ["Convite", "Crie seu acesso", "Defina seu nome e uma senha para entrar na Mila."],
    redefinir: ["Senha", "Crie uma nova senha", "Depois de salvar, as outras sessões abertas desta conta são encerradas."],
    forgot: ["Senha", "Redefinir a senha", "Enviaremos um link de uso único, válido por 30 minutos."]
  };
  var setupKind = null, setupToken = null;

  function say(text, kind) { msg.textContent = text || ""; msg.dataset.kind = kind || ""; }
  function show(name) {
    var view = name === "convite" || name === "redefinir" ? "setup" : name;
    views.forEach(function (v) { v.hidden = v.dataset.view !== view; });
    var c = COPY[name]; eyebrow.textContent = c[0]; title.textContent = c[1]; sub.textContent = c[2];
    document.querySelectorAll('[data-only="convite"]').forEach(function (el) { el.hidden = name !== "convite"; });
    say("");
    var first = document.querySelector('[data-view="' + view + '"] input:not([hidden])');
    if (first && document.activeElement !== document.body) first.focus();
  }
  function busy(form, on) {
    var b = form.querySelector(".auth-submit");
    b.disabled = on; b.setAttribute("aria-busy", String(on));
  }
  function fail(form, err) {
    say(err.message, "error");
    var field = err.field && form.querySelector('[name="' + err.field + '"]');
    if (field) { field.setAttribute("aria-invalid", "true"); field.focus(); }
  }

  // Link do e-mail: #convite=TOKEN ou #redefinir=TOKEN. O token sai da barra de endereço logo após a leitura.
  var m = location.hash.match(/^#(convite|redefinir)=([A-Za-z0-9_-]{20,})$/);
  if (m) {
    setupKind = m[1]; setupToken = m[2];
    history.replaceState(null, "", location.pathname);
    show(setupKind);
  } else {
    api("GET", "/api/auth/me").then(function () { location.replace("painel.html"); }).catch(function () {
      return api("GET", "/api/auth/state").then(function (s) { show(s.needs_setup ? "first" : "login"); });
    }).catch(function () { show("login"); say("Não foi possível falar com o servidor agora.", "error"); });
  }

  document.addEventListener("click", function (e) {
    var go = e.target.closest("[data-go]");
    if (go) show(go.dataset.go);
  });
  document.addEventListener("input", function (e) { e.target.removeAttribute("aria-invalid"); if (e.target.form && e.target.form.dataset.view === "setup") rules(); });

  function rules() {
    var f = document.querySelector('[data-view="setup"]');
    var pw = f.password.value;
    var set = function (r, ok) { f.querySelector('[data-rule="' + r + '"]').dataset.ok = ok ? "1" : ""; };
    set("len", pw.length >= 12);
    set("match", pw.length > 0 && pw === f.confirm.value);
  }

  document.querySelector('[data-view="login"]').addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.currentTarget;
    if (!f.email.value || !f.password.value) return say("Preencha e-mail e senha.", "error");
    busy(f, true);
    api("POST", "/api/auth/login", { email: f.email.value, password: f.password.value })
      .then(function () { location.replace("painel.html"); })
      .catch(function (err) { f.password.value = ""; fail(f, err); })
      .finally(function () { busy(f, false); });
  });

  document.querySelector('[data-view="first"]').addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.currentTarget;
    busy(f, true);
    api("POST", "/api/auth/bootstrap", {})
      .then(function () { say("Convite enviado ao e-mail do master. Abra o link para criar a conta.", "ok"); })
      .catch(function (err) { if (err.status === 409) show("login"); fail(f, err); })
      .finally(function () { busy(f, false); });
  });

  document.querySelector('[data-view="setup"]').addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.currentTarget;
    if (setupKind === "convite" && !f.name.value.trim()) return fail(f, { message: "Informe seu nome.", field: "name" });
    if (f.password.value.length < 12) return fail(f, { message: "Use pelo menos 12 caracteres.", field: "password" });
    if (f.password.value !== f.confirm.value) return fail(f, { message: "As senhas não conferem.", field: "confirm" });
    busy(f, true);
    api("POST", "/api/auth/setup", { token: setupToken, name: f.name.value, password: f.password.value })
      .then(function () { location.replace("painel.html"); })
      .catch(function (err) { fail(f, err); })
      .finally(function () { busy(f, false); });
  });

  document.querySelector('[data-view="forgot"]').addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.currentTarget;
    if (!f.email.checkValidity() || !f.email.value) return fail(f, { message: "Informe um e-mail válido.", field: "email" });
    busy(f, true);
    api("POST", "/api/auth/forgot", { email: f.email.value })
      .then(function () { say("Se houver uma conta ativa com esse e-mail, o link chega em instantes.", "ok"); })
      .catch(function (err) { fail(f, err); })
      .finally(function () { busy(f, false); });
  });
})();
