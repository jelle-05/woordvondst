"""Het dagelijkse level: plan, nakijken, XP, rangen, sterren en woord van de dag.

Rondes (in deze volgorde):
  1. ophalen    – open vraag (met optionele meerkeuzehint); spoor 'betekenis'
  2. koppel     – 4 woorden aan 4 betekenissen koppelen; alleen XP (versterking na het ophalen)
  3. omgekeerd  – betekenis -> woord typen; spoor 'gebruik'
  4. invul      – zin met gat (boekzin of voorbeeldzin); spoor 'gebruik'
  5. wordle     – woord van de dag raden; alleen XP/sterren

Het plan wordt één keer per lokale dag gemaakt en opgeslagen, zodat herladen niets verandert.
"""
import hashlib
import json
import random
import re

from . import srs
from .db import get_db, jdump, jload, norm
from .options import options_for

MAX_RECALL = 16       # ophaalvragen per level: herhalingen + nieuwe woorden samen (±5 minuten)
MIN_RECALL = 5
MAX_USE = 6
MIN_USE = 3
MAX_CHECK = 2         # afgestudeerde woorden die per dag als korte controle terugkomen
NEW_PER_DAY = 4       # standaard; instelbaar op het pad
UNIT_SIZE = 8

XP = {"wist": 10, "hint_goed": 5, "opnieuw": 1, "hint_fout": 1, "gegokt": 1, "mc_goed": 6, "mc_fout": 1,
      "gebruik_goed": 15, "gebruik_hint": 8, "gebruik_fout": 1, "koppel_paar": 5, "afronden": 20}

RANKS = [(0, "Lezer"), (150, "Speurder"), (400, "Woordvinder"), (900, "Woordkenner"),
         (1800, "Taalvirtuoos"), (3500, "Woordmeester"), (6000, "Lexicograaf")]


# ------------------------------------------------------------------ rang en XP

def total_xp() -> int:
    return get_db().execute("SELECT COALESCE(SUM(xp), 0) FROM days").fetchone()[0]


def rank_info(xp: int | None = None) -> dict:
    xp = total_xp() if xp is None else xp
    idx = max(i for i, (t, _) in enumerate(RANKS) if xp >= t)
    lo, name = RANKS[idx]
    hi = RANKS[idx + 1][0] if idx + 1 < len(RANKS) else None
    return {
        "xp": xp, "name": name, "level": idx + 1,
        "next_name": RANKS[idx + 1][1] if hi else None,
        "to_next": (hi - xp) if hi else 0,
        "pct": int(100 * (xp - lo) / (hi - lo)) if hi else 100,
    }


def month_calendar(today: str) -> dict:
    """Sterren per dag voor de maand van `today` (JJJJ-MM-DD)."""
    import calendar
    y, m = int(today[:4]), int(today[5:7])
    stars = {r["date"]: r["stars"] for r in get_db().execute(
        "SELECT date, stars FROM days WHERE date LIKE ?", (f"{y:04d}-{m:02d}-%",))}
    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(y, m):
        weeks.append([{"day": d.day, "in_month": d.month == m, "date": d.isoformat(),
                       "stars": stars.get(d.isoformat(), 0), "today": d.isoformat() == today} for d in week])
    months = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus",
              "september", "oktober", "november", "december"]
    return {"title": f"{months[m - 1]} {y}", "weeks": weeks}


def streak_of_stars(today: str) -> int:
    """Aantal opeenvolgende afgeronde dagen t/m vandaag (of gisteren)."""
    from datetime import date, timedelta
    done = {r[0] for r in get_db().execute("SELECT date FROM days WHERE completed_at IS NOT NULL")}
    d = date.fromisoformat(today)
    if d.isoformat() not in done:
        d -= timedelta(days=1)
    n = 0
    while d.isoformat() in done:
        n += 1
        d -= timedelta(days=1)
    return n


# ------------------------------------------------------------------ pad: wachtrij -> actief -> afgestudeerd

