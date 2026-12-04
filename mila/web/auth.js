/* Mila — utilitários do login e do painel: chamadas à API e botão mostrar/ocultar senha. */
(function () {
  "use strict";
  window.milaApi = async function (method, url, body) {
    var res = await fetch(url, {
      method: method,
      credentials: "same-origin",
      headers: body ? { "content-type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined
    });
    var data = {};
    try { data = await res.json(); } catch (e) { /* resposta sem JSON */ }
    if (!res.ok) { var err = new Error(data.error || "Algo deu errado. Tente de novo."); err.status = res.status; err.field = data.field; throw err; }
    return data;
  };

  document.addEventListener("click", function (e) {
    var b = e.target.closest(".pw-toggle");
    if (!b) return;
    var input = document.getElementById(b.getAttribute("aria-controls"));
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    b.setAttribute("aria-pressed", String(show));
    b.textContent = show ? "Ocultar" : "Mostrar";
  });
})();
