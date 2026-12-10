from flask import (Blueprint, abort, flash, jsonify, redirect, render_template, request,
                   url_for)

import random
import re

from . import level, srs
from .auth import login_required
from .db import get_db, jdump, jload, norm
from .options import options_for

bp = Blueprint("main", __name__)

POS_LABELS = {
    "zn": "zelfstandig naamwoord", "ww": "werkwoord", "bn": "bijvoeglijk naamwoord",
    "bw": "bijwoord", "uitdr": "uitdrukking", "tw": "tussenwerpsel", "vnw": "voornaamwoord",
    "vz": "voorzetsel", "vw": "voegwoord", "telw": "telwoord", "afk": "afkorting", "lidw": "lidwoord",
    "voorv": "voorvoegsel", "achterv": "achtervoegsel", "samentr": "samentrekking", "": "",
}


@bp.app_template_filter("pos")
def pos_filter(code):
    return POS_LABELS.get(code, code)


@bp.app_template_filter("jl")
def jl_filter(value):
    return jload(value)


@bp.app_template_filter("due")
def due_filter(value):
    return srs.describe_due(value)


@bp.app_template_filter("mastery")
def mastery_filter(fsrs_json):
    return srs.mastery(fsrs_json)


@bp.app_context_processor
def nav_counts():
    """Badge op 'Vandaag': staat het level van vandaag nog open?"""
    try:
        db = get_db()
        day = db.execute("SELECT completed_at FROM days WHERE date = ?", (srs.local_date(),)).fetchone()
        if day and day["completed_at"]:
            n = 0
        else:
            now = srs.iso(srs.now_utc())
            n = db.execute("""SELECT COUNT(*) FROM cards WHERE status = 'actief'
                              AND (due <= ? OR (due_use != '' AND due_use <= ?))""", (now, now)).fetchone()[0]
            if not day:   # instroom van vandaag nog niet gebeurd
                n += min(level.new_per_day(),
                         db.execute("SELECT COUNT(*) FROM cards WHERE status = 'wachtrij'").fetchone()[0])
            if not n and db.execute("SELECT 1 FROM reviews LIMIT 1").fetchone():
                n = 1   # er is altijd een dagelijks level zodra je iets geoefend hebt
    except Exception:
        n = 0
    hour = srs.now_utc().astimezone(srs.TZ).hour
    greeting = "Goedemorgen" if 6 <= hour < 12 else "Goedemiddag" if 12 <= hour < 18 else "Goedenavond" if hour >= 18 else "Goedenacht"
    return {"due_count": n, "pos_labels": POS_LABELS, "greeting": greeting,
            "mastery_labels": {**dict(srs.MASTERY), "afgestudeerd": "Afgestudeerd", "wachtrij": "Wachtrij"}}


# ---------------------------------------------------------------- Opzoeken

def find_lemmas(q: str) -> list[str]:
    db = get_db()
    qn = norm(q)
    if not qn:
        return []
    rows = db.execute(
        "SELECT DISTINCT lemma_norm FROM dict_forms WHERE form_norm = ? ORDER BY lemma_norm = ? DESC",
        (qn, qn),
    ).fetchall()
    return [r["lemma_norm"] for r in rows]


@bp.route("/zoek")
@login_required
def lookup():
    q = request.args.get("q", "").strip()
    db = get_db()
    groups, suggestions, saved = [], [], {}
    if q:
        for ln in find_lemmas(q):
            entries = db.execute(
                "SELECT * FROM dict_entries WHERE lemma_norm = ? ORDER BY pos, sense_no", (ln,)
            ).fetchall()
            if entries:
                groups.append({"lemma": entries[0]["lemma"], "via": norm(q) != ln, "entries": entries})
            for c in db.execute("SELECT id, dict_entry_id, definition FROM cards WHERE word_norm = ?", (ln,)):
                saved.setdefault(ln, []).append(c)
        if not groups:
            suggestions = suggest_list(q, 6)
        own = db.execute("SELECT id, word FROM cards WHERE word_norm = ?", (norm(q),)).fetchall()
        if own and not groups:
            saved[norm(q)] = own
    zin = request.args.get("zin", "").strip()[:600]   # meegegeven zin (gedeeld vanuit een e-reader)
    return render_template("lookup.html", q=q, groups=groups, suggestions=suggestions, saved=saved, zin=zin)


