// Woordvondst — kleine, losse verbeteringen. De app werkt server-side; dit maakt het prettiger.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const norm = (s) => s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Installeerbare app: service worker (snelle start, offline-melding)
  if ("serviceWorker" in navigator && location.protocol === "https:") {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  // Tekstvakken groeien mee
  const grow = (t) => { t.style.height = "auto"; t.style.height = t.scrollHeight + 3 + "px"; };
  $$("textarea[data-autogrow]").forEach((t) => { grow(t); t.addEventListener("input", () => grow(t)); });

  // Bevestiging bij verwijderen
  $$("form[data-confirm]").forEach((f) =>
    f.addEventListener("submit", (e) => { if (!confirm(f.dataset.confirm)) e.preventDefault(); })
  );

  // Woord markeren in de boekzin
  $$("[data-highlight]").forEach((p) => {
    const form = p.dataset.highlight;
    if (!form) return;
    const re = new RegExp(`(^|[^\\p{L}])(${form.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?=$|[^\\p{L}])`, "iu");
    p.innerHTML = esc(p.textContent).replace(re, (m, pre, w) => `${pre}<mark>${w}</mark>`);
  });

  // Suggesties tijdens het typen
  const q = $("#q[data-suggest]");
  const list = $("#suggest");
  if (q && list) {
    let timer, last = "", active = -1;
    const close = () => { list.hidden = true; active = -1; };
    const render = (items) => {
      if (!items.length || (items.length === 1 && norm(items[0]) === norm(q.value))) return close();
      const zin = q.form && q.form.elements.zin ? `&zin=${encodeURIComponent(q.form.elements.zin.value)}` : "";
      list.innerHTML = items.map((w) => `<li><a href="?q=${encodeURIComponent(w)}${zin}">${esc(w)}</a></li>`).join("");
      list.hidden = false;
    };
    q.addEventListener("input", () => {
      clearTimeout(timer);
      const v = q.value.trim();
      if (v.length < 2) return close();
      timer = setTimeout(async () => {
        if (v === last) return;
        last = v;
        try {
          const r = await fetch(`${q.dataset.suggest}?q=${encodeURIComponent(v)}`);
          if (r.ok && q.value.trim() === v) render(await r.json());
        } catch { /* offline: gewoon zoeken met enter */ }
      }, 120);
    });
    q.addEventListener("keydown", (e) => {
      const items = $$("a", list);
      if (list.hidden || !items.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items.forEach((a, i) => a.setAttribute("aria-selected", i === active));
      } else if (e.key === "Enter" && active >= 0) {
        e.preventDefault(); items[active].click();
      } else if (e.key === "Escape") close();
    });
    document.addEventListener("click", (e) => { if (!list.contains(e.target) && e.target !== q) close(); });
  }

  // Boekzin: tik het woord aan zoals het in de zin staat
  const sentence = $("textarea[data-sentence]");
  const picker = $("[data-tokens]");
  const formInput = $("[data-sentence-form]");
  if (sentence && picker && formInput) {
    const forms = JSON.parse(picker.dataset.forms || "[]");
    const wrap = $(".tokens", picker);
    const draw = () => {
      const words = sentence.value.match(/[\p{L}][\p{L}'’-]*/gu) || [];
      if (!words.length) { picker.hidden = true; formInput.value = ""; return; }
      picker.hidden = false;
      const current = norm(formInput.value);
      let chosen = words.find((w) => norm(w) === current);
      if (!chosen) chosen = words.find((w) => forms.includes(norm(w)));
      formInput.value = chosen || "";
      wrap.innerHTML = "";
      const seen = new Set();
      words.forEach((w) => {
        if (seen.has(w)) return;
        seen.add(w);
        const b = document.createElement("button");
        b.type = "button"; b.className = "token" + (w === chosen ? " is-on" : ""); b.textContent = w;
        b.addEventListener("click", () => {
          formInput.value = w;
          $$(".token", wrap).forEach((t) => t.classList.toggle("is-on", t === b));
        });
        wrap.appendChild(b);
      });
    };
    sentence.addEventListener("input", draw);
    draw();
  }

  // Vandaag: ophalen, hint, beoordelen
  const quiz = $("form[data-quiz]");
  if (quiz) {
    const stages = $$("[data-stage]", quiz);
    const show = (name) => stages.forEach((el) => (el.hidden = el.dataset.stage !== name));
    const reveal = $("[data-reveal]", quiz);
    const options = $("[data-options]", quiz);
    const answer = $("textarea[name=answer]", quiz);
    const feedback = $("[data-feedback]", quiz);
    let usedHint = false;

    const showAnswer = () => {
      const typed = answer && answer.value.trim();
      if (typed) { const y = $("[data-your-answer]", quiz); y.textContent = typed; y.hidden = false; }
      reveal.hidden = false;
      if (usedHint) {
        $$(".option", quiz).forEach((o) => { o.disabled = true; if (o.dataset.correct === "1") o.classList.add("is-right"); });
        feedback.textContent = "Na een hint telt dit als niet zelf opgehaald; je ziet het woord binnenkort terug.";
        feedback.className = "feedback is-wrong"; feedback.hidden = false;
        show("hint-wrong");
      } else {
        show("judge");
      }
      reveal.scrollIntoView({ behavior: "smooth", block: "nearest" });
    };

    $$("[data-show-answer]", quiz).forEach((b) => b.addEventListener("click", showAnswer));

    const showOpts = $("[data-show-options]", quiz);
    if (showOpts && options) {
      showOpts.addEventListener("click", () => {
        usedHint = true;
        options.hidden = false;
        show("options");
        $(".quiz-ask", quiz).hidden = false;
        $(".quiz-ask", quiz).textContent = "Welke betekenis past?";
      });
      $$(".option", options).forEach((btn) =>
        btn.addEventListener("click", () => {
          const right = btn.dataset.correct === "1";
          $$(".option", options).forEach((o) => {
            o.disabled = true;
            if (o.dataset.correct === "1") o.classList.add("is-right");
          });
          if (!right) btn.classList.add("is-wrong");
          reveal.classList.add("after-options");
          reveal.hidden = false;
          feedback.hidden = false;
          feedback.className = "feedback " + (right ? "is-right" : "is-wrong");
          feedback.textContent = right
            ? "Goed gekozen. Omdat je opties gebruikte, komt het woord iets eerder terug dan bij zelf ophalen."
            : "Dat was niet de juiste betekenis. Je oefent dit woord binnenkort opnieuw.";
          show(right ? "hint-right" : "hint-wrong");
          reveal.scrollIntoView({ behavior: "smooth", block: "nearest" });
        })
      );
    }

    // Toetsenbord op desktop: spatie = betekenis tonen, 1 = opnieuw, 2 = wist ik
    document.addEventListener("keydown", (e) => {
      if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
      const visible = stages.find((s) => !s.hidden && s.classList.contains("actions"));
      if (!visible) return;
      if (e.key === " " && visible.dataset.stage === "ask") { e.preventDefault(); showAnswer(); }
      if (visible.dataset.stage === "judge" && (e.key === "1" || e.key === "2")) {
        $$("button", visible)[Number(e.key) - 1].click();
      }
    });
  }
})();
