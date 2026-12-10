import getpass
import sqlite3
from datetime import datetime
from pathlib import Path

import click
from fsrs import Card
from werkzeug.security import generate_password_hash

from . import srs
from .db import get_db, import_dictionary, jload

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "data" / "demo_dictionary.json"


def ensure_demo_dictionary():
    if get_db().execute("SELECT COUNT(*) FROM dict_entries").fetchone()[0] == 0 and DEMO.exists():
        import_dictionary(DEMO)


def register(app):
    @app.cli.command("import-dict")
    @click.argument("path", type=click.Path(exists=True, path_type=Path))
    @click.option("--replace-source", default=None, help="Verwijder eerst alle definities met deze bronnaam.")
    def import_dict(path, replace_source):
        """Importeer een woordenboek-JSON."""
        n = import_dictionary(path, replace_source)
        click.echo(f"{n} betekenissen geïmporteerd.")

    @app.cli.command("import-wiktionary")
    @click.argument("path", type=click.Path(exists=True, path_type=Path))
    def import_wikt(path):
        """Importeer WikiWoordenboek uit kaikki.org (raw-wiktextract-data.jsonl.gz). Vervangt het woordenboek."""
        from .wiktionary import import_wiktionary
        stats = import_wiktionary(
            path, progress=lambda n, s: click.echo(f"  {n:>7} regels · {s['senses']} betekenissen")
        )
        click.echo(f"Klaar: {stats['entries']} lemma's, {stats['senses']} betekenissen, "
                   f"{stats['forms']} zoekvormen ({stats['skipped_form_only']} losse verwijsvormen).")

    @app.cli.command("hash-password")
    def hash_password():
        """Maak een wachtwoord-hash voor WOORDVONDST_PASSWORD_HASH."""
        pw = getpass.getpass("Wachtwoord: ")
        if pw != getpass.getpass("Nog een keer: "):
            raise click.ClickException("Wachtwoorden verschillen.")
        click.echo(generate_password_hash(pw))

    @app.cli.command("demo-cards")
    def demo_cards():
        """Bewaar een paar demowoorden als kaarten die nu al te oefenen zijn."""
        from .views import create_card
        db = get_db()
        for lemma in ["lankmoedig", "weemoed", "dwepen", "schroom", "omineus"]:
            e = db.execute("SELECT * FROM dict_entries WHERE lemma = ? ORDER BY sense_no LIMIT 1", (lemma,)).fetchone()
            if not e or db.execute("SELECT 1 FROM cards WHERE dict_entry_id = ?", (e["id"],)).fetchone():
                continue
            cid = create_card(word=e["lemma"], pos=e["pos"], definition=e["definition"],
                              source_definition=e["definition"], source=e["source"], source_url=e["source_url"],
                              labels=e["labels"], dict_entry_id=e["id"], options=jload(e["options"]))
            now = srs.now_utc()
            db.execute("UPDATE cards SET due = ?, fsrs = ?, status = 'actief', introduced_on = ?, unit = 1 WHERE id = ?",
                       (srs.iso(now), Card(card_id=cid, due=now).to_json(), srs.local_date(), cid))
        db.commit()
        click.echo("Demokaarten klaargezet.")

    @app.cli.command("backup")
    @click.argument("target", type=click.Path(path_type=Path))
    def backup(target):
        """Maak een consistente SQLite-back-up (ook terwijl de app draait)."""
        target.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(app.config["DATABASE"])
        dst = sqlite3.connect(target)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        click.echo(f"Back-up geschreven naar {target} ({datetime.now():%Y-%m-%d %H:%M}).")
