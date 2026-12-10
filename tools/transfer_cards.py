"""Kaarten (met planning en oefengeschiedenis) van de ene Woordvondst-database naar de andere zetten.

    python tools/transfer_cards.py export instance/woordvondst.sqlite kaarten.json
    python tools/transfer_cards.py import /opt/woordvondst/data/woordvondst.sqlite kaarten.json

De woordenboekkoppeling wordt opnieuw gezocht op (lemma, definitie), niet op id, zodat het ook werkt als de
woordenboeken los van elkaar geïmporteerd zijn. Kaarten die al bestaan (zelfde woord + uitleg) worden overgeslagen.
"""
import json
import sqlite3
import sys
from pathlib import Path

CARD_COLS = ["word", "word_norm", "pos", "definition", "source_definition", "source", "source_url", "labels",
             "book", "sentence", "sentence_form", "variants", "options", "fsrs", "due", "created_at", "updated_at"]
REVIEW_COLS = ["reviewed_at", "mode", "result", "rating", "answer_text", "due_after"]


def connect(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    dict_file = Path(path).with_name("woordenboek.sqlite")   # woordenboek staat in een eigen bestand
    if dict_file.exists():
        c.execute("ATTACH DATABASE ? AS dict", (str(dict_file),))
    return c


def export(db_path, out):
    c = connect(db_path)
    cards = []
    for r in c.execute("SELECT * FROM cards ORDER BY id"):
        d = {k: r[k] for k in CARD_COLS}
        e = c.execute("SELECT lemma_norm, definition FROM dict_entries WHERE id = ?", (r["dict_entry_id"],)).fetchone() \
            if r["dict_entry_id"] else None
        d["dict_key"] = [e["lemma_norm"], e["definition"]] if e else None
        d["reviews"] = [{k: v[k] for k in REVIEW_COLS}
                        for v in c.execute("SELECT * FROM reviews WHERE card_id = ? ORDER BY reviewed_at", (r["id"],))]
        cards.append(d)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cards, f, ensure_ascii=False, indent=1)
    print(f"{len(cards)} kaarten geëxporteerd naar {out}")


def import_(db_path, src):
    c = connect(db_path)
    cards = json.load(open(src, encoding="utf-8"))
    added = skipped = unlinked = 0
    for d in cards:
        if c.execute("SELECT 1 FROM cards WHERE word_norm = ? AND definition = ?",
                     (d["word_norm"], d["definition"])).fetchone():
            skipped += 1
            continue
        entry_id = None
        if d["dict_key"]:
            row = c.execute("SELECT id FROM dict_entries WHERE lemma_norm = ? AND definition = ?",
                            tuple(d["dict_key"])).fetchone()
            entry_id = row["id"] if row else None
            unlinked += row is None
        cur = c.execute(
            f"INSERT INTO cards ({', '.join(CARD_COLS)}, dict_entry_id) VALUES ({', '.join('?' * len(CARD_COLS))}, ?)",
            [d[k] for k in CARD_COLS] + [entry_id],
        )
        for rv in d["reviews"]:
            c.execute(f"INSERT INTO reviews (card_id, {', '.join(REVIEW_COLS)}) VALUES (?, {', '.join('?' * len(REVIEW_COLS))})",
                      [cur.lastrowid] + [rv[k] for k in REVIEW_COLS])
        added += 1
    c.commit()
    print(f"{added} kaarten toegevoegd, {skipped} bestonden al, {unlinked} zonder woordenboekkoppeling.")


if __name__ == "__main__":
    cmd, db, path = sys.argv[1:4]
    export(db, path) if cmd == "export" else import_(db, path)
