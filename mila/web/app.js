/* Mila — movimento da landing: Lenis (scroll suave) + GSAP/ScrollTrigger.
   Sem GSAP ou com prefers-reduced-motion, a página fica estática e completa. */
(function () {
  "use strict";

  var root = document.documentElement;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ok = typeof window.gsap !== "undefined" && typeof window.ScrollTrigger !== "undefined";
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };

  wireForm();

  if (!ok || reduce) { root.classList.remove("motion"); window.milaReady = true; wireNav(null); return; }
  window.milaReady = true;
  gsap.registerPlugin(ScrollTrigger);

  /* ---------- Lenis ligado ao ticker do GSAP ---------- */
  var lenis = null;
  if (typeof window.Lenis !== "undefined") {
    lenis = new Lenis({ duration: 1.15, smoothWheel: true });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(function (t) { lenis.raf(t * 1000); });
    gsap.ticker.lagSmoothing(0);
  }
  wireNav(lenis);

  /* ---------- Hero: máscara de linhas, entrada dos cards, parallax ---------- */
  gsap.timeline({ defaults: { ease: "expo.out" } })
    .to(".hero [data-mask] .ln > span", { y: 0, duration: 1.4, stagger: 0.11 }, 0.15)
    .fromTo(".hero [data-rise]", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 1, stagger: 0.08 }, 0.55)
    .fromTo(".hcard", { opacity: 0, y: 40, scale: 0.94 }, { opacity: 1, y: 0, scale: 1, duration: 1.2, stagger: 0.12 }, 0.8);

  var heroST = { trigger: ".hero", start: "top top", end: "bottom top", scrub: true };
  gsap.to(".hero-copy", { yPercent: -18, opacity: 0.2, ease: "none", scrollTrigger: heroST });
  gsap.to("[data-hero-bg]", { yPercent: 22, scale: 1.08, ease: "none", scrollTrigger: heroST });
  $$("[data-float]").forEach(function (el, i) {
    gsap.to(el, { yPercent: -40 - i * 35, ease: "none", scrollTrigger: heroST });
  });

  /* ---------- Títulos com máscara fora do hero ---------- */
  $$("[data-mask]").forEach(function (h) {
    if (h.closest(".hero")) return;
    gsap.to($$(".ln > span", h), {
      y: 0, duration: 1.2, stagger: 0.1, ease: "expo.out",
      scrollTrigger: { trigger: h, start: "top 85%" }
    });
  });
  $$("[data-reveal]").forEach(function (el) {
    gsap.fromTo(el, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 1, ease: "power3.out", scrollTrigger: { trigger: el, start: "top 88%" } });
  });

  /* ---------- Manifesto: seção fixada, palavras acendem em sequência ---------- */
  var words = $("[data-words]");
  if (words) {
    var text = words.textContent.trim();
    words.textContent = "";
    text.split(/\s+/).forEach(function (w, i) {
      var sp = document.createElement("span");
      sp.className = "w"; sp.textContent = w;
      if (i) words.appendChild(document.createTextNode(" "));
      words.appendChild(sp);
    });
    var ws = $$(".w", words);
    gsap.timeline({ scrollTrigger: { trigger: "[data-manifesto]", start: "top top", end: "+=140%", pin: ".manifesto-pin", scrub: 0.6 } })
      .to(ws, { color: "#f6efe6", stagger: 0.1, ease: "none" })
      .to(ws.slice(-8), { color: "#ffc77d", stagger: 0.1, ease: "none" }, ">-0.4");
  }

  /* ---------- Capacidades: cards entram com escala, desfoque e brilho no ponteiro ---------- */
  ScrollTrigger.batch("[data-card]", {
    start: "top 88%",
    onEnter: function (els) {
      gsap.fromTo(els, { opacity: 0, y: 60, scale: 0.96, filter: "blur(8px)" },
        { opacity: 1, y: 0, scale: 1, filter: "blur(0px)", duration: 1.1, stagger: 0.09, ease: "expo.out", clearProps: "filter,transform" });
    }
  });
  $$(".cell").forEach(function (c) {
    c.addEventListener("pointermove", function (e) {
      var r = c.getBoundingClientRect();
      c.style.setProperty("--mx", (e.clientX - r.left) + "px");
      c.style.setProperty("--my", (e.clientY - r.top) + "px");
    });
  });

  var mm = gsap.matchMedia();

  /* ---------- Fluxo (desktop): fixado; passo ativo e barra seguem o scroll ---------- */
  mm.add("(min-width: 961px)", function () {
    var flow = $("[data-flow]"), items = $$("[data-flow-item]"), cards = $$("[data-flow-card]");
    flow.classList.add("is-pinned");
    var current = -1;
    var show = function (i) {
      if (i === current) return;
      items.forEach(function (it, k) { it.classList.toggle("is-active", k === i); });
      cards.forEach(function (c, k) {
        if (k === i) gsap.fromTo(c, { autoAlpha: 0, y: 30 }, { autoAlpha: 1, y: 0, duration: 0.7, ease: "expo.out", overwrite: true });
        else gsap.to(c, { autoAlpha: 0, y: k < i ? -30 : 30, duration: 0.4, overwrite: true });
      });
      current = i;
    };
    show(0);
    ScrollTrigger.create({
      trigger: flow, start: "top top", end: "+=" + cards.length * 70 + "%", pin: ".flow-pin", scrub: true,
      onUpdate: function (s) {
        gsap.set("[data-flow-bar]", { scaleX: 0.25 + s.progress * 0.75 });
        show(Math.min(cards.length - 1, Math.floor(s.progress * cards.length)));
      }
    });
    return function () { flow.classList.remove("is-pinned"); gsap.set(cards, { clearProps: "all" }); };
  });

  /* ---------- Outbox: painel cresce, fundo esquenta, linhas acendem ---------- */
  gsap.fromTo("[data-outbox-panel]", { scale: 0.86, rotateX: 12, opacity: 0.4 },
    { scale: 1, rotateX: 0, opacity: 1, ease: "none", transformPerspective: 1200,
      scrollTrigger: { trigger: "[data-outbox]", start: "top 80%", end: "center 55%", scrub: 0.5 } });
  gsap.timeline({ scrollTrigger: { trigger: "[data-outbox]", start: "top 70%", end: "bottom 30%", scrub: true } })
    .fromTo("[data-outbox]", { backgroundColor: "#060403" }, { backgroundColor: "#170d06", ease: "none" })
    .to("[data-outbox]", { backgroundColor: "#060403", ease: "none" });
  gsap.fromTo("[data-ob-row]", { opacity: 0, x: -24 }, { opacity: 1, x: 0, stagger: 0.15, duration: 0.8, ease: "expo.out",
    scrollTrigger: { trigger: "[data-outbox-panel]", start: "top 70%" } });
  gsap.fromTo("[data-ob-bar]", { scaleX: 0 }, { scaleX: 1, duration: 1.6, ease: "expo.out", scrollTrigger: { trigger: "[data-outbox-panel]", start: "top 60%" } });

  /* ---------- Memória (desktop): trilha horizontal fixada ---------- */
  mm.add("(min-width: 961px)", function () {
    var mem = $("[data-memory]"), track = $("[data-track]");
    mem.classList.add("is-pinned");
    var dist = function () { return Math.max(0, track.scrollWidth - window.innerWidth + 80); };
    gsap.to(track, {
      x: function () { return -dist(); }, ease: "none",
      scrollTrigger: { trigger: mem, start: "top top", end: function () { return "+=" + dist(); }, pin: ".memory-pin", scrub: 0.6, invalidateOnRefresh: true }
    });
    return function () { mem.classList.remove("is-pinned"); gsap.set(track, { clearProps: "transform" }); };
  });
  mm.add("(max-width: 960px)", function () {
    gsap.utils.toArray(".mem").forEach(function (m) {
      gsap.fromTo(m, { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: 0.9, ease: "expo.out", scrollTrigger: { trigger: m, start: "top 90%" } });
    });
  });

  /* ---------- CTA final: brilho cresce com o scroll ---------- */
  gsap.fromTo("[data-final-glow]", { scale: 0.5, opacity: 0.3 }, { scale: 1.1, opacity: 1, ease: "none",
    scrollTrigger: { trigger: "[data-final]", start: "top bottom", end: "center center", scrub: true } });

  /* ---------- Progresso global e índice lateral ---------- */
  gsap.to("[data-progress]", { scaleX: 1, ease: "none", scrollTrigger: { start: 0, end: "max", scrub: 0.3 } });
  gsap.to("[data-index-fill]", { scaleY: 1, ease: "none", scrollTrigger: { start: 0, end: "max", scrub: 0.3 } });

  window.addEventListener("load", function () { ScrollTrigger.refresh(); });

  /* ================= utilitários sem dependência de GSAP ================= */

  function wireNav(lenisInst) {
    var nav = $("[data-nav]"), index = $("[data-index]");
    if (!nav) return;

    // Fundo, ocultar ao descer e mostrar ao subir; índice lateral aparece após o hero.
    {
      var last = 0;
      var onScroll = function () {
        var y = window.scrollY;
        nav.classList.toggle("is-scrolled", y > 40);
        nav.classList.toggle("is-hidden", y > 600 && y > last && !nav.contains(document.activeElement));
        if (index) index.classList.toggle("is-on", y > window.innerHeight * 0.8);
        last = y;
      };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();

      // Seção atual destacada no menu e no índice.
      var links = $$(".nav-pill a, [data-index-link]");
      if ("IntersectionObserver" in window) {
        var io = new IntersectionObserver(function (entries) {
          entries.forEach(function (en) {
            if (!en.isIntersecting) return;
            var id = "#" + en.target.id;
            links.forEach(function (a) {
              var on = a.getAttribute("href") === id;
              a.classList.toggle("is-current", on);
              if (on) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
            });
          });
        }, { rootMargin: "-45% 0px -50% 0px" });
        ["manifesto", "capacidades", "fluxo", "outbox", "memoria", "contato"].forEach(function (id) {
          var s = document.getElementById(id); if (s) io.observe(s);
        });
      }
    }

    // Âncoras: rolagem suave via Lenis quando disponível; foco vai para a seção (teclado/leitor de tela).
    $$('a[href^="#"]').forEach(function (a) {
      a.addEventListener("click", function (e) {
        var id = a.getAttribute("href"), t = id.length > 1 && document.querySelector(id);
        if (!t) return;
        e.preventDefault();
        if (lenisInst) lenisInst.scrollTo(t, { offset: 0 });
        else t.scrollIntoView({ behavior: reduce ? "auto" : "smooth" });
        t.setAttribute("tabindex", "-1"); t.focus({ preventScroll: true });
      });
    });
  }

  function wireForm() {
    var form = $("[data-form]");
    if (!form) return;
    var input = $("input", form), msg = $(".form-msg", form);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (!input.checkValidity()) {
        input.setAttribute("aria-invalid", "true");
        msg.textContent = "Informe um e-mail válido, como voce@empresa.com.br.";
        input.focus();
        return;
      }
      input.removeAttribute("aria-invalid");
      // shortcut: o pedido ainda não é enviado a nenhum backend; ligar a um endpoint de leads quando existir.
      msg.textContent = "Recebemos. A gente responde em até um dia útil.";
      form.reset();
    });
  }
})();
