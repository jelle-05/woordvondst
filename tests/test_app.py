import re
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from woordvondst import create_app, srs
from woordvondst.db import get_db


@pytest.fixture
def app(tmp_path):
    from woordvondst import auth
    auth._fails.clear()
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite"),
                       "PASSWORD_HASH": generate_password_hash("geheim")})


@pytest.fixture
def client(app):
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    r = c.post("/login", data={"password": "geheim", "csrf": token})
    assert r.status_code == 302
    c.token = token
    return c


def csrf(client):
    client.get("/nieuw")  # elke pagina met een formulier zet het token
    with client.session_transaction() as s:
        return s["csrf"]


def test_login_required(app):
    assert app.test_client().get("/zoek").status_code == 302


def test_wrong_password_and_rate_limit(app):
    c = app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        tok = s["csrf"]
    for _ in range(6):
        r = c.post("/login", data={"password": "fout", "csrf": tok})
    assert "Te veel pogingen" in r.get_data(as_text=True)


def test_csrf_enforced(client):
    assert client.post("/nieuw", data={"word": "x", "definition": "y"}).status_code == 400


def test_lookup_inflected_form(client):
    html = client.get("/zoek?q=ketterijen").get_data(as_text=True)
    assert "ketterij" in html and "Gevonden via" in html
    assert "geloofsopvatting" in html
    assert "figuurlijk" in html


def test_suggest(client):
    assert "ketterij" in client.get("/api/suggest?q=ket").get_json()


def test_full_flow(app, client):
    with app.app_context():
        entry = get_db().execute("SELECT id FROM dict_entries WHERE lemma='ketterij' AND sense_no=1").fetchone()["id"]
    r = client.post(f"/bewaar/{entry}", data={
        "csrf": csrf(client), "definition": "Afwijkende geloofsleer.", "book": "De naam van de roos",
        "sentence": "Zij werden van ketterijen beschuldigd.", "sentence_form": "ketterijen",
    })
    assert r.status_code == 302
    card_id = int(r.headers["Location"].rsplit("/", 1)[1])

    # Bewaard -> wachtrij; het eerste level van de dag laat het instromen als nieuw woord
    with app.app_context():
        assert get_db().execute("SELECT status FROM cards WHERE id=?", (card_id,)).fetchone()[0] == "wachtrij"
    html = client.get("/vandaag").get_data(as_text=True)
    assert "plan-data" in html and '"ketterij"' in html and '"correct": true' in html  # demo-opties
    assert "data-level-start" in html and "1</b> nieuw" in html

    # Bewaard als tweede betekenis -> waarschuwing
    assert "al bewaard" in client.get(f"/bewaar/{entry}").get_data(as_text=True)

    # Oefenen: goed na hint = Hard
    r = client.post("/api/level/answer", json={"round": "ophalen", "id": card_id, "result": "hint_goed"},
                    headers={"X-CSRF": csrf(client)})
    assert r.get_json()["ok"]
    with app.app_context():
        db = get_db()
        rev = db.execute("SELECT * FROM reviews WHERE card_id=?", (card_id,)).fetchone()
        assert rev["rating"] == 2 and rev["mode"] == "hint"
        due_before = db.execute("SELECT due, fsrs FROM cards WHERE id=?", (card_id,)).fetchone()

    # Bewerken behoudt geschiedenis en planning
    client.post(f"/kaart/{card_id}", data={"csrf": csrf(client), "word": "ketterij", "pos": "zn",
                                           "definition": "Duidelijkere uitleg.", "book": "", "sentence": ""})
    with app.app_context():
        db = get_db()
        after = db.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        assert after["definition"] == "Duidelijkere uitleg."
        assert after["due"] == due_before["due"] and after["fsrs"] == due_before["fsrs"]
        assert db.execute("SELECT COUNT(*) FROM reviews WHERE card_id=?", (card_id,)).fetchone()[0] == 1

    assert "Duidelijkere uitleg" in client.get("/woorden?q=duidelijk").get_data(as_text=True)


def test_manual_card(client):
    r = client.post("/nieuw", data={"csrf": csrf(client), "word": "zwerk", "pos": "zn",
                                    "definition": "De lucht, het wolkendek.", "book": "", "sentence": ""})
    assert r.status_code == 302
    assert "zwerk" in client.get("/woorden").get_data(as_text=True)


