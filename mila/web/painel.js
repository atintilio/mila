/* Mila — painel: sessão atual e gestão de usuários. O servidor valida toda permissão; aqui só escondemos o que não se aplica. */
(function () {
  "use strict";
  var api = window.milaApi;
  var LABEL = { master: "Master", super_admin: "Super admin", user: "Usuário" };
  var NOTE = {
    master: "Você é o master: convida usuários, define papéis e o status de cada conta. Sua conta não pode ser excluída nem alterada por ninguém.",
    super_admin: "Você é super admin: convida usuários e gerencia contas de usuário. O master e outros super admins ficam fora do seu alcance.",
    user: "Sua conta está ativa."
  };
  var msg = document.querySelector("[data-msg]");
  var me = null;
  var say = function (t, kind) { msg.textContent = t || ""; msg.dataset.kind = kind || ""; };
  var el = function (tag, props, kids) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { if (k === "text") n.textContent = props[k]; else n.setAttribute(k, props[k]); });
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  };
  var when = function (iso) { return iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "Nunca"; };

  // Espelho das regras do servidor (src/policy.js), só para a interface.
  function can(action, t) {
    var M = me.role === "master", S = me.role === "super_admin";
    if (action === "status" || action === "role") return M && t.role !== "master";
    if (action === "delete") return t.role !== "master" && (M || (S && t.role === "user"));
    return false;
  }

  function row(u) {
    var actions = el("td", { class: "acts" });
    if (can("status", u)) {
      var next = u.status === "active" ? "suspended" : "active";
      var b = el("button", { type: "button", class: "chip-btn", text: u.status === "active" ? "Suspender" : "Reativar", "aria-label": (u.status === "active" ? "Suspender " : "Reativar ") + u.name });
      b.addEventListener("click", function () { act("PATCH", u, { status: next }, (next === "suspended" ? "Conta suspensa: " : "Conta reativada: ") + u.name); });
      actions.appendChild(b);
    }
    if (can("delete", u) && u.id !== me.id) {
      var d = el("button", { type: "button", class: "chip-btn danger", text: "Excluir", "aria-label": "Excluir " + u.name });
      d.addEventListener("click", function () {
        if (window.confirm("Excluir " + u.name + " (" + u.email + ")? Isso não pode ser desfeito.")) act("DELETE", u, null, "Usuário excluído: " + u.name);
      });
      actions.appendChild(d);
    }
    var roleCell = el("td");
    if (can("role", u)) {
      var sel = el("select", { "aria-label": "Papel de " + u.name });
      ["super_admin", "user"].forEach(function (r) { var o = el("option", { value: r, text: LABEL[r] }); if (r === u.role) o.selected = true; sel.appendChild(o); });
      sel.addEventListener("change", function () { act("PATCH", u, { role: sel.value }, "Papel atualizado: " + u.name); });
      roleCell.appendChild(sel);
    } else roleCell.appendChild(el("span", { class: "badge badge-" + u.role, text: LABEL[u.role] }));
    return el("tr", {}, [
      el("td", {}, [el("strong", { text: u.name }), el("small", { text: u.email })]),
      roleCell,
      el("td", {}, [el("span", { class: "state state-" + u.status, text: u.status === "active" ? "Ativo" : "Suspenso" })]),
      el("td", { text: when(u.last_login_at) }),
      actions
    ]);
  }

  function act(method, u, body, okText) {
    api(method, "/api/users/" + u.id, body).then(function () { say(okText, "ok"); load(); }).catch(function (e) { say(e.message, "error"); load(); });
  }

  function load() {
    return api("GET", "/api/users").then(function (data) {
      var tbody = document.querySelector("[data-users]");
      tbody.replaceChildren.apply(tbody, data.users.map(row));
      var list = document.querySelector("[data-invites]");
      list.replaceChildren.apply(list, data.invites.map(function (i) {
        return el("li", {}, [el("span", { text: i.email }), el("small", { text: LABEL[i.role] + " · expira " + when(i.expires_at) })]);
      }));
      document.querySelector("[data-invites-title]").hidden = !data.invites.length;
    });
  }

  api("GET", "/api/auth/me").then(function (r) {
    me = r.user;
    document.querySelector("[data-me]").hidden = false;
    document.querySelector("[data-me-name]").textContent = me.name;
    document.querySelector("[data-me-role]").textContent = LABEL[me.role];
    document.querySelector("[data-me-first]").textContent = me.name.split(" ")[0];
    document.querySelector("[data-role-note]").textContent = NOTE[me.role];
    if (me.role === "master" || me.role === "super_admin") {
      document.querySelectorAll("[data-admin]").forEach(function (s) { s.hidden = false; });
      var sel = document.getElementById("inv-role");
      (me.role === "master" ? ["user", "super_admin"] : ["user"]).forEach(function (r) { sel.appendChild(el("option", { value: r, text: LABEL[r] })); });
      return load();
    }
  }).catch(function () { location.replace("login.html"); })
    .finally(function () { document.getElementById("conteudo").setAttribute("aria-busy", "false"); });

  document.querySelector("[data-invite]").addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.currentTarget, b = f.querySelector(".auth-submit");
    if (!f.email.checkValidity() || !f.email.value) { say("Informe um e-mail válido.", "error"); f.email.focus(); return; }
    b.disabled = true;
    api("POST", "/api/users", { email: f.email.value, role: f.role.value })
      .then(function () { say("Convite enviado para " + f.email.value + ".", "ok"); f.reset(); return load(); })
      .catch(function (err) { say(err.message, "error"); })
      .finally(function () { b.disabled = false; });
  });

  document.querySelector("[data-logout]").addEventListener("click", function () {
    api("POST", "/api/auth/logout", {}).finally(function () { location.replace("login.html"); });
  });
})();
