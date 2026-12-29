(function () {
  document.documentElement.classList.add("js");
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }

  // 1. Шапка и прогресс
  var nav = $(".nav"), bar = $(".progress__bar");
  function onScroll() {
    if (nav) nav.classList.toggle("is-scrolled", window.scrollY > 8);
    if (bar) {
      var max = document.documentElement.scrollHeight - window.innerHeight;
      bar.style.transform = "scaleX(" + (max > 0 ? window.scrollY / max : 0) + ")";
    }
  }
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // 2. Появление при прокрутке. Если загружен GSAP, этим занимается раздел 3
  var useGsap = !!(window.gsap && window.ScrollTrigger);
  if ("IntersectionObserver" in window && !reduce && !useGsap) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("is-visible"); io.unobserve(e.target); }
      });
    }, { threshold: 0.15 });
    $$(".reveal").forEach(function (el) { io.observe(el); });
  } else {
    $$(".reveal").forEach(function (el) { el.classList.add("is-visible"); });
  }

  // 3. Движение первого экрана: GSAP и Lenis (только лендинг, только без reduced-motion)
  var hero = $(".hero");
  if (hero && !reduce && window.gsap && window.ScrollTrigger) {
    gsap.registerPlugin(ScrollTrigger);

    if (window.Lenis) {
      var lenis = new Lenis({ duration: 1.1 });
      lenis.on("scroll", ScrollTrigger.update);
      gsap.ticker.add(function (t) { lenis.raf(t * 1000); });
      gsap.ticker.lagSmoothing(0);
      // Ссылки-якоря шапки едут плавно вместе с Lenis
      $$('a[href^="#"]').forEach(function (a) {
        a.addEventListener("click", function (e) {
          var id = a.getAttribute("href"), target = id.length > 1 ? $(id) : null;
          if (!target) return;
          e.preventDefault();
          lenis.scrollTo(target, { offset: -72 });
        });
      });
    }

    // Вход: слоган и холодильник видны сразу, лампа «включается», наклейка прилипает
    gsap.from(".hero__glow", { opacity: 0, duration: 1.2, ease: "power3.out", clearProps: "opacity" });
    gsap.from(".hero__tag", { y: 28, opacity: 0, duration: 0.7, delay: 0.3, ease: "power3.out" });

    // Глубина: слоган отстаёт, передний план обгоняет. На телефоне слои стоят
    gsap.matchMedia().add("(min-width: 900px)", function () {
      // Помидоры на стыке секций обгоняют фото
      gsap.fromTo(".photo__front", { y: 40 }, {
        y: -24, ease: "none", scrollTrigger: { trigger: ".photo", start: "top bottom", end: "bottom top", scrub: true }
      });
      [[".hero__copy", 36], [".fridge", -20], [".hero__front", -90]].forEach(function (l) {
        gsap.to(l[0], { y: l[1], ease: "none", scrollTrigger: { trigger: hero, start: "top top", end: "bottom top", scrub: true } });
      });
    });

    // Секции: каждый блок поднимается и проявляется, когда доходит до нижней трети экрана
    $$(".reveal").forEach(function (el) {
      el.classList.add("is-visible");
      el.style.transition = "none";
      gsap.from(el, {
        y: 20, opacity: 0, duration: 0.5, ease: "power3.out",
        scrollTrigger: { trigger: el, start: "top 88%", once: true }
      });
    });

    // Три проблемы: по очереди слева направо
    var issues = $$(".issues li");
    if (issues.length) {
      gsap.set(issues, { y: 20, opacity: 0 });
      ScrollTrigger.batch(issues, {
        start: "top 90%", once: true,
        onEnter: function (items) {
          gsap.to(items, { y: 0, opacity: 1, duration: 0.5, ease: "power3.out", stagger: 0.06 });
        }
      });
    }

    // Скриншот чуть плывёт вверх внутри панели, пока её проходишь
    var stage = $(".preview");
    if (stage) {
      gsap.fromTo(".preview__panel", { yPercent: 4 }, {
        yPercent: -4, ease: "none",
        scrollTrigger: { trigger: stage, start: "top bottom", end: "bottom top", scrub: true }
      });
    }

    // Фото в секциях: параллакс внутри рамки (запас 8% задан в CSS)
    $$(".photo__img").forEach(function (img) {
      gsap.fromTo(img, { yPercent: 5 }, {
        yPercent: -5, ease: "none",
        scrollTrigger: { trigger: img.parentElement, start: "top bottom", end: "bottom top", scrub: true }
      });
    });
  }

  // Жёлтая полоса за ключевым словом: один раз при появлении, дальше статична
  $$(".hl--dither").forEach(function (el) {
    if (reduce || !(window.gsap && window.ScrollTrigger)) { el.classList.add("is-marked"); return; }
    ScrollTrigger.create({
      trigger: el, start: "top 90%", once: true,
      onEnter: function () { el.classList.add("is-marked"); }
    });
  });

  // 4. Холодильник по кругу: прокрутка, мышь, палец, стрелки. Кадры делает scripts/render_fridge.py
  var fridge = $(".fridge");
  if (fridge) {
    var FRAMES = 60, TILE_W = 240, TILE_H = 176, COLS = 10;
    var canvas = $("canvas", fridge), ctx = canvas.getContext("2d"), base = fridge.getAttribute("data-frames");
    var frames = [], floor = null, turned = 0, scrolled = 0, shown = -1, queued = false;

    var draw = function () {
      queued = false;
      var want = ((Math.round(turned + scrolled) % FRAMES) + FRAMES) % FRAMES, got = -1;
      // пока грузится не всё, берём ближайший готовый кадр
      for (var d = 0; d <= FRAMES / 2 && got < 0; d++) {
        if (frames[(want + d) % FRAMES]) got = (want + d) % FRAMES;
        else if (frames[(want - d + FRAMES) % FRAMES]) got = (want - d + FRAMES) % FRAMES;
      }
      if (!floor || got < 0 || got === shown) return;
      shown = got;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(floor, (got % COLS) * TILE_W, Math.floor(got / COLS) * TILE_H, TILE_W, TILE_H, 0, 0, canvas.width, canvas.height);
      ctx.drawImage(frames[got], 0, 0);
      canvas.hidden = false;
      fridge.classList.add("is-live");
      var deg = got * 360 / FRAMES, w = fridge.offsetWidth;
      // Распахнутая дверца выступает вправо (0–117°) или влево (178–318°), измерено по кадрам в ширинах корпуса.
      // Чтобы она не ушла за край экрана и не закрыла слоган, холодильник отъезжает назад.
      var right = deg < 117 ? 1.16 + 0.56 * Math.sin(Math.PI * deg / 117) : 1;
      var left = deg > 178 && deg < 318 ? 0.76 * Math.sin(Math.PI * (deg - 178) / 140) : 0;
      var room = (hero.clientWidth - fridge.offsetLeft) / w;
      var size = Math.min(1, (room + 0.1) / (left + right));
      var shift = Math.max(left * size - 0.1, Math.min(0, room - right * size));
      canvas.parentNode.style.transform = "translateX(" + shift * w + "px) scale(" + size + ")";
      fridge.setAttribute("aria-valuenow", deg);
      fridge.setAttribute("aria-valuetext", deg + "°");
      // отвернулся спиной: света на стене меньше
      hero.style.setProperty("--lit", Math.max(0.15, Math.cos(deg * Math.PI / 180)).toFixed(2));
    };
    var redraw = function () { if (!queued) { queued = true; requestAnimationFrame(draw); } };
    var load = function (name, done) {
      var im = new Image();
      im.src = base + "/" + name + ".webp";
      // не загрузился: остаётся ближайший соседний кадр или постер
      return im.decode().then(function () { done(im); redraw(); }, function () {});
    };

    addEventListener("load", function () {
      load("floor", function (im) { floor = im; });
      // сначала каждый шестой кадр, чтобы крутить можно было сразу, потом остальные по 6 штук
      var order = [];
      [0, 3, 1, 4, 2, 5].forEach(function (s) { for (var i = s; i < FRAMES; i += 6) order.push(i); });
      var next = function () {
        if (!order.length) return;
        var i = order.shift();
        load((i < 10 ? "0" : "") + i, function (im) { frames[i] = im; }).then(next);
      };
      for (var k = 0; k < 6; k++) next();
    });

    var dragX = null, dragFrom = 0;
    fridge.addEventListener("pointerdown", function (e) {
      if (e.button) return;
      dragX = e.clientX; dragFrom = turned;
      fridge.setPointerCapture(e.pointerId);
    });
    fridge.addEventListener("pointermove", function (e) {
      if (dragX === null) return;
      // полный круг за две ширины холодильника
      turned = dragFrom + (e.clientX - dragX) / fridge.offsetWidth * FRAMES / 2;
      redraw();
    });
    ["pointerup", "pointercancel"].forEach(function (n) { fridge.addEventListener(n, function () { dragX = null; }); });
    fridge.addEventListener("keydown", function (e) {
      var step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step) return;
      e.preventDefault();
      turned = Math.round(turned) + step;
      redraw();
    });
    if (!reduce) addEventListener("scroll", function () {
      // за первый экран поворот на 42° дверцей внутрь экрана: холодильник стоит у края
      scrolled = Math.min(1, window.scrollY / hero.offsetHeight) * -7;
      redraw();
    }, { passive: true });
  }

  // 5. Тема
  var toggle = $(".theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var root = document.documentElement, ex = root.getAttribute("data-theme");
      var dark = ex === "dark" || (!ex && matchMedia("(prefers-color-scheme: dark)").matches);
      var next = dark ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("fk-theme", next); } catch (e) {}
    });
  }

  // 6. Вкладки «Всё связано»
  var feats = $$(".feature"), panels = $$(".preview__panel");
  function showFeature(n) {
    feats.forEach(function (li) {
      var on = li.getAttribute("data-feature") === n;
      li.classList.toggle("is-active", on);
      li.setAttribute("aria-selected", on ? "true" : "false");
    });
    panels.forEach(function (p) { p.classList.toggle("is-on", p.getAttribute("data-fp") === n); });
  }
  feats.forEach(function (li) {
    var n = li.getAttribute("data-feature");
    li.addEventListener("click", function () { showFeature(n); });
    li.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); showFeature(n); }
    });
  });

})();