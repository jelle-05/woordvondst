import json

from woordvondst import create_app
from woordvondst.db import get_db
from woordvondst.views import find_lemmas, suggest_list
from woordvondst.wiktionary import clean_gloss, import_wiktionary

ROWS = [
    {"word": "bank", "lang_code": "nl", "pos": "noun", "senses": [
        {"glosses": ["breed houten voorwerp om op te zitten"]},
        {"glosses": ["breed houten voorwerp om op te zitten", "bekleed meubelstuk voor meer mensen"],
         "examples": [{"text": "Ze zaten op de bank naar de tv te kijken."}]},
        {"glosses": ["instelling die geld beheert en uitleent"]},
    ], "forms": [{"form": "banken", "tags": ["plural"]}, {"form": "ev.", "tags": []}]},
    {"word": "schoft", "lang_code": "nl", "pos": "noun", "senses": [
        {"glosses": ["gemeen persoon"], "tags": ["pejorative"], "categories": ["Scheldwoord_in_het_Nederlands"]}],
     "synonyms": [{"word": "ploert"}]},
    {"word": "dweepte", "lang_code": "nl", "pos": "verb", "senses": [
        {"glosses": ["enkelvoud verleden tijd van dwepen"], "tags": ["form-of"], "form_of": [{"word": "dwepen"}]}]},
    {"word": "dwepen", "lang_code": "nl", "pos": "verb", "senses": [
        {"glosses": ["~ met ergens overdreven gek op zijn"], "raw_tags": ["België"]}]},
    {"word": "Amsterdam", "lang_code": "nl", "pos": "name", "senses": [{"glosses": ["hoofdstad"]}]},
    {"word": "bank", "lang_code": "fr", "pos": "noun", "senses": [{"glosses": ["iets Frans"]}]},
]


def test_import(tmp_path):
    src = tmp_path / "raw.jsonl"
    src.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ROWS), encoding="utf-8")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite")})
    with app.app_context():
        stats = import_wiktionary(src)
        db = get_db()
        defs = [r["definition"] for r in db.execute("SELECT definition FROM dict_entries WHERE lemma='bank'")]
        assert defs == ["Bekleed meubelstuk voor meer mensen.", "Instelling die geld beheert en uitleent."]
        ex = db.execute("SELECT example FROM dict_entries WHERE lemma='bank' AND sense_no=1").fetchone()[0]
        assert ex.startswith("Ze zaten")
        labels = json.loads(db.execute("SELECT labels FROM dict_entries WHERE lemma='schoft'").fetchone()[0])
        assert labels == ["pejoratief", "scheldwoord"]
        assert "Belgisch-Nederlands" in db.execute("SELECT labels FROM dict_entries WHERE lemma='dwepen'").fetchone()[0]
        assert find_lemmas("dweepte") == ["dwepen"]
        assert find_lemmas("banken") == ["bank"]
        assert not find_lemmas("ev.")
        assert not find_lemmas("amsterdam")
        assert suggest_list("ban") == ["bank"]
        assert stats["entries"] == 3
        assert db.execute("SELECT COUNT(*) FROM dict_entries WHERE source != 'WikiWoordenboek'").fetchone()[0] == 0


def test_clean_gloss():
    assert clean_gloss("* iemand uit  Afrika") == "Iemand uit Afrika."
    assert clean_gloss("~ met iets") == "~ met iets."
    assert clean_gloss("vroeger (verouderd)") == "Vroeger (verouderd)"
