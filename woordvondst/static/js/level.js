// Woordvondst — dagelijks level. De server bewaart plan en voortgang; dit script speelt de rondes af.
(() => {
  const root = document.getElementById("level");
  if (!root) return;

  const plan = JSON.parse(document.getElementById("plan-data").textContent);
  const state = JSON.parse(document.getElementById("state-data").textContent || "{}");
  const answers = state.answers || {};
  const extra = root.dataset.extra === "1";
  const stage = root.querySelector("[data-stage-root]");
  const actions = root.querySelector("[data-actions]");
  const path = root.querySelector("[data-path]");
  const toast = document.querySelector("[data-toast]");

  const POS = { zn: "zelfstandig naamwoord", ww: "werkwoord", bn: "bijvoeglijk naamwoord", bw: "bijwoord", uitdr: "uitdrukking" };
  const ROUNDS = {
    ophalen: { title: "Ophalen", intro: "Bedenk zelf wat het woord betekent. Typen mag, in gedachten ook." },
    koppel: { title: "Koppelen", intro: "Tik een woord aan en daarna de betekenis die erbij hoort." },
    omgekeerd: { title: "Omgekeerd", intro: "Je ziet de betekenis. Welk woord hoort erbij?" },
    invul: { title: "Invulzin", intro: "Welk woord ontbreekt in de zin?" },
    wordle: { title: "Woord van de dag", intro: "Raad een woord uit je eigen lijst in zes pogingen." },
  };

  // ---------- hulpjes
  const norm = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").trim();
  const shuffle = (a) => { a = [...a]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  function h(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === false || v == null) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) e.append(kid instanceof Node ? kid : document.createTextNode(kid));
    return e;
  }
  const btn = (label, cls, onclick, attrs = {}) => h("button", { type: "button", class: `btn ${cls}`, onclick, ...attrs }, label);
  function setActions(...buttons) {
    actions.replaceChildren(h("div", { class: "actions" + (buttons.length === 1 ? " single" : "") }, ...buttons));
  }
  function show(...nodes) {
    stage.replaceChildren(...nodes);
    stage.classList.remove("enter"); void stage.offsetWidth; stage.classList.add("enter");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  let toastTimer;
  function flash(text, kind = "xp") {
    toast.textContent = text;
    toast.className = `toast toast-${kind}`;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (toast.hidden = true), 1400);
  }

  async function api(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF": root.dataset.csrf },
      body: JSON.stringify({ ...body, extra }),
    });
    const data = await r.json().catch(() => ({ ok: false, error: "Geen verbinding." }));
    if (data.gained) flash(`+${data.gained} XP`);
    if (data.rank) updateRank(data.rank);
    return data;
  }

  function updateRank(r) {
    const q = (s) => document.querySelector(s);
    if (!q("[data-rank]")) return;
    const old = q("[data-rank-name]").textContent;
    q("[data-rank-xp]").textContent = r.xp;
    q("[data-rank-name]").textContent = r.name;
    q("[data-rank-bar]").style.width = r.pct + "%";
    const next = q("[data-rank-next]");
    if (next) next.textContent = r.next_name ? `Nog ${r.to_next} XP tot ${r.next_name}` : "";
    if (old !== r.name) setTimeout(() => flash(`Nieuwe rang: ${r.name}!`, "rank"), 900);
  }

  const posLabel = (p) => POS[p] || p || "";
  function quote(sentence, form, book) {
    if (!sentence) return null;
    const p = h("p");
    const i = form ? sentence.toLowerCase().indexOf(form.toLowerCase()) : -1;
    if (i >= 0) p.append(sentence.slice(0, i), h("mark", { text: sentence.slice(i, i + form.length) }), sentence.slice(i + form.length));
    else p.textContent = sentence;
    return h("blockquote", { class: "quote" }, p, book ? h("cite", { text: book }) : null);
  }

  // ---------- rondes en voortgang
  const order = ["ophalen", "koppel", "omgekeerd", "invul", "wordle"].filter((k) =>
    k === "wordle" ? !!plan.wordle : (plan[k] || []).length > 0
  );

  function remaining(key) {
    if (key === "ophalen") {
      const fresh = plan.ophalen.filter((i) => !answers[`ophalen:${i.id}`]);
      const retry = plan.ophalen.filter((i) => {
        const a = answers[`ophalen:${i.id}`];
        return a && a.length === 1 && !["wist", "hint_goed"].includes(a[0]);
      });
      return [...fresh, ...retry];
    }
    if (key === "koppel") return answers.koppel ? [] : [plan.koppel];
    if (key === "wordle") return state.wordle && state.wordle.done ? [] : [plan.wordle];
    return plan[key].filter((i) => !answers[`${key}:${i.id}`]);
  }

  function drawPath(current) {
    path.replaceChildren(...order.map((k, n) => {
      const done = remaining(k).length === 0 && k !== current;
      return h("li", { class: `step ${done ? "is-done" : ""} ${k === current ? "is-current" : ""}` },
        h("span", { class: "step-dot" }, done ? "✓" : String(n + 1)),
        h("span", { class: "step-label" }, ROUNDS[k].title));
    }));
  }

  function next() {
    const key = order.find((k) => remaining(k).length > 0);
    if (!key) return finish();
    drawPath(key);
    intro(key);
  }

  function intro(key) {
    const items = remaining(key);
    const count = key === "koppel" ? `${plan.koppel.length} paren` : key === "wordle" ? "1 woord" : `${items.length} ${items.length === 1 ? "woord" : "woorden"}`;
    show(h("section", { class: "quiz-card round-intro" },
      h("p", { class: "round-kicker" }, `Ronde ${order.indexOf(key) + 1} van ${order.length}`),
      h("h1", { class: "round-title" }, ROUNDS[key].title),
      h("p", { class: "muted" }, ROUNDS[key].intro),
      h("p", { class: "round-count" }, count)));
    setActions(btn("Start", "btn-primary btn-block", () => run(key)));
  }

  function run(key) {
    if (key === "ophalen") return runRecall(remaining("ophalen"));
    if (key === "koppel") return runMatch();
    if (key === "wordle") return runWordle();
    return runTyped(key, remaining(key));
  }

  // ---------- ronde 1: ophalen
  function runRecall(queue) {
    if (!queue.length) return next();
    const item = queue.shift();
    const retry = !!answers[`ophalen:${item.id}`];
    const answer = h("textarea", { rows: 2, placeholder: "Typ je uitleg, of bedenk hem in gedachten", class: "answer-box" });
    const card = h("section", { class: "quiz-card" },
      h("span", { class: `label ${item.new ? "label-new" : ""}` }, retry ? "nog een keer" : item.new ? "nieuw" : "herhaling"),
      h("h1", { class: "headword headword-xl" }, item.word),
      h("p", { class: "muted" }, posLabel(item.pos)),
      h("p", { class: "quiz-ask" }, "Wat betekent dit woord?"),
      answer);
    show(card);

    const submit = async (result) => {
      const res = await api(root.dataset.apiAnswer, { round: "ophalen", id: item.id, result, answer: answer.value });
      answers[`ophalen:${item.id}`] = [...(answers[`ophalen:${item.id}`] || []), result];
      if (res.requeue || (extra && !["wist", "hint_goed"].includes(result) && !retry)) queue.push(item);
      runRecall(queue);
    };

    const reveal = (usedHint) => {
      const typed = answer.value.trim();
      answer.remove();
      card.querySelector(".quiz-ask").remove();
      card.append(h("div", { class: "reveal" },
        typed ? h("p", { class: "your-answer" }, typed) : null,
        h("p", { class: "definition" }, item.definition),
        ...(item.labels || []).map((l) => h("span", { class: `label label-${l}` }, l)),
        quote(item.sentence, item.sentence_form, item.book)));
      if (usedHint) setActions(btn("Volgende", "btn-primary btn-block", () => submit("hint_fout")));
      else setActions(btn("Opnieuw", "btn-again", () => submit("opnieuw")), btn("Wist ik", "btn-primary", () => submit("wist")));
    };

    const showOptions = () => {
      card.querySelector(".quiz-ask").textContent = "Welke betekenis past?";
      answer.remove();
      const list = h("ol", { class: "options" });
      item.options.forEach((o) => {
        const b = h("button", { type: "button", class: "option", text: o.text });
        b.addEventListener("click", () => {
          list.querySelectorAll(".option").forEach((x, i) => { x.disabled = true; if (item.options[i].correct) x.classList.add("is-right"); });
          if (!o.correct) b.classList.add("is-wrong");
          card.append(h("p", { class: `feedback ${o.correct ? "is-right" : "is-wrong"}` },
            o.correct ? "Goed gekozen! Met opties telt het iets minder zwaar dan zelf ophalen." : "Helaas. Dit woord komt straks nog een keer."));
          if (o.correct) setActions(btn("Gegokt", "btn-ghost", () => submit("gegokt")), btn("Volgende", "btn-primary", () => submit("hint_goed")));
          else setActions(btn("Volgende", "btn-primary btn-block", () => submit("hint_fout")));
        });
        list.append(h("li", {}, b));
      });
      card.append(list);
      setActions(btn("Ik weet het niet", "btn-ghost btn-block", () => { list.remove(); reveal(true); }));
    };

    const buttons = [];
    if (item.options && !retry) buttons.push(btn("Toon opties", "btn-ghost", showOptions));
    buttons.push(btn("Toon betekenis", "btn-primary" + (buttons.length ? "" : " btn-block"), () => reveal(false)));
    setActions(...buttons);
  }

  // ---------- ronde 2: koppelen
  function runMatch() {
    const pairs = plan.koppel;
    let mistakes = 0, picked = null, matched = 0;
    const words = h("div", { class: "match-words" });
    const defs = h("div", { class: "match-defs" });
    shuffle(pairs).forEach((p) => words.append(h("button", { type: "button", class: "chip-word", "data-id": p.id, text: p.word })));
    shuffle(pairs).forEach((p) => defs.append(h("button", { type: "button", class: "match-def", "data-id": p.id, text: p.definition })));
    const status = h("p", { class: "quiz-ask" }, "Kies eerst een woord");
    show(h("section", { class: "quiz-card match" }, status, words, defs));
    actions.replaceChildren();

    words.addEventListener("click", (e) => {
      const b = e.target.closest(".chip-word");
      if (!b || b.disabled) return;
      words.querySelectorAll(".chip-word").forEach((x) => x.classList.toggle("is-picked", x === b));
      picked = b;
      status.textContent = `Wat betekent „${b.textContent}”?`;
    });
    defs.addEventListener("click", async (e) => {
      const d = e.target.closest(".match-def");
      if (!d || d.disabled) return;
      if (!picked) { status.textContent = "Kies eerst een woord"; return; }
      if (d.dataset.id === picked.dataset.id) {
        [d, picked].forEach((x) => { x.disabled = true; x.classList.remove("is-picked"); x.classList.add("is-matched"); });
        d.prepend(h("b", {}, picked.textContent + " · "));
        picked = null; matched++;
        status.textContent = matched === pairs.length ? "Alles gekoppeld!" : "Goed! Volgende woord";
        if (matched === pairs.length) {
          await api(root.dataset.apiAnswer, { round: "koppel", mistakes });
          answers.koppel = { mistakes };
          setActions(btn("Verder", "btn-primary btn-block", next));
        }
      } else {
        mistakes++;
        d.classList.add("shake");
        setTimeout(() => d.classList.remove("shake"), 450);
        status.textContent = "Niet deze, probeer het nog eens";
      }
    });
  }

  // ---------- ronde 3 en 4: woord typen
  function runTyped(key, queue) {
    if (!queue.length) return next();
    const item = queue.shift();
    let hints = 0;
    const input = h("input", { class: "type-input", autocomplete: "off", autocapitalize: "off", spellcheck: "false", enterkeyhint: "done", placeholder: "Typ het woord" });
    const pattern = h("p", { class: "letter-hint", hidden: true });
    const prompt = key === "omgekeerd"
      ? [h("p", { class: "quiz-ask" }, "Welk woord betekent:"), h("p", { class: "definition definition-prompt" }, item.definition),
         item.pos ? h("p", { class: "muted small" }, posLabel(item.pos)) : null]
      : [h("p", { class: "quiz-ask" }, item.kind === "boek" ? "Uit je boek:" : "Vul het woord in:"),
         h("blockquote", { class: "quote gap-quote" }, h("p", {}, item.before, h("span", { class: "gap" }, " ".repeat(Math.max(4, item.length))), item.after),
           item.book ? h("cite", { text: item.book }) : null),
         h("p", { class: "muted small gap-def" }, "Betekenis: " + item.definition)];
    const card = h("section", { class: "quiz-card typed" }, ...prompt, pattern, input);
    show(card);
    setTimeout(() => input.focus({ preventScroll: true }), 250);

    const drawHint = () => {
      pattern.hidden = false;
      const letters = Array.from({ length: item.length }, (_, i) => (i === 0 && hints >= 2 ? item.first : "_"));
      pattern.textContent = letters.join(" ") + `   (${item.length} letters)`;
    };
    const check = async (giveUp = false) => {
      const value = giveUp ? "" : input.value;
      if (!giveUp && !value.trim()) { input.focus(); return; }
      input.disabled = true;
      const res = await api(root.dataset.apiAnswer, { round: key, id: item.id, answer: value, hints });
      answers[`${key}:${item.id}`] = res.result || "gebruik_fout";
      const ok = res.correct;
      card.append(h("p", { class: `feedback ${ok ? "is-right" : "is-wrong"}` },
        ok ? (res.near ? `Bijna goed gespeld: ${res.word}` : hints ? `Goed, met hint: ${res.word}` : `Goed! ${res.word}`)
           : h("span", {}, "Het woord was ", h("b", { text: res.word || "?" }))));
      if (key === "invul") card.querySelector(".gap").textContent = res.word || "";
      setActions(btn("Volgende", "btn-primary btn-block", () => runTyped(key, queue)));
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); check(); } });
    const hintBtn = btn("Hint", "btn-ghost", () => { hints++; drawHint(); if (hints >= 2) hintBtn.disabled = true; });
    setActions(hintBtn, btn("Controleer", "btn-primary", () => check()));
    actions.querySelector(".actions").append(h("button", { type: "button", class: "link-muted", onclick: () => check(true) }, "Ik weet het niet"));
  }

  // ---------- ronde 5: woord van de dag
  function runWordle() {
    const w = plan.wordle;
    const ws = state.wordle || { guesses: [], solved: false, done: false };
    const L = w.length;
    const grid = h("div", { class: "wordle", style: `--len: ${L}` });
    const rows = [];
    for (let r = 0; r < 6; r++) {
      const row = h("div", { class: "w-row" });
      for (let c = 0; c < L; c++) row.append(h("span", { class: "w-tile" }));
      rows.push(row); grid.append(row);
    }
    const msg = h("p", { class: "wordle-msg" });
    const defHint = h("p", { class: "definition definition-prompt wordle-def", hidden: true }, w.definition);
    const input = h("input", { class: "type-input wordle-input", maxlength: L + 2, autocomplete: "off", autocapitalize: "off", spellcheck: "false", enterkeyhint: "go", placeholder: `${L} letters` });
    const keys = h("div", { class: "w-keys" });
    const keyState = {};
    "abcdefghijklmnopqrstuvwxyz".split("").forEach((k) => keys.append(h("span", { class: "w-key", "data-k": k, text: k })));
    show(h("section", { class: "quiz-card" },
      h("p", { class: "quiz-ask" }, `Een woord uit je eigen lijst · ${posLabel(w.pos)}`), grid, defHint, msg, input, keys));

    const paint = (r, word, pattern) => {
      [...word].forEach((ch, i) => {
        const t = rows[r].children[i];
        t.textContent = ch;
        t.className = `w-tile s${pattern[i]}`;
        t.style.setProperty("--d", `${i * 70}ms`);
        keyState[ch] = Math.max(keyState[ch] ?? -1, pattern[i]);
      });
      keys.querySelectorAll(".w-key").forEach((k) => { if (k.dataset.k in keyState) k.className = `w-key s${keyState[k.dataset.k]}`; });
    };
    ws.guesses.forEach((g, i) => paint(i, g.word, g.pattern));
    if (ws.guesses.length >= 2) defHint.hidden = false;

    const typing = () => {
      const r = ws.guesses.length;
      if (r >= 6) return;
      const v = norm(input.value).replace(/[^a-z]/g, "").slice(0, L);
      [...rows[r].children].forEach((t, i) => { t.textContent = v[i] || ""; t.className = "w-tile" + (v[i] ? " typed" : ""); });
    };
    const end = (res) => {
      input.remove();
      msg.textContent = res.solved ? `Geraden! Het woord was „${res.word}”.` : `Het woord was „${res.word}”.`;
      msg.className = `wordle-msg ${res.solved ? "is-right" : "is-wrong"}`;
      defHint.hidden = false;
      setActions(btn(extra ? "Klaar" : "Level afronden", "btn-primary btn-block", next));
    };
    const guess = async () => {
      const g = norm(input.value).replace(/[^a-z]/g, "");
      if (g.length !== L) { msg.textContent = `Typ een woord van ${L} letters.`; msg.className = "wordle-msg"; return; }
      const res = await api(root.dataset.apiWordle, { guess: g });
      if (!res.ok) {
        msg.textContent = res.error || "Probeer het nog eens.";
        msg.className = "wordle-msg";
        rows[ws.guesses.length].classList.add("shake");
        setTimeout(() => rows[ws.guesses.length].classList.remove("shake"), 450);
        return;
      }
      ws.guesses.push({ word: g, pattern: res.pattern });
      paint(ws.guesses.length - 1, g, res.pattern);
      input.value = ""; msg.textContent = "";
      if (res.show_definition) defHint.hidden = false;
      if (res.done) { ws.done = true; ws.solved = res.solved; state.wordle = ws; end(res); }
    };
    input.addEventListener("input", typing);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); guess(); } });
    setActions(btn("Raad", "btn-primary btn-block", guess));
    setTimeout(() => input.focus({ preventScroll: true }), 250);
  }

  // ---------- afronden
  async function finish() {
    drawPath(null);
    if (extra) {
      show(h("section", { class: "quiz-card round-intro" },
        h("h1", { class: "round-title" }, "Klaar!"), h("p", { class: "muted" }, "Lekker geoefend. Dit telde niet mee voor je planning.")));
      setActions(h("a", { class: "btn btn-ghost", href: root.dataset.doneUrl }, "Terug"),
                 h("a", { class: "btn btn-primary", href: root.dataset.doneUrl + "?extra=1" }, "Nog een ronde"));
      return;
    }
    show(h("section", { class: "quiz-card round-intro" }, h("h1", { class: "round-title" }, "Level gehaald!")));
    await api(root.dataset.apiFinish, {});
    window.location.href = root.dataset.doneUrl;
  }

  next();
})();
