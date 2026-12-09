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

    # Nieuw: pas morgen, maar 'toch nu spelen' kan
    assert "Toch nu spelen" in client.get("/vandaag").get_data(as_text=True)
    html = client.get("/vandaag?ook_nieuw=1").get_data(as_text=True)
    assert "plan-data" in html and '"ketterij"' in html and '"correct": true' in html  # demo-opties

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