def suggest_list(q: str, limit: int = 8) -> list[str]:
    qn = norm(q)
    if not qn:
        return []
    # Bereikquery i.p.v. LIKE, zodat de index op form_norm gebruikt wordt (honderdduizenden vormen).
    rows = get_db().execute(
        """SELECT f.lemma_norm, MIN(LENGTH(f.form_norm)) AS l,
                  (SELECT lemma FROM dict_entries e WHERE e.lemma_norm = f.lemma_norm LIMIT 1) AS lemma
           FROM (SELECT * FROM dict_forms WHERE form_norm >= ? AND form_norm < ? LIMIT 400) f
           GROUP BY f.lemma_norm ORDER BY (f.lemma_norm = ?) DESC, l, f.lemma_norm LIMIT ?""",
        (qn, qn + "￿", qn, limit),
    ).fetchall()
    return [r["lemma"] for r in rows if r["lemma"] and not r["lemma"].startswith("-") and not r["lemma"].endswith("-")]


WORD_RE = re.compile(r"[^\W\d_][\w'’-]*[^\W\d_]|[^\W\d_]")
QUOTES = "\"'“”‘’„‚«»‹›"


def shared_passage(title: str, text: str, url: str) -> str:
    """Gedeelde tekst opschonen: links eruit, aanhalingstekens eromheen weg. Sommige apps stoppen de
    tekst in 'title' of 'url'; neem dan wat er is."""
    raw = text or title or ""
    if not raw and url and not re.match(r"https?://", url):
        raw = url
    raw = re.sub(r"https?://\S+", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    # E-readers delen vaak: “citaat” — Boek, Auteur. Neem dan alleen het citaat.
    if raw[:1] in "“„\"«":
        end = max(raw.rfind(q) for q in "”\"»")
        if end > 1:
            raw = raw[1:end]
    return raw.strip().strip(QUOTES + " ").strip()[:1200]


def sentence_around(passage: str, start: int) -> str:
    """De zin uit de passage waarin positie `start` valt."""
    begin = max((m.end() for m in re.finditer(r"[.!?…]+[" + QUOTES + r")]*\s+", passage[:start])), default=0)
    m = re.search(r"[.!?…]+[" + QUOTES + r")]*(\s|$)", passage[start:])
    end = start + m.end() if m else len(passage)
    return passage[begin:end].strip().strip(QUOTES + " ").strip() if (end - begin) <= 400 else \
        passage[max(0, start - 150):start + 150].strip()


@bp.route("/deel")
@login_required
def share():
    """Doel van 'Delen' op Android: één woord -> opzoeken; een zin -> tik het woord aan dat je wilt bewaren."""
    passage = shared_passage(request.args.get("title", ""), request.args.get("text", ""), request.args.get("url", ""))
    tokens = list(WORD_RE.finditer(passage))
    if not tokens:
        flash("In de gedeelde tekst stond geen woord.")
        return redirect(url_for("main.lookup"))
    if len(tokens) == 1:
        return redirect(url_for("main.lookup", q=tokens[0].group(0)))
    db = get_db()
    mine = {r[0] for r in db.execute("SELECT word_norm FROM cards")}
    words, seen = [], set()
    for t in tokens:
        w = t.group(0)
        if norm(w) in seen:
            continue
        seen.add(norm(w))
        lemmas = find_lemmas(w)
        words.append({"word": w, "zin": sentence_around(passage, t.start()),
                      "saved": norm(w) in mine or any(ln in mine for ln in lemmas),
                      "known": bool(lemmas)})
    return render_template("share.html", passage=passage, words=words)


@bp.route("/api/suggest")
@login_required
def api_suggest():
    return jsonify(suggest_list(request.args.get("q", "")))


# ---------------------------------------------------------------- Bewaren / bewerken

def last_book() -> str:
    row = get_db().execute("SELECT book FROM cards WHERE book != '' ORDER BY id DESC LIMIT 1").fetchone()
    return row["book"] if row else ""


def form_fields() -> dict:
    f = request.form
    return {
        "word": f.get("word", "").strip(),
        "pos": f.get("pos", "").strip(),
        "definition": f.get("definition", "").strip(),
        "book": f.get("book", "").strip(),
        "sentence": f.get("sentence", "").strip(),
        "sentence_form": f.get("sentence_form", "").strip(),
        "options": [o.strip() for o in f.getlist("option") if o.strip()],
    }


def shared_sentence() -> dict:
    """Boekzin uit de URL (na delen), met de vorm zoals die in de zin stond."""
    zin = request.args.get("zin", "").strip()[:600]
    vorm = request.args.get("vorm", "").strip()
    return {"sentence": zin, "sentence_form": vorm if vorm and vorm in zin else ""}


def forms_for(word_norm: str) -> list[str]:
    rows = get_db().execute("SELECT form_norm FROM dict_forms WHERE lemma_norm = ?", (word_norm,)).fetchall()
    return sorted({r["form_norm"] for r in rows} | {word_norm})


@bp.route("/bewaar/<int:entry_id>", methods=["GET", "POST"])
@login_required
def save_entry(entry_id):
    db = get_db()
    entry = db.execute("SELECT * FROM dict_entries WHERE id = ?", (entry_id,)).fetchone()
    if not entry:
        abort(404)
    existing = db.execute("SELECT * FROM cards WHERE word_norm = ? ORDER BY id", (entry["lemma_norm"],)).fetchall()
    same_sense = [c for c in existing if c["dict_entry_id"] == entry_id]

    if request.method == "POST":
        f = form_fields()
        if not f["definition"]:
            flash("Vul een uitleg in.")
        else:
            card_id = create_card(
                word=entry["lemma"], pos=entry["pos"], definition=f["definition"],
                source_definition=entry["definition"], source=entry["source"], source_url=entry["source_url"],
                labels=entry["labels"], dict_entry_id=entry_id, book=f["book"], sentence=f["sentence"],
                sentence_form=f["sentence_form"],
                options=f["options"] if len(f["options"]) >= 3 else jload(entry["options"]),
            )
            flash(f"‘{entry['lemma']}’ is bewaard en staat in je wachtrij.")
            return redirect(url_for("main.card", card_id=card_id))

    card = {
        "word": entry["lemma"], "pos": entry["pos"], "definition": entry["definition"],
        "book": last_book(), **shared_sentence(), "options": jload(entry["options"]),
        "source_definition": entry["definition"], "source": entry["source"],
        "source_url": entry["source_url"], "labels": jload(entry["labels"]),
    }
    return render_template(
        "card_form.html", mode="save", card=card, entry=entry, existing=existing,
        same_sense=same_sense, forms=forms_for(entry["lemma_norm"]),
    )


@bp.route("/nieuw", methods=["GET", "POST"])
@login_required
def new_card():
    if request.method == "POST":
        f = form_fields()
        if not f["word"] or not f["definition"]:
            flash("Vul in elk geval het woord en een uitleg in.")
            card = {**f, "labels": []}
        else:
            card_id = create_card(
                word=f["word"], pos=f["pos"], definition=f["definition"], source="Eigen kaart",
                book=f["book"], sentence=f["sentence"], sentence_form=f["sentence_form"], options=f["options"],
            )
            flash(f"‘{f['word']}’ is bewaard en staat in je wachtrij.")
            return redirect(url_for("main.card", card_id=card_id))
    else:
        card = {"word": request.args.get("woord", ""), "pos": "", "definition": "", "book": last_book(),
                **shared_sentence(), "options": [], "labels": []}
    return render_template("card_form.html", mode="new", card=card, entry=None, existing=[],
                           same_sense=[], forms=[norm(card["word"])] if card["word"] else [])


def create_card(*, word, pos, definition, source_definition="", source="", source_url="", labels="[]",
                dict_entry_id=None, book="", sentence="", sentence_form="", options=()) -> int:
    fsrs_json, due = srs.new_card()
    now = srs.iso(srs.now_utc())
    if not isinstance(labels, str):
        labels = jdump(labels)
    cur = get_db().execute(
        """INSERT INTO cards (word, word_norm, pos, definition, source_definition, source, source_url, labels,
           dict_entry_id, book, sentence, sentence_form, options, fsrs, due, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (word, norm(word), pos, definition, source_definition, source, source_url, labels, dict_entry_id,
         book, sentence, sentence_form, jdump(list(options)[:3]), fsrs_json, due, now, now),
    )
    get_db().commit()
    return cur.lastrowid


@bp.route("/kaart/<int:card_id>", methods=["GET", "POST"])
@login_required
def card(card_id):
    db = get_db()
    row = db.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    if not row:
        abort(404)
    if request.method == "POST":
        f = form_fields()
        if not f["word"] or not f["definition"]:
            flash("Woord en uitleg mogen niet leeg zijn.")
        else:
            # Alleen inhoud wijzigen; FSRS-status en geschiedenis blijven staan.
            db.execute(
                """UPDATE cards SET word=?, word_norm=?, pos=?, definition=?, book=?, sentence=?, sentence_form=?,
                   options=?, updated_at=? WHERE id=?""",
                (f["word"], norm(f["word"]), f["pos"], f["definition"], f["book"], f["sentence"],
                 f["sentence_form"], jdump(f["options"][:3]), srs.iso(srs.now_utc()), card_id),
            )
            db.commit()
            flash("Opgeslagen. Je oefengeschiedenis is bewaard.")
            return redirect(url_for("main.card", card_id=card_id))
    reviews = db.execute(
        "SELECT * FROM reviews WHERE card_id = ? ORDER BY reviewed_at DESC LIMIT 20", (card_id,)
    ).fetchall()
    edit = request.args.get("bewerk") == "1" or request.method == "POST"
    data = dict(row)
    has_meaning = any(r["track"] == "betekenis" for r in reviews)
    data["mastery"] = srs.mastery(row["fsrs"], has_meaning)
    data["mastery_use"] = srs.mastery(row["fsrs_use"], bool(row["fsrs_use"]) and any(r["track"] == "gebruik" for r in reviews))
    data["options"] = jload(row["options"])
    data["labels"] = jload(row["labels"])
    data["progress"] = level.word_progress(row, {card_id} if has_meaning else set())
    has_mc = options_for(row, 0) is not None
    return render_template(
        "card.html", card=data, reviews=reviews, edit=edit, has_mc=has_mc,
        forms=forms_for(row["word_norm"]), mode="edit",
    )


@bp.route("/kaart/<int:card_id>/verwijder", methods=["POST"])
@login_required
def delete_card(card_id):
    db = get_db()
    row = db.execute("SELECT word FROM cards WHERE id = ?", (card_id,)).fetchone()
    if row:
        db.execute("DELETE FROM cards WHERE id = ?", (card_id,))
        db.commit()
        flash(f"‘{row['word']}’ is verwijderd.")
    return redirect(url_for("main.words"))


# ---------------------------------------------------------------- Vandaag (dagelijks level)

@bp.route("/vandaag")
@bp.route("/")            # de startpagina is het level van vandaag (url_for geeft "/")
@login_required
def today():
    date = srs.local_date()
    rank = level.rank_info()
    if request.args.get("extra") == "1":
        plan = level.build_extra(seed=random.randrange(1 << 30))
        return render_template("today.html", plan=level.public_plan(plan), state={}, rank=rank, extra=True)

    row = level.get_or_create_day(date, include_new=request.args.get("ook_nieuw") == "1")
    if row is None:
        total = get_db().execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        return render_template("today_empty.html", total=total, rank=rank, path=level.path_info(window=True))
    if row["completed_at"]:
        return render_template(
            "level_done.html", day=row, rank=rank, cal=level.month_calendar(date),
            streak=level.streak_of_stars(date), state=jload(row["state"], {}), plan=jload(row["plan"], {}),
            path=level.path_info(window=True),
        )
    plan = jload(row["plan"], {})
    return render_template("today.html", plan=level.public_plan(plan), state=jload(row["state"], {}), rank=rank,
                           extra=False, path=level.path_info(window=True),
                           new_today=sum(1 for i in plan.get("ophalen", []) if i.get("new")))


@bp.route("/pad", methods=["GET", "POST"])
@login_required
def path():
    if request.method == "POST":
        try:
            n = max(0, min(20, int(request.form.get("nieuw_per_dag", ""))))
        except ValueError:
            n = level.NEW_PER_DAY
        level.set_setting("nieuw_per_dag", str(n))
        flash(f"Je leert voortaan {n} nieuwe {'woord' if n == 1 else 'woorden'} per dag.")
        return redirect(url_for("main.path"))
    return render_template("path.html", path=level.path_info(), choices=[2, 3, 4, 5, 6, 8, 10])


@bp.route("/kaart/<int:card_id>/voorrang", methods=["POST"])
@login_required
def prioritize(card_id):
    db = get_db()
    row = db.execute("SELECT word, status FROM cards WHERE id = ?", (card_id,)).fetchone()
    if row and row["status"] == "wachtrij":
        db.execute("UPDATE cards SET priority = 1 WHERE id = ?", (card_id,))
        db.commit()
        flash(f"‘{row['word']}’ komt bij de volgende nieuwe woorden als eerste aan de beurt.")
    return redirect(url_for("main.card", card_id=card_id))


def _json_error(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


@bp.route("/api/level/answer", methods=["POST"])
@login_required
def api_answer():
    payload = request.get_json(silent=True) or {}
    try:
        if payload.get("extra"):
            if payload.get("round") in ("omgekeerd", "invul"):
                return jsonify(level.check_extra(payload))
            return jsonify({"ok": True, "gained": 0})
        return jsonify(level.answer(srs.local_date(), payload))
    except (ValueError, KeyError, TypeError) as e:
        return _json_error(str(e))


@bp.route("/api/level/wordle", methods=["POST"])
@login_required
def api_wordle():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(level.wordle_guess(srs.local_date(), payload.get("guess", "")))
    except (ValueError, TypeError) as e:
        return _json_error(str(e))


@bp.route("/api/level/finish", methods=["POST"])
@login_required
def api_finish():
    try:
        return jsonify({"ok": True, **level.finish(srs.local_date())})
    except (TypeError, KeyError):
        return _json_error("Geen level voor vandaag.")


# ---------------------------------------------------------------- Mijn woorden

@bp.route("/woorden")
@login_required
def words():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    status = status if status in ("wachtrij", "actief", "afgestudeerd") else ""
    db = get_db()
    where, args = [], []
    if q:
        like = f"%{norm(q)}%"
        where.append("(word_norm LIKE ? OR lower(definition) LIKE ? OR lower(book) LIKE ? OR lower(sentence) LIKE ?)")
        args += [like, f"%{q.lower()}%", f"%{q.lower()}%", f"%{q.lower()}%"]
    if status:
        where.append("status = ?")
        args.append(status)
    order = "word_norm" if q else "created_at DESC, id DESC"
    rows = db.execute(f"SELECT * FROM cards {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY {order}",
                      args).fetchall()
    reviewed = {r[0] for r in db.execute("SELECT DISTINCT card_id FROM reviews WHERE track = 'betekenis'")}
    progress = {c["id"]: level.word_progress(c, reviewed) for c in rows}
    counts = dict(db.execute("SELECT status, COUNT(*) FROM cards GROUP BY status").fetchall())
    return render_template("words.html", cards=rows, q=q, status=status, counts=counts, progress=progress)