def test_pwa_public_and_versioned(app, client):
    anon = app.test_client()
    m = anon.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.mimetype == "application/manifest+json"
    data = m.get_json()
    assert data["display"] == "standalone" and data["share_target"]["action"] == "/deel"
    for icon in data["icons"]:
        assert anon.get(icon["src"]).status_code == 200
    sw = anon.get("/sw.js")
    assert sw.status_code == 200 and sw.mimetype == "text/javascript"
    version = app.config["STATIC_VERSION"]
    body = sw.get_data(as_text=True)
    assert version in body and f"/static/css/app.css?v={version}" in body and "/static/fonts/poppins-400.woff2\"" in body
    assert anon.get("/offline").status_code == 200
    html = client.get("/zoek").get_data(as_text=True)
    assert f"app.css?v={version}" in html and 'rel="manifest"' in html


def test_share_single_word_and_sentence(client):
    r = client.get("/deel?text=%E2%80%9Cketterijen%E2%80%9D")
    assert r.status_code == 302 and "/zoek?q=ketterijen" in r.headers["Location"]

    text = "Hij las het boek. Zij werden van ketterijen beschuldigd door de kerk! https://example.org/x"
    html = client.get("/deel", query_string={"text": text, "title": "Mijn boek"}).get_data(as_text=True)
    assert "Welk woord wil je bewaren" in html and "example.org" not in html
    link = re.search(r'href="(/zoek\?q=ketterijen[^"]*)"', html).group(1).replace("&amp;", "&")
    assert "zin=Zij+werden+van+ketterijen+beschuldigd+door+de+kerk" in link

    page = client.get(link).get_data(as_text=True)
    save = re.search(r'href="(/bewaar/\d+\?[^"]*)"', page).group(1).replace("&amp;", "&")
    assert "vorm=ketterijen" in save
    form = client.get(save).get_data(as_text=True)
    assert "Zij werden van ketterijen beschuldigd door de kerk!</textarea>" in form
    assert 'name="sentence_form" value="ketterijen"' in form


def test_shared_passage_strips_attribution():
    from woordvondst.views import shared_passage
    assert shared_passage("", "“Hij zweeg. Ze knikte.” — De avonden, Reve https://x.nl/a", "") == "Hij zweeg. Ze knikte."
    assert shared_passage("Titel", "", "") == "Titel"


def test_sentence_around():
    from woordvondst.views import sentence_around
    p = "Eerste zin. Tweede zin met woord? Derde."
    assert sentence_around(p, p.index("woord")) == "Tweede zin met woord?"
    assert sentence_around(p, 0) == "Eerste zin."


OLD_LAYOUT = """
CREATE TABLE dict_entries (id INTEGER PRIMARY KEY, lemma TEXT NOT NULL, lemma_norm TEXT NOT NULL,
    pos TEXT NOT NULL DEFAULT '', sense_no INTEGER NOT NULL DEFAULT 1, definition TEXT NOT NULL,
    labels TEXT NOT NULL DEFAULT '[]', synonyms TEXT NOT NULL DEFAULT '[]', options TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', example TEXT NOT NULL DEFAULT '');
CREATE TABLE dict_forms (form_norm TEXT NOT NULL, lemma_norm TEXT NOT NULL, PRIMARY KEY (form_norm, lemma_norm));
CREATE TABLE cards (id INTEGER PRIMARY KEY, word TEXT NOT NULL, word_norm TEXT NOT NULL, pos TEXT NOT NULL DEFAULT '',
    definition TEXT NOT NULL, source_definition TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '', labels TEXT NOT NULL DEFAULT '[]',
    dict_entry_id INTEGER REFERENCES dict_entries(id) ON DELETE SET NULL, book TEXT NOT NULL DEFAULT '',
    sentence TEXT NOT NULL DEFAULT '', sentence_form TEXT NOT NULL DEFAULT '', variants TEXT NOT NULL DEFAULT '[]',
    options TEXT NOT NULL DEFAULT '[]', fsrs TEXT NOT NULL, due TEXT NOT NULL, fsrs_use TEXT NOT NULL DEFAULT '',
    due_use TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE reviews (id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    reviewed_at TEXT NOT NULL, mode TEXT NOT NULL, result TEXT NOT NULL, rating INTEGER NOT NULL,
    answer_text TEXT NOT NULL DEFAULT '', due_after TEXT NOT NULL, track TEXT NOT NULL DEFAULT 'betekenis');
INSERT INTO dict_entries (id, lemma, lemma_norm, definition, source) VALUES (7, 'ketterij', 'ketterij', 'Dwaalleer.', 'Test');
INSERT INTO dict_forms VALUES ('ketterijen', 'ketterij'), ('ketterij', 'ketterij');
INSERT INTO cards (id, word, word_norm, definition, source_definition, dict_entry_id, fsrs, due, created_at, updated_at)
    VALUES (1, 'ketterij', 'ketterij', 'Afwijkende leer.', 'Dwaalleer.', 7, '{}', 'x', 'x', 'x');
INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, due_after) VALUES (1, 'x', 'open', 'wist', 3, 'x');
"""


