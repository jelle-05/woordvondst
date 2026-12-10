import json
import re

import pytest
from werkzeug.security import generate_password_hash

from woordvondst import auth, create_app, level, srs
from woordvondst.db import get_db
from woordvondst.views import create_card


@pytest.fixture
def app(tmp_path):
    auth._fails.clear()
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite"),
                       "PASSWORD_HASH": generate_password_hash("geheim")})


@pytest.fixture
def client(app):
    c = app.test_client()
    tok = re.search(r'name="csrf" value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    c.post("/login", data={"password": "geheim", "csrf": tok})
    c.get("/nieuw")
    with c.session_transaction() as s:
        c.token = s["csrf"]
    return c


def make_due_cards(app, words=("lankmoedig", "weemoed", "dwepen", "schroom", "omineus", "ketterij")):
    with app.app_context():
        db = get_db()
        ids = []
        for w in words:
            e = db.execute("SELECT * FROM dict_entries WHERE lemma = ? ORDER BY sense_no LIMIT 1", (w,)).fetchone()
            cid = create_card(word=e["lemma"], pos=e["pos"], definition=e["definition"], dict_entry_id=e["id"],
                              sentence="Zij dweepte met die band." if w == "dwepen" else "",
                              sentence_form="dweepte" if w == "dwepen" else "",
                              options=json.loads(e["options"]))
            db.execute("UPDATE cards SET due = ?, status = 'actief', unit = 1 WHERE id = ?", (srs.iso(srs.now_utc()), cid))
            ids.append(cid)
        db.commit()
        return ids


def post(client, url, body):
    return client.post(url, json=body, headers={"X-CSRF": client.token}).get_json()


def test_plan_is_stable_and_hides_answers(app, client):
    make_due_cards(app)
    html1 = client.get("/vandaag").get_data(as_text=True)
    html2 = client.get("/vandaag").get_data(as_text=True)
    plan = lambda h: json.loads(re.search(r'id="plan-data" type="application/json">(.*?)</script>', h, re.S).group(1))
    assert plan(html1) == plan(html2)
    p = plan(html1)
    assert len(p["ophalen"]) == 6 and len(p["koppel"]) == 4
    assert p["wordle"] and "answer" not in p["wordle"] and "word" not in p["wordle"]


def test_csrf_on_api(app, client):
    make_due_cards(app)
    client.get("/vandaag")
    r = client.post("/api/level/answer", json={"round": "koppel", "mistakes": 0})
    assert r.status_code == 400


def test_full_level(app, client):
    ids = make_due_cards(app)
    client.get("/vandaag")
    date = srs.local_date()

    # Ronde 1: ophalen. Eén fout -> mag één keer opnieuw.
    for cid in ids[1:]:
        assert post(client, "/api/level/answer", {"round": "ophalen", "id": cid, "result": "wist"})["gained"] == 10
    r = post(client, "/api/level/answer", {"round": "ophalen", "id": ids[0], "result": "opnieuw"})
    assert r["requeue"] is True
    r = post(client, "/api/level/answer", {"round": "ophalen", "id": ids[0], "result": "wist"})
    assert r["gained"] == 3 and not r.get("requeue")
    assert post(client, "/api/level/answer", {"round": "ophalen", "id": ids[1], "result": "wist"})["duplicate"]

    with app.app_context():
        db = get_db()
        # Succes start het gebruiksspoor (morgen)
        started = db.execute("SELECT COUNT(*) FROM cards WHERE fsrs_use != ''").fetchone()[0]
        assert started == 6
        assert db.execute("SELECT COUNT(*) FROM reviews WHERE track='betekenis'").fetchone()[0] == 7

    # Ronde 2: koppelen
    assert post(client, "/api/level/answer", {"round": "koppel", "mistakes": 1})["gained"] == 4 * 5 - 3

    # Woord van de dag
    with app.app_context():
        target = json.loads(level.get_day(date)["plan"])["wordle"]["answer"]
    bad = post(client, "/api/level/wordle", {"guess": "x" * len(target)})
    assert not bad["ok"]
    res = post(client, "/api/level/wordle", {"guess": target})
    assert res["solved"] and res["gained"] == 40 and res["pattern"] == [2] * len(target)

    fin = post(client, "/api/level/finish", {})
    assert fin["stars"] == 2   # 6 schoon van 7 gescoorde items (~86%)
    html = client.get("/vandaag").get_data(as_text=True)
    assert "Level van vandaag gehaald" in html and "Extra oefenen" in html
    with app.app_context():
        assert level.total_xp() == 5 * 10 + 1 + 3 + 17 + 40 + 20   # 'opnieuw' geeft 1 XP voor de moeite


def test_use_track_typed_and_gap(app, client):
    ids = make_due_cards(app, ("dwepen", "weemoed", "schroom"))
    with app.app_context():
        db = get_db()
        for cid in ids:   # gebruiksspoor gestart en nu aan de beurt
            js, _ = srs.new_card()
            db.execute("UPDATE cards SET fsrs_use = ?, due_use = ? WHERE id = ?", (js, srs.iso(srs.now_utc()), cid))
        db.commit()
    client.get("/vandaag")
    with app.app_context():
        plan = json.loads(level.get_day(srs.local_date())["plan"])
    invul = {i["id"]: i for i in plan["invul"]}
    omg = {i["id"]: i for i in plan["omgekeerd"]}
    assert ids[0] in invul or ids[0] in omg
    if ids[0] in invul:
        assert invul[ids[0]]["answer"] == "dweepte" and invul[ids[0]]["kind"] == "boek"
        r = post(client, "/api/level/answer", {"round": "invul", "id": ids[0], "answer": "dweepte"})
        assert r["result"] == "gebruik_goed"
    other = next(iter(omg.values()))
    r = post(client, "/api/level/answer", {"round": "omgekeerd", "id": other["id"], "answer": "verkeerd", "hints": 0})
    assert r["result"] == "gebruik_fout" and r["word"]
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM reviews WHERE track='gebruik'").fetchone()[0] >= 1


def test_check_typed_forms_and_typo(app):
    with app.app_context():
        db = get_db()
        e = db.execute("SELECT * FROM dict_entries WHERE lemma='lankmoedig'").fetchone()
        cid = create_card(word="lankmoedig", pos="bn", definition=e["definition"], dict_entry_id=e["id"])
        card = db.execute("SELECT * FROM cards WHERE id=?", (cid,)).fetchone()
        assert level.check_typed(card, "Lankmoedige")["correct"]
        near = level.check_typed(card, "lankmoedih")
        assert near["correct"] and near["near"]
        assert not level.check_typed(card, "lankmoed")["correct"]


def test_extra_mode_changes_nothing(app, client):
    ids = make_due_cards(app)
    client.get("/vandaag")
    html = client.get("/vandaag?extra=1").get_data(as_text=True)
    assert "telt niet mee" in html
    r = post(client, "/api/level/answer", {"extra": True, "round": "omgekeerd", "id": ids[0], "answer": "lankmoedig"})
    assert r["correct"] and r["gained"] == 0
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
        assert level.total_xp() == 0


def test_wordle_not_from_todays_level(app, client):
    due = make_due_cards(app, ("lankmoedig", "weemoed", "dwepen", "schroom", "omineus"))
    with app.app_context():
        db = get_db()
        later = []
        for w in ("wrevel", "vermetel", "bedeesd"):   # bewaard en geoefend, maar vandaag niet aan de beurt
            e = db.execute("SELECT * FROM dict_entries WHERE lemma = ?", (w,)).fetchone()
            cid = create_card(word=w, pos=e["pos"], definition=e["definition"], dict_entry_id=e["id"])
            db.execute("""INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, due_after)
                          VALUES (?, 'x', 'open', 'wist', 3, 'x')""", (cid,))
            db.execute("UPDATE cards SET status = 'actief', unit = 1, due = '2999-01-01' WHERE id = ?", (cid,))
            later.append(cid)
        db.commit()
    client.get("/vandaag")
    with app.app_context():
        plan = json.loads(level.get_day(srs.local_date())["plan"])
    in_level = {i["id"] for k in ("ophalen", "koppel", "omgekeerd", "invul") for i in plan[k]}
    assert set(due) <= in_level
    assert plan["wordle"]["id"] in set(later) - in_level

    # Ongeldige pogingen kosten geen beurt
    target = plan["wordle"]["answer"]
    assert not post(client, "/api/level/wordle", {"guess": "q" * len(target)})["ok"]
    assert not post(client, "/api/level/wordle", {"guess": target[:-1]})["ok"]
    with app.app_context():
        assert "wordle" not in json.loads(level.get_day(srs.local_date())["state"])


def queue_cards(app, words):
    with app.app_context():
        db = get_db()
        ids = []
        for w in words:
            e = db.execute("SELECT * FROM dict_entries WHERE lemma = ? ORDER BY sense_no LIMIT 1", (w,)).fetchone()
            ids.append(create_card(word=w, pos=e["pos"], definition=e["definition"], dict_entry_id=e["id"]))
        return ids


DEMO_WORDS = ("ketterij", "lankmoedig", "weemoed", "schoft", "ijdel", "weleer", "ootmoedig", "dwepen", "nijd", "schroom")


def test_intake_four_new_per_day_and_units(app, client):
    ids = queue_cards(app, DEMO_WORDS)
    client.get("/vandaag")
    client.get("/vandaag")   # nog een keer openen voegt niets toe
    with app.app_context():
        db = get_db()
        active = db.execute("SELECT id, unit, introduced_on FROM cards WHERE status = 'actief'").fetchall()
        assert len(active) == 4 and all(r["unit"] == 1 for r in active)
        assert db.execute("SELECT COUNT(*) FROM cards WHERE status = 'wachtrij'").fetchone()[0] == 6
        plan = json.loads(level.get_day(srs.local_date())["plan"])
        assert sorted(i["id"] for i in plan["ophalen"]) == sorted(r["id"] for r in active)
        assert all(i["new"] for i in plan["ophalen"])
        # Instelbaar: meer per dag geeft dezelfde dag extra instroom (idempotent per dag)
        level.set_setting("nieuw_per_dag", "6")
        assert len(level.intake(srs.local_date())) == 2
        # Eenheden van 8: woord 9 en 10 komen in eenheid 2
        level.set_setting("nieuw_per_dag", "10")
        level.intake(srs.local_date())
        units = [r[0] for r in db.execute("SELECT unit FROM cards ORDER BY unit")]
        assert units.count(1) == 8 and units.count(2) == 2
    assert len(ids) == 10


def test_priority_goes_first(app, client):
    ids = queue_cards(app, DEMO_WORDS)
    client.post(f"/kaart/{ids[-1]}/voorrang", data={"csrf": client.token})
    client.get("/vandaag")
    with app.app_context():
        assert get_db().execute("SELECT status FROM cards WHERE id = ?", (ids[-1],)).fetchone()[0] == "actief"


def test_brake_when_many_reviews_due(app, client):
    with app.app_context():
        db = get_db()
        for i in range(14):   # 14 herhalingen staan klaar
            cid = create_card(word=f"woord{i}", pos="zn", definition=f"Uitleg {i}.")
            db.execute("UPDATE cards SET status='actief', unit=1, due=? WHERE id=?", (srs.iso(srs.now_utc()), cid))
            db.execute("INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, due_after) VALUES (?, 'x', 'open', 'wist', 3, 'x')", (cid,))
        db.commit()
    queue_cards(app, DEMO_WORDS)
    client.get("/vandaag")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM cards WHERE introduced_on = ? AND word NOT LIKE 'woord%'",
                                (srs.local_date(),)).fetchone()[0] == 2   # 16 - 14
        plan = json.loads(level.get_day(srs.local_date())["plan"])
        assert len(plan["ophalen"]) == level.MAX_RECALL


