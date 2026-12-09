import json
import sqlite3
import unicodedata
from pathlib import Path

from flask import current_app, g


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        g.db = conn
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    db = get_db()
    # Migraties voor bestaande databases (vóór het schema, zodat nieuwe indexen kunnen verwijzen)
    cols = {r[1] for r in db.execute("PRAGMA table_info(dict_entries)")}
    if cols and "example" not in cols:
        db.execute("ALTER TABLE dict_entries ADD COLUMN example TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in db.execute("PRAGMA table_info(cards)")}
    for col in ("fsrs_use", "due_use"):
        if cols and col not in cols:
            db.execute(f"ALTER TABLE cards ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in db.execute("PRAGMA table_info(reviews)")}
    if cols and "track" not in cols:
        db.execute("ALTER TABLE reviews ADD COLUMN track TEXT NOT NULL DEFAULT 'betekenis'")
    db.executescript(schema)


def norm(text: str) -> str:
    """Normaliseer voor opzoeken: kleine letters, zonder accenten en randspaties."""
    text = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def jload(value, default=None):
    try:
        return json.loads(value) if value else (default if default is not None else [])
    except (TypeError, ValueError):
        return default if default is not None else []


def jdump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def import_dictionary(path: Path, replace_source: str | None = None) -> int:
    """Importeer een woordenboek-JSON (formaat van data/demo_dictionary.json)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    db = get_db()
    if replace_source:
        db.execute("DELETE FROM dict_entries WHERE source = ?", (replace_source,))
    count = 0
    source = data.get("source", "")
    source_url = data.get("source_url", "")
    for entry in data["entries"]:
        lemma = entry["lemma"]
        ln = norm(lemma)
        for i, sense in enumerate(entry["senses"], start=1):
            db.execute(
                """INSERT INTO dict_entries
                   (lemma, lemma_norm, pos, sense_no, definition, labels, synonyms, options, source, source_url,
                    example)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    lemma, ln, entry.get("pos", ""), i, sense["definition"],
                    jdump(sense.get("labels", [])), jdump(sense.get("synonyms", entry.get("synonyms", []))),
                    jdump(sense.get("options", [])), source, sense.get("source_url", source_url),
                    sense.get("example", ""),
                ),
            )
            count += 1
        for form in [lemma, *entry.get("forms", [])]:
            db.execute("INSERT OR IGNORE INTO dict_forms VALUES (?,?)", (norm(form), ln))
    db.commit()
    return count
