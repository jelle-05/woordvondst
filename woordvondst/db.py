import json
import re
import sqlite3
import unicodedata
from pathlib import Path

from flask import current_app, g


def dict_path(config) -> str:
    """Het woordenboek staat in een eigen bestand naast de database (eigen gegevens blijven zo klein)."""
    if config.get("DICT_DATABASE"):
        return config["DICT_DATABASE"]
    return str(Path(config["DATABASE"]).with_name("woordenboek.sqlite"))


def connect(config) -> sqlite3.Connection:
    conn = sqlite3.connect(config["DATABASE"], timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    # Onbekende tabelnamen zoekt SQLite eerst in main en daarna in gekoppelde bestanden,
    # dus 'dict_entries' en 'dict_forms' werken in queries gewoon zonder voorvoegsel.
    conn.execute("ATTACH DATABASE ? AS dict", (dict_path(config),))
    conn.execute("PRAGMA dict.journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config)
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def _tables(db, schema: str) -> set[str]:
    return {r[0] for r in db.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table'")}


def split_dictionary(db) -> bool:
    """Eenmalige migratie: woordenboek uit de hoofddatabase naar het eigen bestand verhuizen en de
    foreign key van cards naar dict_entries weghalen (kan niet over bestanden heen). Geeft True als er iets verhuisd is."""
    main = _tables(db, "main")
    if "dict_entries" not in main:
        return False
    db.commit()
    if not db.execute("SELECT 1 FROM dict.dict_entries LIMIT 1").fetchone():
        cols = [r[1] for r in db.execute("PRAGMA main.table_info(dict_entries)")]
        db.execute(f"INSERT INTO dict.dict_entries ({', '.join(cols)}) SELECT {', '.join(cols)} FROM main.dict_entries")
        db.execute("INSERT OR IGNORE INTO dict.dict_forms SELECT form_norm, lemma_norm FROM main.dict_forms")
        db.commit()

    # cards opnieuw opbouwen zonder REFERENCES dict_entries (SQLite kan een constraint niet los verwijderen)
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
        ddl = re.search(r"CREATE TABLE IF NOT EXISTS cards \((.*?)\n\);", schema, re.S).group(1)
        old_cols = {r[1] for r in db.execute("PRAGMA main.table_info(cards)")}
        db.execute("BEGIN")
        db.execute(f"CREATE TABLE main.cards_new ({ddl}\n)")
        new_cols = [r[1] for r in db.execute("PRAGMA main.table_info(cards_new)") if r[1] in old_cols]
        db.execute(f"INSERT INTO main.cards_new ({', '.join(new_cols)}) SELECT {', '.join(new_cols)} FROM main.cards")
        db.execute("DROP TABLE main.cards")
        db.execute("ALTER TABLE main.cards_new RENAME TO cards")
        db.execute("DROP TABLE main.dict_entries")
        db.execute("DROP TABLE IF EXISTS main.dict_forms")
        if db.execute("PRAGMA main.foreign_key_check").fetchone():
            raise RuntimeError("Foreign keys kloppen niet na het verhuizen van het woordenboek.")
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")
    db.execute("VACUUM main")
    return True


def init_db():
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    dict_schema = (Path(__file__).parent / "dict_schema.sql").read_text(encoding="utf-8")
    db = get_db()
    db.executescript(dict_schema)
    # Migraties voor bestaande databases (vóór het schema, zodat nieuwe indexen kunnen verwijzen)
    cols = {r[1] for r in db.execute("PRAGMA main.table_info(dict_entries)")}
    if cols and "example" not in cols:
        db.execute("ALTER TABLE main.dict_entries ADD COLUMN example TEXT NOT NULL DEFAULT ''")
    split_dictionary(db)
    cols = {r[1] for r in db.execute("PRAGMA table_info(cards)")}
    for col in ("fsrs_use", "due_use"):
        if cols and col not in cols:
            db.execute(f"ALTER TABLE cards ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
    for col, ddl in (("status", "TEXT NOT NULL DEFAULT 'wachtrij'"), ("priority", "INTEGER NOT NULL DEFAULT 0"),
                     ("unit", "INTEGER"), ("introduced_on", "TEXT NOT NULL DEFAULT ''"),
                     ("graduated_on", "TEXT NOT NULL DEFAULT ''")):
        if cols and col not in cols:
            db.execute(f"ALTER TABLE cards ADD COLUMN {col} {ddl}")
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


def relink_cards(db) -> None:
    """Na een nieuwe woordenboekimport hebben betekenissen nieuwe id's: koppel kaarten opnieuw via
    (woord, oorspronkelijke brondefinitie). Lukt dat niet, dan vervalt de koppeling; de kaart zelf blijft heel."""
    db.execute(
        """UPDATE main.cards SET dict_entry_id = (
               SELECT e.id FROM dict_entries e
               WHERE e.lemma_norm = cards.word_norm AND e.definition = cards.source_definition
               ORDER BY e.sense_no LIMIT 1)
           WHERE source_definition != '' OR dict_entry_id IS NOT NULL"""
    )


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
    if replace_source:
        relink_cards(db)
    db.commit()
    return count