def setting(key: str, default: str) -> str:
    row = get_db().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(key: str, value: str):
    db = get_db()
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, value))
    db.commit()


def new_per_day() -> int:
    try:
        return max(0, min(20, int(setting("nieuw_per_dag", str(NEW_PER_DAY)))))
    except ValueError:
        return NEW_PER_DAY


def _assign_units(db, card_ids: list[int]):
    taken = db.execute("SELECT COUNT(*) FROM cards WHERE unit IS NOT NULL").fetchone()[0]
    for i, cid in enumerate(card_ids):
        db.execute("UPDATE cards SET unit = ? WHERE id = ?", ((taken + i) // UNIT_SIZE + 1, cid))


def ensure_path_setup():
    """Eenmalig bij de overstap naar het pad: woorden die je al geoefend hebt worden actief (in willekeurige
    eenheden), de rest gaat de wachtrij in."""
    db = get_db()
    if setting("pad_ingevoerd", ""):
        return
    reviewed = {r[0] for r in db.execute("SELECT DISTINCT card_id FROM reviews")}
    active = [r["id"] for r in db.execute("SELECT id, fsrs FROM cards ORDER BY id")
              if r["id"] in reviewed or srs.stability(r["fsrs"]) > 0]
    random.Random(42).shuffle(active)
    today = srs.local_date()
    for cid in active:   # bewaardatum als instroomdatum, zodat ze de instroom van vandaag niet opsouperen
        db.execute("UPDATE cards SET status = 'actief', introduced_on = substr(created_at, 1, 10) WHERE id = ?", (cid,))
    _assign_units(db, active)
    for cid in active:
        update_status(cid)
    # Een nog niet begonnen level van vóór de overstap opnieuw laten opbouwen (met wachtrij en instroom)
    db.execute("DELETE FROM days WHERE completed_at IS NULL AND state IN ('', '{}')")
    set_setting("pad_ingevoerd", today)


def update_status(card_id: int) -> str | None:
    """Afstuderen of terug op het pad, na een beoordeling. Geeft 'afgestudeerd' of 'terug' als er iets veranderde."""
    db = get_db()
    c = db.execute("SELECT status, fsrs, fsrs_use FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not c:
        return None
    if c["status"] == "wachtrij":   # toch geoefend (bv. extra oefenen of een oud level): dan staat het op het pad
        db.execute("UPDATE cards SET status = 'actief', priority = 0, introduced_on = ? WHERE id = ?",
                   (srs.local_date(), card_id))
        _assign_units(db, [card_id])
        return None
    grad = srs.is_graduated(c["fsrs"], c["fsrs_use"])
    if grad and c["status"] != "afgestudeerd":
        db.execute("UPDATE cards SET status = 'afgestudeerd', graduated_on = ? WHERE id = ?", (srs.local_date(), card_id))
        return "afgestudeerd"
    if not grad and c["status"] == "afgestudeerd":
        db.execute("UPDATE cards SET status = 'actief', graduated_on = '' WHERE id = ?", (card_id,))
        return "terug"
    return None


def intake(date: str) -> list[int]:
    """Nieuwe woorden van vandaag uit de wachtrij halen: maximaal nieuw_per_dag, minder als er al veel
    herhalingen klaarstaan (rem), voorrang eerst, verder willekeurig. Idempotent per dag."""
    db = get_db()
    done_today = db.execute("SELECT COUNT(*) FROM cards WHERE introduced_on = ? AND status != 'wachtrij'",
                            (date,)).fetchone()[0]
    now_iso = srs.iso(srs.now_utc())
    due_reviews = db.execute(
        "SELECT COUNT(*) FROM cards WHERE status = 'actief' AND due <= ? AND introduced_on != ?", (now_iso, date)
    ).fetchone()[0]
    room = min(new_per_day() - done_today, MAX_RECALL - due_reviews - done_today)
    if room <= 0:
        return []
    rng = random.Random(_seed(date, "instroom"))
    queue = [(r["priority"], rng.random(), r["id"]) for r in
             db.execute("SELECT id, priority FROM cards WHERE status = 'wachtrij' ORDER BY id")]
    picked = [cid for _, _, cid in sorted(queue, key=lambda t: (-t[0], t[1]))[:room]]
    for cid in picked:
        db.execute("UPDATE cards SET status = 'actief', priority = 0, introduced_on = ?, due = ? WHERE id = ?",
                   (date, now_iso, cid))
    _assign_units(db, picked)
    db.commit()
    return picked


def word_progress(c, reviewed: set) -> dict:
    """Voortgang van één woord richting afstuderen (0-100), half betekenis en half zelf gebruiken."""
    if c["status"] == "afgestudeerd":
        return {"state": "afgestudeerd", "pct": 100}
    part = lambda js: min(1.0, srs.stability(js) / srs.GRADUATE_DAYS)
    pct = int(50 * part(c["fsrs"]) + 50 * part(c["fsrs_use"])) if c["id"] in reviewed else 0
    return {"state": srs.mastery(c["fsrs"], c["id"] in reviewed), "pct": min(pct, 99)}


def path_info(window: bool = False) -> dict:
    """Het pad: eenheden met voortgang, de huidige eenheid en de wachtrij. window=True: alleen rond de huidige."""
    rows, reviewed = _card_rows()
    queue = sum(1 for c in rows if c["status"] == "wachtrij")
    units: dict[int, list] = {}
    for c in rows:
        if c["unit"] is not None and c["status"] != "wachtrij":
            units.setdefault(c["unit"], []).append({"id": c["id"], "word": c["word"], **word_progress(c, reviewed)})
    out = []
    for n in sorted(units):
        words = sorted(units[n], key=lambda w: (-w["pct"], w["word"]))
        grads = sum(w["state"] == "afgestudeerd" for w in words)
        full = len(words) >= UNIT_SIZE or (queue == 0 and n == max(units))
        out.append({"n": n, "words": words, "size": len(words), "graduated": grads,
                    "pct": int(sum(w["pct"] for w in words) / max(len(words), 1)),
                    "done": full and grads == len(words)})
    current = next((u["n"] for u in out if not u["done"]), None)
    for u in out:
        u["current"] = u["n"] == current
    shown = out
    if window and out:
        idx = next((i for i, u in enumerate(out) if u["current"]), len(out) - 1)
        shown = out[max(0, idx - 1): idx + 4]
    return {"units": shown, "hidden_before": out.index(shown[0]) if shown else 0, "total_units": len(out),
            "queue": queue, "per_day": new_per_day(),
            "graduated": sum(1 for c in rows if c["status"] == "afgestudeerd"),
            "active": sum(1 for c in rows if c["status"] == "actief"),
            "done_units": sum(u["done"] for u in out)}


# ------------------------------------------------------------------ hulpfuncties

def accepted_forms(card) -> set[str]:
    db = get_db()
    forms = {norm(card["word"])}
    forms |= {r[0] for r in db.execute("SELECT form_norm FROM dict_forms WHERE lemma_norm = ?", (card["word_norm"],))}
    forms |= {norm(v) for v in jload(card["variants"])}
    if card["sentence_form"]:
        forms.add(norm(card["sentence_form"]))
    return {f for f in forms if f}


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def check_typed(card, answer: str) -> dict:
    a = norm(answer)
    forms = accepted_forms(card)
    if a and a in forms:
        return {"correct": True, "near": False}
    if a and len(a) >= 6 and any(abs(len(a) - len(f)) <= 1 and levenshtein(a, f) == 1 for f in forms):
        return {"correct": True, "near": True}
    return {"correct": False, "near": False}


def gap_sentence(card) -> dict | None:
    """Boekzin (of anders voorbeeldzin uit het woordenboek) met het woord eruit."""
    forms = accepted_forms(card)
    candidates = []
    if card["sentence"]:
        candidates.append((card["sentence"], card["sentence_form"], "boek"))
    if card["dict_entry_id"]:
        row = get_db().execute("SELECT example FROM dict_entries WHERE id = ?", (card["dict_entry_id"],)).fetchone()
        if row and row["example"]:
            candidates.append((row["example"], "", "voorbeeld"))
    for text, form, kind in candidates:
        tokens = list(re.finditer(r"[^\W\d_][\w'’-]*", text))
        hit = None
        if form:
            hit = next((t for t in tokens if t.group(0) == form), None) or \
                  next((t for t in tokens if norm(t.group(0)) == norm(form)), None)
        if not hit:
            hit = next((t for t in tokens if norm(t.group(0)) in forms), None)
        if hit:
            w = hit.group(0)
            return {"before": text[:hit.start()], "after": text[hit.end():], "answer": w,
                    "length": len(w), "first": w[0], "kind": kind}
    return None


def _card_rows():
    db = get_db()
    rows = db.execute("SELECT * FROM cards ORDER BY id").fetchall()
    reviewed = {r[0] for r in db.execute("SELECT DISTINCT card_id FROM reviews WHERE track = 'betekenis'")}
    return rows, reviewed


def _seed(date: str, salt: str = "") -> int:
    return int(hashlib.sha256((date + salt).encode()).hexdigest()[:12], 16)


def practice_days() -> dict[int, int]:
    """Per kaart: op hoeveel verschillende dagen de betekenis geoefend is."""
    return {r[0]: r[1] for r in get_db().execute(
        """SELECT card_id, COUNT(DISTINCT substr(reviewed_at, 1, 10)) FROM reviews
           WHERE track = 'betekenis' GROUP BY card_id""")}


def question_mode(card, days: int, check: bool = False) -> str:
    """'mc' = kennismaken met meerkeuze (de eerste MC_DAYS oefendagen), anders 'open'."""
    return "mc" if not check and days < srs.MC_DAYS else "open"


def recall_item(card, reviewed: set, extra: bool = False, check: bool = False, days: int = 0) -> dict:
    opts = options_for(card, seed=card["id"] * 31 + len(card["fsrs"]))
    mode = question_mode(card, days, check) if opts else "open"
    return {
        "id": card["id"], "word": card["word"], "pos": card["pos"], "definition": card["definition"],
        "labels": jload(card["labels"]), "sentence": card["sentence"], "sentence_form": card["sentence_form"],
        "book": card["book"], "options": opts, "new": card["id"] not in reviewed, "extra": extra, "check": check,
        "mode": mode, "mc_left": max(0, srs.MC_DAYS - days) if mode == "mc" else 0,
    }


def use_item(card, kind: str | None = None) -> dict:
    gap = gap_sentence(card)
    if gap and kind != "omgekeerd":
        return {"round": "invul", "id": card["id"], "definition": card["definition"], "before": gap["before"],
                "after": gap["after"], "length": gap["length"], "first": gap["first"], "kind": gap["kind"],
                "book": card["book"] if gap["kind"] == "boek" else "", "answer": gap["answer"]}
    return {"round": "omgekeerd", "id": card["id"], "definition": card["definition"], "pos": card["pos"],
            "length": len(card["word"]), "first": card["word"][0], "answer": card["word"]}


WORDLE_LEN = (4, 10)


def wordle_pick(rows, date: str, in_level: set[int] = frozenset(), reviewed: set[int] = frozenset()) -> dict | None:
    """Kies het woord van de dag: liefst een woord dat níet al in het level van vandaag zit (anders
    raad je wat je net zag), dat de laatste 14 dagen niet aan de beurt was en dat je al eens geoefend hebt."""
    recent = set()
    for r in get_db().execute("SELECT plan FROM days WHERE date < ? ORDER BY date DESC LIMIT 14", (date,)):
        w = jload(r["plan"], {}).get("wordle")
        if w:
            recent.add(w["id"])
    lo, hi = WORDLE_LEN
    pool = [c for c in rows if re.fullmatch(rf"[a-z]{{{lo},{hi}}}", norm(c["word"]))]
    if not pool:
        return None
    # Voorkeuren in volgorde van belang; laat de minst belangrijke eerst los.
    tiers = [
        lambda c: c["id"] not in in_level and c["id"] not in recent and c["id"] in reviewed,
        lambda c: c["id"] not in in_level and c["id"] not in recent,
        lambda c: c["id"] not in in_level,
        lambda c: c["id"] not in recent,
    ]
    fresh = next((sel for t in tiers if (sel := [c for c in pool if t(c)])), pool)
    c = random.Random(_seed(date, "wordle")).choice(fresh)
    return {"id": c["id"], "length": len(norm(c["word"])), "definition": c["definition"], "pos": c["pos"],
            "answer": norm(c["word"]), "word": c["word"]}


# ------------------------------------------------------------------ plan

def build_plan(date: str, include_new: bool = False) -> dict:
    intake(date)
    now = srs.now_utc()
    now_iso = srs.iso(now)
    rows, reviewed = _card_rows()
    by_id = {c["id"]: c for c in rows}
    active = [c for c in rows if c["status"] == "actief"]
    risk = lambda c: srs.retrievability(c["fsrs"], now)

    # Nieuw (nog nooit geoefend) en herhalingen; herhalingen op volgorde van "het eerst vergeten".
    fresh = [c for c in active if c["id"] not in reviewed and (c["due"] <= now_iso or include_new)]
    fresh.sort(key=lambda c: c["introduced_on"])
    fresh = fresh[:MAX_RECALL]
    reviews = sorted([c for c in active if c["id"] in reviewed and c["due"] <= now_iso], key=risk)
    recall = reviews[:MAX_RECALL - len(fresh)] + fresh
    due_ids = {c["id"] for c in recall}
    if 0 < len(recall) < MIN_RECALL or (not recall and any(c["id"] in reviewed for c in active)):
        extra = sorted([c for c in active if c["id"] not in due_ids and c["id"] in reviewed], key=risk)
        recall += extra[:MIN_RECALL - len(recall)]
    days = practice_days()
    recall_items = [recall_item(c, reviewed, extra=c["id"] not in due_ids, days=days.get(c["id"], 0)) for c in recall]
    # Afgestudeerd: af en toe een korte controle
    checks = sorted([c for c in rows if c["status"] == "afgestudeerd" and c["due"] <= now_iso], key=risk)
    recall_items += [recall_item(c, reviewed, check=True) for c in checks[:MAX_CHECK]]

    # Actief gebruik (alleen woorden op het pad; afgestudeerde woorden hebben dit spoor al gehaald)
    started = [c for c in active if c["fsrs_use"]]
    use = sorted([c for c in started if c["due_use"] and c["due_use"] <= now_iso], key=lambda c: c["due_use"])[:MAX_USE]
    if 0 < len(started) and len(use) < MIN_USE:
        ids = {c["id"] for c in use}
        more = sorted([c for c in started if c["id"] not in ids], key=lambda c: srs.retrievability(c["fsrs_use"], now))
        use += more[:MIN_USE - len(use)]
    use_items = [use_item(c) for c in use]
    # Afwisseling: als alles invul is, een deel omgekeerd (en andersom gaat vanzelf)
    if len(use_items) >= 2 and all(u["round"] == "invul" for u in use_items):
        for i in range(0, len(use_items), 2):
            use_items[i] = use_item(by_id[use_items[i]["id"]], kind="omgekeerd")

    # Koppelen: woorden van vandaag, aangevuld met andere eigen woorden
    pair_cards, seen_defs = [], set()
    rng = random.Random(_seed(date, "koppel"))
    known = [c for c in rows if c["status"] != "wachtrij"]
    pool = [by_id[i["id"]] for i in recall_items] + rng.sample(known, len(known))
    for c in pool:
        if c["definition"] not in seen_defs and c["id"] not in {p["id"] for p in pair_cards}:
            pair_cards.append(c)
            seen_defs.add(c["definition"])
        if len(pair_cards) == 4:
            break
    koppel = [{"id": c["id"], "word": c["word"], "definition": c["definition"]} for c in pair_cards] \
        if len(pair_cards) >= 3 else []

    koppel = koppel if recall_items else []
    in_level = {i["id"] for i in recall_items + use_items + koppel}
    return {
        "date": date,
        "ophalen": recall_items,
        "koppel": koppel,
        "omgekeerd": [u for u in use_items if u["round"] == "omgekeerd"],
        "invul": [u for u in use_items if u["round"] == "invul"],
        "wordle": wordle_pick(known or rows, date, in_level, reviewed) if (recall_items or use_items) else None,
    }


def plan_is_empty(plan: dict) -> bool:
    return not (plan["ophalen"] or plan["omgekeerd"] or plan["invul"])


def public_plan(plan: dict) -> dict:
    """Plan zonder de antwoorden van typ- en raadrondes (die kijkt de server na)."""
    p = json.loads(json.dumps(plan))
    for key in ("omgekeerd", "invul"):
        for item in p[key]:
            item.pop("answer", None)
    if p.get("wordle"):
        p["wordle"].pop("answer", None)
        p["wordle"].pop("word", None)
    return p


def get_day(date: str):
    return get_db().execute("SELECT * FROM days WHERE date = ?", (date,)).fetchone()


def get_or_create_day(date: str, include_new: bool = False):
    """Bestaand plan van vandaag, of een nieuw (alleen opslaan als er iets te doen is)."""
    row = get_day(date)
    if row and not (include_new and plan_is_empty(jload(row["plan"], {}))):
        return row
    plan = build_plan(date, include_new=include_new)
    if plan_is_empty(plan):
        return None
    db = get_db()
    db.execute("INSERT OR REPLACE INTO days (date, plan, state) VALUES (?, ?, '{}')", (date, jdump(plan)))
    db.commit()
    return get_day(date)


# ------------------------------------------------------------------ antwoorden

def _save_state(date: str, state: dict, add_xp: int = 0):
    db = get_db()
    db.execute("UPDATE days SET state = ?, xp = xp + ? WHERE date = ?", (jdump(state), add_xp, date))
    db.commit()


def _stats(state: dict) -> dict:
    return state.setdefault("stats", {"scored": 0, "clean": 0})


def _record_meaning(card, result: str, answer: str, mode_override: str | None = None):
    db = get_db()
    fsrs_json, due, mode, rating = srs.review(card["fsrs"], result)
    db.execute("UPDATE cards SET fsrs = ?, due = ? WHERE id = ?", (fsrs_json, due, card["id"]))
    if srs.is_success(result) and not card["fsrs_use"]:
        use_json, use_due = srs.new_card()          # actief gebruik start morgen
        db.execute("UPDATE cards SET fsrs_use = ?, due_use = ? WHERE id = ?", (use_json, use_due, card["id"]))
    db.execute(
        """INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, answer_text, due_after, track)
           VALUES (?,?,?,?,?,?,?, 'betekenis')""",
        (card["id"], srs.iso(srs.now_utc()), mode_override or mode, result, rating, answer[:2000], due),
    )


def _record_use(card, result: str, answer: str, mode: str):
    db = get_db()
    base = card["fsrs_use"] or srs.new_card()[0]
    fsrs_json, due, rating = srs.review_use(base, result)
    db.execute("UPDATE cards SET fsrs_use = ?, due_use = ? WHERE id = ?", (fsrs_json, due, card["id"]))
    db.execute(
        """INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, answer_text, due_after, track)
           VALUES (?,?,?,?,?,?,?, 'gebruik')""",
        (card["id"], srs.iso(srs.now_utc()), mode, result, rating, answer[:2000], due),
    )


def answer(date: str, payload: dict) -> dict:
    """Verwerk één antwoord in het level van vandaag."""
    row = get_day(date)
    if not row:
        raise ValueError("Geen level voor vandaag.")
    plan, state = jload(row["plan"], {}), jload(row["state"], {})
    answers = state.setdefault("answers", {})
    stats = _stats(state)
    rnd = payload.get("round")
    db = get_db()
    gained = 0
    out: dict = {}

    if rnd == "ophalen":
        cid, result = int(payload["id"]), payload.get("result", "")
        if result not in srs.RESULTS or cid not in {i["id"] for i in plan["ophalen"]}:
            raise ValueError("Ongeldig antwoord.")
        key = f"ophalen:{cid}"
        prev = answers.get(key, [])
        if prev and srs.is_success(prev[-1]):
            return {"ok": True, "gained": 0, "duplicate": True, "rank": rank_info()}
        if len(prev) >= 2:
            return {"ok": True, "gained": 0, "duplicate": True, "rank": rank_info()}
        card = db.execute("SELECT * FROM cards WHERE id = ?", (cid,)).fetchone()
        _record_meaning(card, result, payload.get("answer", ""))
        if (event := update_status(cid)):
            out["path"] = {"event": event, "word": card["word"]}
        answers[key] = prev + [result]
        if not prev:
            stats["scored"] += 1
            stats["clean"] += result in ("wist", "mc_goed")   # in de meerkeuzefase is goed kiezen het hoogste
            gained = XP[result]
        else:
            gained = 3 if srs.is_success(result) else 0   # tweede poging: kleine beloning
        out["requeue"] = not srs.is_success(result) and not prev

    elif rnd == "koppel":
        if "koppel" in answers:
            return {"ok": True, "gained": 0, "duplicate": True, "rank": rank_info()}
        pairs = len(plan["koppel"])
        mistakes = max(0, int(payload.get("mistakes", 0)))
        answers["koppel"] = {"mistakes": mistakes}
        stats["scored"] += 1
        stats["clean"] += mistakes == 0
        gained = max(0, pairs * XP["koppel_paar"] - 3 * mistakes)

    elif rnd in ("omgekeerd", "invul"):
        cid = int(payload["id"])
        item = next((i for i in plan[rnd] if i["id"] == cid), None)
        if not item:
            raise ValueError("Onbekend item.")
        key = f"{rnd}:{cid}"
        card = db.execute("SELECT * FROM cards WHERE id = ?", (cid,)).fetchone()
        if key in answers:
            return {"ok": True, "gained": 0, "duplicate": True, "word": item["answer"], "rank": rank_info()}
        typed = payload.get("answer", "")
        check = check_typed(card, typed)
        hints = int(payload.get("hints", 0))
        if not check["correct"]:
            result = "gebruik_fout"
        elif hints or check["near"]:
            result = "gebruik_hint"
        else:
            result = "gebruik_goed"
        _record_use(card, result, typed, rnd)
        if (event := update_status(cid)):
            out["path"] = {"event": event, "word": card["word"]}
        answers[key] = result
        stats["scored"] += 1
        stats["clean"] += result == "gebruik_goed"
        gained = XP[result]
        out.update({"result": result, "correct": check["correct"], "near": check["near"], "word": item["answer"]})

    else:
        raise ValueError("Onbekende ronde.")

    _save_state(date, state, gained)
    return {"ok": True, "gained": gained, **out, "rank": rank_info()}


def wordle_guess(date: str, guess: str) -> dict:
    row = get_day(date)
    if not row:
        raise ValueError("Geen level voor vandaag.")
    plan, state = jload(row["plan"], {}), jload(row["state"], {})
    w = plan.get("wordle")
    if not w:
        raise ValueError("Geen woord van de dag.")
    ws = state.setdefault("wordle", {"guesses": [], "solved": False, "done": False})
    if ws["done"]:
        return {"ok": False, "error": "Al klaar.", **ws, "word": w["word"]}
    g = norm(guess)
    target = w["answer"]
    if len(g) != len(target) or not re.fullmatch(r"[a-z]+", g):
        return {"ok": False, "error": f"Typ een woord van {len(target)} letters."}
    known = g == target or get_db().execute(
        "SELECT 1 FROM dict_forms WHERE form_norm = ? LIMIT 1", (g,)).fetchone() or get_db().execute(
        "SELECT 1 FROM cards WHERE word_norm = ? LIMIT 1", (g,)).fetchone()
    if not known:
        return {"ok": False, "error": "Dat woord ken ik niet."}
    # Klassieke kleuring: 2 = goede plek, 1 = komt voor, 0 = niet (met aantallen rekening gehouden)
    pattern = [0] * len(g)
    rest = []
    for i, (a, b) in enumerate(zip(g, target)):
        if a == b:
            pattern[i] = 2
        else:
            rest.append(b)
    for i, a in enumerate(g):
        if pattern[i] == 0 and a in rest:
            pattern[i] = 1
            rest.remove(a)
    ws["guesses"].append({"word": g, "pattern": pattern})
    gained = 0
    if g == target:
        ws["solved"] = ws["done"] = True
        gained = max(10, 40 - 5 * (len(ws["guesses"]) - 1))
    elif len(ws["guesses"]) >= 6:
        ws["done"] = True
    _save_state(date, state, gained)
    res = {"ok": True, "pattern": pattern, "solved": ws["solved"], "done": ws["done"], "gained": gained,
           "show_definition": len(ws["guesses"]) >= 2, "rank": rank_info()}
    if ws["done"]:
        res["word"] = w["word"]
    return res


def finish(date: str) -> dict:
    row = get_day(date)
    if row["completed_at"]:
        return {"stars": row["stars"], "gained": 0}
    plan, state = jload(row["plan"], {}), jload(row["state"], {})
    stats = _stats(state)
    ratio = stats["clean"] / stats["scored"] if stats["scored"] else 0
    wordle_ok = (not plan.get("wordle")) or state.get("wordle", {}).get("solved", False)
    stars = 1 + (ratio >= 0.7) + (ratio >= 0.9 and wordle_ok)
    db = get_db()
    db.execute("UPDATE days SET stars = ?, xp = xp + ?, completed_at = ? WHERE date = ?",
               (stars, XP["afronden"], srs.iso(srs.now_utc()), date))
    db.commit()
    return {"stars": stars, "gained": XP["afronden"], "ratio": ratio}


# ------------------------------------------------------------------ extra oefenen (geen XP, geen planning)

def build_extra(seed: int) -> dict:
    rows, reviewed = _card_rows()
    rows = [c for c in rows if c["status"] != "wachtrij"] or rows
    days = practice_days()
    rng = random.Random(seed)
    sample = rng.sample(list(rows), min(len(rows), 8))
    koppel, seen = [], set()
    for c in sample:
        if c["definition"] not in seen:
            koppel.append({"id": c["id"], "word": c["word"], "definition": c["definition"]})
            seen.add(c["definition"])
        if len(koppel) == 4:
            break
    typed = [use_item(c) for c in sample[:4]]
    return {
        "date": "extra", "extra": True,
        "ophalen": [recall_item(c, reviewed, days=days.get(c["id"], 0)) for c in sample[4:8]],
        "koppel": koppel if len(koppel) >= 3 else [],
        "omgekeerd": [u for u in typed if u["round"] == "omgekeerd"],
        "invul": [u for u in typed if u["round"] == "invul"],
        "wordle": None,
    }


def check_extra(payload: dict) -> dict:
    card = get_db().execute("SELECT * FROM cards WHERE id = ?", (int(payload["id"]),)).fetchone()
    if not card:
        raise ValueError("Onbekende kaart.")
    check = check_typed(card, payload.get("answer", ""))
    gap = gap_sentence(card) if payload.get("round") == "invul" else None
    word = gap["answer"] if gap else card["word"]
    result = "gebruik_fout" if not check["correct"] else ("gebruik_hint" if check["near"] or payload.get("hints") else "gebruik_goed")
    return {"ok": True, "gained": 0, "result": result, "correct": check["correct"], "near": check["near"], "word": word}