def test_graduate_check_and_fall_back(app, client):
    from fsrs import Card, State
    from datetime import timedelta
    ids = make_due_cards(app, ("lankmoedig", "weemoed", "dwepen", "schroom", "omineus", "ketterij"))
    strong = Card(stability=40.0, difficulty=5.0, state=State.Review, step=None,
                  due=srs.now_utc() - timedelta(minutes=1), last_review=srs.now_utc() - timedelta(days=40)).to_json()
    with app.app_context():
        db = get_db()
        db.execute("UPDATE cards SET fsrs = ?, fsrs_use = ?, due = ? WHERE id = ?",
                   (strong, strong, srs.iso(srs.now_utc()), ids[0]))
        db.execute("INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, due_after) VALUES (?, 'x', 'open', 'wist', 3, 'x')", (ids[0],))
        assert level.update_status(ids[0]) == "afgestudeerd"
        db.commit()
    client.get("/vandaag")
    with app.app_context():
        plan = json.loads(level.get_day(srs.local_date())["plan"])
    item = next(i for i in plan["ophalen"] if i["id"] == ids[0])
    assert item["check"]
    r = post(client, "/api/level/answer", {"round": "ophalen", "id": ids[0], "result": "opnieuw"})
    assert r["path"] == {"event": "terug", "word": "lankmoedig"}
    html = client.get("/pad").get_data(as_text=True)
    assert "Eenheid 1" in html and "Wachtrij" in html


