from flask import (Blueprint, abort, flash, jsonify, redirect, render_template, request,
                   url_for)

from . import srs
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


@bp.app_context_processor
def nav_counts():
    try:
        n = get_db().execute("SELECT COUNT(*) FROM cards WHERE due <= ?", (srs.iso(srs.now_utc()),)).fetchone()[0]
    except Exception:
        n = 0
    return {"due_count": n, "pos_labels": POS_LABELS}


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


@bp.route("/")
@login_required
def index():
    return redirect(url_for("main.lookup"))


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
    return render_template("lookup.html", q=q, groups=groups, suggestions=suggestions, saved=saved)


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
            flash(f"‘{entry['lemma']}’ is bewaard. Je oefent het vanaf morgen.")
            return redirect(url_for("main.card", card_id=card_id))

    card = {
        "word": entry["lemma"], "pos": entry["pos"], "definition": entry["definition"],
        "book": last_book(), "sentence": "", "sentence_form": "", "options": jload(entry["options"]),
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
            flash(f"‘{f['word']}’ is bewaard. Je oefent het vanaf morgen.")
            return redirect(url_for("main.card", card_id=card_id))
    else:
        card = {"word": request.args.get("woord", ""), "pos": "", "definition": "", "book": last_book(),
                "sentence": "", "sentence_form": "", "options": [], "labels": []}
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
    data["options"] = jload(row["options"])
    data["labels"] = jload(row["labels"])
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


# ---------------------------------------------------------------- Vandaag

@bp.route("/vandaag")
@login_required
def today():
    db = get_db()
    now = srs.now_utc()
    include_new = request.args.get("ook_nieuw") == "1"
    cutoff = srs.iso(now)
    row = db.execute("SELECT * FROM cards WHERE due <= ? ORDER BY due, id LIMIT 1", (cutoff,)).fetchone()
    if row is None and include_new:
        row = db.execute(
            """SELECT * FROM cards WHERE due <= ? AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.card_id = cards.id)
               ORDER BY created_at, id LIMIT 1""",
            (srs.iso(srs.start_of_tomorrow(now)),),
        ).fetchone()
    learn_ahead = False
    if row is None:
        row = db.execute(
            "SELECT * FROM cards WHERE due <= ? ORDER BY due LIMIT 1", (srs.iso(now + srs.LEARN_AHEAD),)
        ).fetchone()
        learn_ahead = row is not None

    midnight = srs.start_of_tomorrow(now) - srs.timedelta(days=1)
    done_today = db.execute("SELECT COUNT(*) FROM reviews WHERE reviewed_at >= ?", (srs.iso(midnight),)).fetchone()[0]
    remaining = db.execute("SELECT COUNT(*) FROM cards WHERE due <= ?", (cutoff,)).fetchone()[0]

    if row is None:
        new_waiting = db.execute(
            """SELECT COUNT(*) FROM cards WHERE due <= ? AND NOT EXISTS
               (SELECT 1 FROM reviews r WHERE r.card_id = cards.id)""",
            (srs.iso(srs.start_of_tomorrow(now)),),
        ).fetchone()[0]
        nxt = db.execute("SELECT due FROM cards ORDER BY due LIMIT 1").fetchone()
        total = db.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        return render_template("today_done.html", done_today=done_today, new_waiting=new_waiting,
                               next_due=nxt["due"] if nxt else None, total=total)

    card = dict(row)
    card["labels"] = jload(row["labels"])
    reps = db.execute("SELECT COUNT(*) FROM reviews WHERE card_id = ?", (row["id"],)).fetchone()[0]
    options = options_for(row, seed=row["id"] * 31 + reps)
    return render_template("today.html", card=card, options=options, done_today=done_today,
                           remaining=max(remaining, 1), is_new=reps == 0, learn_ahead=learn_ahead,
                           include_new=include_new)


@bp.route("/vandaag/<int:card_id>", methods=["POST"])
@login_required
def review(card_id):
    db = get_db()
    row = db.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    result = request.form.get("result", "")
    if not row or result not in srs.RESULTS:
        abort(400)
    fsrs_json, due, mode, rating = srs.review(row["fsrs"], result)
    now = srs.iso(srs.now_utc())
    db.execute("UPDATE cards SET fsrs = ?, due = ? WHERE id = ?", (fsrs_json, due, card_id))
    db.execute(
        "INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, answer_text, due_after) VALUES (?,?,?,?,?,?,?)",
        (card_id, now, mode, result, rating, request.form.get("answer", "")[:2000], due),
    )
    db.commit()
    return redirect(url_for("main.today", ook_nieuw=request.form.get("ook_nieuw") or None))


# ---------------------------------------------------------------- Mijn woorden

@bp.route("/woorden")
@login_required
def words():
    q = request.args.get("q", "").strip()
    db = get_db()
    if q:
        like = f"%{norm(q)}%"
        rows = db.execute(
            """SELECT * FROM cards WHERE word_norm LIKE ? OR lower(definition) LIKE ? OR lower(book) LIKE ?
               OR lower(sentence) LIKE ? ORDER BY word_norm""",
            (like, f"%{q.lower()}%", f"%{q.lower()}%", f"%{q.lower()}%"),
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM cards ORDER BY created_at DESC, id DESC").fetchall()
    return render_template("words.html", cards=rows, q=q)
