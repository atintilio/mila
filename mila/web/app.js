/* Mila — movimento: Lenis (scroll suave) + GSAP/ScrollTrigger (revelações, texto, processo).
   Respeita prefers-reduced-motion. Sem dependências além de GSAP e Lenis. */
(function () {
  "use strict";

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var hasGsap = typeof window.gsap !== "undefined";
  var hasST = hasGsap && typeof window.ScrollTrigger !== "undefined";
  var hasLenis = typeof window.Lenis !== "undefined";

  if (!hasGsap) {
    document.documentElement.classList.add("no-js");
    return;
  }

  gsap.registerPlugin(ScrollTrigger);

  /* ---------- Scroll suave (Lenis) ligado ao ticker do GSAP ---------- */
  var lenis = null;
  if (hasLenis && !reduce) {
    lenis = new Lenis({ duration: 1.2, easing: function (t) { return Math.min(1, 1.001 - Math.pow(2, -10 * t)); }, smoothWheel: true });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(function (time) { lenis.raf(time * 1000); });
    gsap.ticker.lagSmoothing(0);
  }

  /* ---------- Entrada do hero ---------- */
  if (!reduce) {
    // Estado inicial definido só pelo GSAP (evita somar transform do CSS); o título sobe linha a linha.
    gsap.set(".hero-title .line > span", { yPercent: 105 });
    gsap.timeline({ defaults: { ease: "power4.out" } })
      .to(".hero-title .line > span", { yPercent: 0, duration: 1.3, stagger: 0.12 }, 0.1)
      .to("[data-hero-rise]", { opacity: 1, y: 0, duration: 0.9, stagger: 0.08 }, 0.5);
  } else {
    gsap.set("[data-hero-rise]", { opacity: 1, y: 0 });
  }

  /* ---------- Parallax suave da placa do hero ---------- */
  if (!reduce && hasST) {
    gsap.to("[data-hero-plate]", {
      yPercent: -12, ease: "none",
      scrollTrigger: { trigger: ".hero", start: "top top", end: "bottom top", scrub: 0.6 }
    });
  }

  /* ---------- Revelação de blocos ([data-reveal]) ---------- */
  if (!reduce && hasST) {
    gsap.utils.toArray("[data-reveal]").forEach(function (el) {
      gsap.to(el, {
        opacity: 1, y: 0, duration: 1, ease: "power3.out",
        scrollTrigger: { trigger: el, start: "top 86%", toggleActions: "play none none none" }
      });
    });
  } else {
    gsap.set("[data-reveal]", { opacity: 1, y: 0 });
  }

  /* ---------- Processo: passos acendem e a barra avança ---------- */
  var processEl = document.querySelector("[data-process]");
  if (processEl && hasST && !reduce) {
    var steps = gsap.utils.toArray("[data-step]");
    steps.forEach(function (step, i) {
      ScrollTrigger.create({
        trigger: step, start: "top 55%", end: "bottom 45%",
        onToggle: function (self) { if (self.isActive) { steps.forEach(function (s) { s.classList.remove("is-active"); }); step.classList.add("is-active"); } }
      });
    });
    gsap.to("[data-process-bar]", {
      scaleX: 1, ease: "none",
      scrollTrigger: { trigger: processEl, start: "top 60%", end: "bottom 60%", scrub: 0.4 }
    });
    steps[0].classList.add("is-active");
  } else {
    gsap.utils.toArray("[data-step]").forEach(function (s) { s.classList.add("is-active"); });
  }

  /* ---------- Cards de recurso: brilho que segue o ponteiro ---------- */
  if (!reduce) {
    gsap.utils.toArray(".feature").forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        var r = card.getBoundingClientRect();
        card.style.setProperty("--mx", ((e.clientX - r.left) / r.width * 100) + "%");
        card.style.setProperty("--my", ((e.clientY - r.top) / r.height * 100) + "%");
      });
    });
  }

  /* ---------- Cursor personalizado com rótulo em elementos interativos ---------- */
  var cursor = document.querySelector(".cursor");
  if (cursor && !reduce && window.matchMedia("(pointer: fine)").matches) {
    var label = cursor.querySelector(".cursor-label");
    var xTo = gsap.quickTo(cursor, "x", { duration: 0.35, ease: "power3" });
    var yTo = gsap.quickTo(cursor, "y", { duration: 0.35, ease: "power3" });
    window.addEventListener("pointermove", function (e) {
      cursor.classList.add("is-on");
      xTo(e.clientX); yTo(e.clientY);
    });
    document.querySelectorAll("a, button, .feature, input").forEach(function (el) {
      el.addEventListener("pointerenter", function () {
        cursor.classList.add("is-hover");
        label.textContent = el.matches(".feature") ? "Ver" : "";
      });
      el.addEventListener("pointerleave", function () { cursor.classList.remove("is-hover"); label.textContent = ""; });
    });
  }

  /* ---------- Navegação: fundo ao rolar ---------- */
  var nav = document.querySelector("[data-nav]");
  if (nav) {
    var onScroll = function () { nav.classList.toggle("is-scrolled", window.scrollY > 40); };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* ---------- Links âncora com scroll suave via Lenis ---------- */
  document.querySelectorAll('a[href^="#"]').forEach(function (a) {
    a.addEventListener("click", function (e) {
      var id = a.getAttribute("href");
      if (id.length < 2) return;
      var target = document.querySelector(id);
      if (!target) return;
      e.preventDefault();
      if (lenis) lenis.scrollTo(target, { offset: -20 });
      else target.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    });
  });

  if (hasST) {
    window.addEventListener("load", function () { ScrollTrigger.refresh(); });
  }
})();