def test_dictionary_split_migration(tmp_path):
    import sqlite3
    old = sqlite3.connect(tmp_path / "w.sqlite")
    old.executescript(OLD_LAYOUT)
    old.close()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "w.sqlite")})
    assert (tmp_path / "woordenboek.sqlite").exists()
    with app.app_context():
        db = get_db()
        main_tables = {r[0] for r in db.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
        assert "dict_entries" not in main_tables and "dict_forms" not in main_tables
        assert not db.execute("PRAGMA main.foreign_key_list(cards)").fetchall()
        card = db.execute("SELECT * FROM cards WHERE id = 1").fetchone()
        assert card["dict_entry_id"] == 7 and card["definition"] == "Afwijkende leer."
        assert card["status"] == "actief" and card["unit"] == 1   # al geoefend -> meteen op het pad
        assert db.execute("SELECT COUNT(*) FROM reviews WHERE card_id = 1").fetchone()[0] == 1
        assert db.execute("SELECT lemma_norm FROM dict_forms WHERE form_norm='ketterijen'").fetchone()[0] == "ketterij"
        # Kaart verwijderen ruimt de geschiedenis nog steeds op (foreign key binnen main)
        db.execute("DELETE FROM cards WHERE id = 1")
        assert db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    # Tweede start: niets meer te doen
    create_app({"TESTING": True, "DATABASE": str(tmp_path / "w.sqlite")})


def test_relink_after_reimport(app):
    from woordvondst.db import relink_cards
    from woordvondst.views import create_card
    with app.app_context():
        db = get_db()
        e = db.execute("SELECT * FROM dict_entries WHERE lemma='ketterij' AND sense_no=1").fetchone()
        cid = create_card(word="ketterij", pos="zn", definition="Eigen uitleg.", source_definition=e["definition"],
                          dict_entry_id=e["id"])
        # Woordenboek opnieuw geïmporteerd: zelfde betekenis krijgt een ander id
        db.execute("UPDATE dict_entries SET id = id + 1000 WHERE id = ?", (e["id"],))
        relink_cards(db)
        assert db.execute("SELECT dict_entry_id FROM cards WHERE id=?", (cid,)).fetchone()[0] == e["id"] + 1000


def test_srs_mapping_intervals():
    fresh, _ = srs.new_card()
    good, due_good, *_ = srs.review(fresh, "wist")
    hard, due_hard, *_ = srs.review(fresh, "hint_goed")
    again, due_again, *_ = srs.review(fresh, "opnieuw")
    now = srs.now_utc()
    assert srs.parse(due_again) - now < timedelta(minutes=15)
    assert srs.parse(due_good) > srs.parse(due_hard)


def test_new_card_due_tomorrow():
    _, due = srs.new_card()
    d = srs.parse(due).astimezone(srs.TZ)
    assert d.hour == 0 and d.date() > srs.now_utc().astimezone(srs.TZ).date()


def test_auto_distractors_exclude_synonyms_and_similar(app):
    from woordvondst.options import auto_distractors, too_similar
    assert too_similar("Verlegen aarzeling om iets te zeggen.", "Verlegen en stil, aarzeling.")
    with app.app_context():
        db = get_db()
        db.execute("""INSERT INTO cards (id, word, word_norm, pos, definition, labels, options, fsrs, due, created_at, updated_at)
                      VALUES (99,'lankmoedig','lankmoedig','bn','Geduldig en vergevingsgezind.','[]','[]','{}','x','x','x')""")
        card = db.execute("SELECT * FROM cards WHERE id=99").fetchone()
        opts = auto_distractors(card)
        assert len(opts) == 3
        assert all("eduldig" not in o for o in opts)