def test_home_is_level_start(app, client):
    queue_cards(app, DEMO_WORDS)
    html = client.get("/").get_data(as_text=True)
    assert "data-level-start" in html and "Level van vandaag" in html and 'id="q"' in html
    assert "met meerkeuze" in html


def test_new_words_multiple_choice_then_open(app, client):
    ids = queue_cards(app, DEMO_WORDS[:4])
    client.get("/")
    with app.app_context():
        plan = json.loads(level.get_day(srs.local_date())["plan"])
    items = {i["id"]: i for i in plan["ophalen"]}
    assert all(i["mode"] == "mc" and i["mc_left"] == 3 for i in items.values() if i["options"])
    r = post(client, "/api/level/answer", {"round": "ophalen", "id": ids[0], "result": "mc_goed"})
    assert r["gained"] == 6 and not r.get("requeue")
    with app.app_context():
        db = get_db()
        rev = db.execute("SELECT rating, mode FROM reviews WHERE card_id = ?", (ids[0],)).fetchone()
        assert rev["rating"] == 2 and rev["mode"] == "meerkeuze"   # Hard: korter interval
        assert db.execute("SELECT fsrs_use FROM cards WHERE id = ?", (ids[0],)).fetchone()[0]   # gebruiksspoor start
        card = db.execute("SELECT * FROM cards WHERE id = ?", (ids[0],)).fetchone()
        for d in ("2026-01-01", "2026-01-02"):   # nog twee oefendagen -> drie in totaal
            db.execute("INSERT INTO reviews (card_id, reviewed_at, mode, result, rating, due_after) VALUES (?, ?, 'meerkeuze', 'mc_goed', 2, 'x')", (ids[0], d + "T10:00:00+00:00"))
        days = level.practice_days()
        assert level.recall_item(card, {ids[0]}, days=days[ids[0]])["mode"] == "open"
        assert level.recall_item(card, set(), days=0, check=True)["mode"] == "open"
    r = post(client, "/api/level/answer", {"round": "ophalen", "id": ids[1], "result": "mc_fout"})
    assert r["requeue"] is True


def test_path_page_and_setting(client):
    assert "Nieuwe woorden per dag" in client.get("/pad").get_data(as_text=True)
    r = client.post("/pad", data={"csrf": client.token, "nieuw_per_dag": "6"})
    assert r.status_code == 302
    assert 'value="6" selected' in client.get("/pad").get_data(as_text=True)


def test_ranks():
    assert level.rank_info(0)["name"] == "Lezer"
    r = level.rank_info(500)
    assert r["name"] == "Woordvinder" and r["next_name"] == "Woordkenner" and r["to_next"] == 400


def test_mastery():
    js, _ = srs.new_card()
    assert srs.mastery(js) == "nieuw"
    j2, *_ = srs.review(js, "wist")
    assert srs.mastery(j2) in ("lerend", "bekend")
