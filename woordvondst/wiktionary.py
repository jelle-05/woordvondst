"""Import van het Nederlandstalige WikiWoordenboek via de wiktextract-extractie van kaikki.org.

Bron:    https://kaikki.org/nlwiktionary/rawdata.html  (raw-wiktextract-data.jsonl.gz, ~130 MB)
Inhoud:  WikiWoordenboek (nl.wiktionary.org), licentie CC BY-SA 4.0 — bron + link per definitie tonen.

Keuzes:
- Alleen lang_code 'nl'. Eigennamen en symbolen worden overgeslagen.
- Verwijsvormen ('meervoud van …', 'verleden tijd van …') worden geen betekenis maar een doorverwijzing
  (dict_forms) naar het lemma. Ook de vormen uit vervoegings-/verbuigingstabellen worden opgenomen.
- Geneste betekenissen: de diepste gloss is de definitie; een betekenis die alleen kopregel is van
  een andere wordt overgeslagen.
- Gebruikslabels (tags + relevante raw_tags) worden naar Nederlandse labels vertaald.
- Synoniemen én verwante woorden worden bewaard om ze als meerkeuze-afleider uit te sluiten.
"""
import gzip
import json
import re
from pathlib import Path
from urllib.parse import quote

from .db import get_db, jdump, norm, relink_cards

SOURCE = "WikiWoordenboek"

POS = {
    "noun": "zn", "verb": "ww", "adj": "bn", "adv": "bw", "phrase": "uitdr", "intj": "tw",
    "pron": "vnw", "prep": "vz", "conj": "vw", "num": "telw", "abbrev": "afk", "article": "lidw",
    "prefix": "voorv", "suffix": "achterv", "contraction": "samentr", "postp": "vz",
}
SKIP_POS = {"name", "symbol", "circumfix", "interfix"}

TAG_LABELS = {
    "obsolete": "verouderd", "archaic": "verouderd", "figuratively": "figuurlijk", "pejorative": "pejoratief",
    "informal": "informeel", "formal": "formeel", "vulgar": "vulgair", "euphemistic": "eufemistisch",
    "humorous": "schertsend", "slang": "slang", "historical": "historisch", "poetic": "poëtisch",
    "ironic": "ironisch", "neologism": "neologisme", "rare": "zeldzaam", "vernacular": "volkstaal",
    "Flanders": "Vlaams", "Limburg": "Limburgs", "Northern-Netherland": "Noord-Nederlands",
    "regiolectal": "regionaal", "Brabant": "Brabants", "proverb": "spreekwoord", "idiomatic": "idioom",
}
RAW_LABELS = {
    "België": "Belgisch-Nederlands", "Belgisch-Nederlands": "Belgisch-Nederlands", "Vlaams": "Vlaams",
    "Nederland": "Nederlands-Nederlands", "Suriname": "Surinaams-Nederlands", "jongerentaal": "jongerentaal",
    "Bargoens": "Bargoens", "gewestelijk": "regionaal", "dysfemisme": "dysfemisme",
    "bij uitbreiding": "bij uitbreiding", "metonymisch": "metonymisch", "beledigend": "beledigend",
    "Noord-Nederlands": "Noord-Nederlands", "Zuid-Nederlands": "Zuid-Nederlands", "schertsend": "schertsend",
    "spreektaal": "spreektaal", "formeel": "formeel", "informeel": "informeel", "verouderd": "verouderd",
}


def clean_gloss(text: str) -> str:
    text = re.split(r"\s*#:|\s*⚠", text)[0]          # redactionele opmerkingen achter de gloss
    text = re.sub(r"\s+", " ", text.replace(" ", " ")).strip()
    text = re.sub(r"^[\*\#:]+\s*", "", text)
    text = re.sub(r"\s*\[\d+\]", "", text)          # voetnootmarkeringen
    if not text:
        return ""
    if text[0] != "~":
        text = text[0].upper() + text[1:]
    if text[-1] not in ".!?…)":
        text += "."
    return text


def sense_labels(sense: dict) -> list[str]:
    labels = []
    for t in sense.get("tags", []):
        if t in TAG_LABELS:
            labels.append(TAG_LABELS[t])
    for t in sense.get("raw_tags", []):
        if t in RAW_LABELS:
            labels.append(RAW_LABELS[t])
    for c in sense.get("categories", []):
        if c.startswith("Scheldwoord"):
            labels.append("scheldwoord")
        elif c.startswith("Beledigend"):
            labels.append("beledigend")
    return list(dict.fromkeys(labels))


def pick_example(sense: dict, lemma: str) -> str:
    best = ""
    for ex in sense.get("examples", []):
        t = re.sub(r"\s+", " ", ex.get("text", "")).strip()
        # Liever een korte, echte zin dan 'Ik liep.' of een lang citaat.
        if 25 <= len(t) <= 220 and (not best or len(t) < len(best)):
            best = t
    return best


def word_list(items) -> list[str]:
    return [i["word"] for i in items or [] if i.get("word") and " " not in i["word"]]


def iter_nl(path: Path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if '"lang_code": "nl"' not in line[:400] and '"lang_code":"nl"' not in line[:400]:
                # Snelle voorselectie; bij twijfel alsnog parsen.
                if '"nl"' not in line:
                    continue
            d = json.loads(line)
            if d.get("lang_code") == "nl":
                yield d


def import_wiktionary(path: Path, progress=None) -> dict:
    db = get_db()
    db.execute("DELETE FROM dict_entries")   # vervangt ook de demoset; kaarten houden hun eigen kopie
    db.execute("DELETE FROM dict_forms")

    sense_counter: dict[str, int] = {}
    form_links: list[tuple[str, str]] = []
    lemmas: set[str] = set()
    stats = {"entries": 0, "senses": 0, "forms": 0, "skipped_form_only": 0}
    batch = []

    def flush():
        db.executemany(
            """INSERT INTO dict_entries (lemma, lemma_norm, pos, sense_no, definition, labels, synonyms,
               options, source, source_url, example) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            batch,
        )
        batch.clear()

    for n, d in enumerate(iter_nl(path), start=1):
        word = d.get("word", "").strip()
        pos_en = d.get("pos", "")
        if not word or pos_en in SKIP_POS:
            continue
        ln = norm(word)
        senses = d.get("senses", [])

        # Verwijsvormen -> doorverwijzing
        real = []
        for s in senses:
            if "form-of" in s.get("tags", []) or s.get("form_of"):
                for target in s.get("form_of", []):
                    if target.get("word"):
                        form_links.append((ln, norm(target["word"])))
            elif s.get("glosses") and "no-gloss" not in s.get("tags", []):
                real.append(s)
        if not real:
            stats["skipped_form_only"] += 1
            continue

        # Kopregels overslaan: glosses die een strikt voorvoegsel zijn van een andere betekenis
        gl = [tuple(s["glosses"]) for s in real]
        real = [s for s, g in zip(real, gl)
                if not any(len(o) > len(g) and o[:len(g)] == g for o in gl)]

        synonyms = word_list(d.get("synonyms")) + word_list(d.get("related")) + word_list(d.get("antonyms"))
        syn_json = jdump(sorted(set(synonyms)))
        url = "https://nl.wiktionary.org/wiki/" + quote(word.replace(" ", "_"))
        pos = POS.get(pos_en, pos_en)
        added = False
        seen_defs = set()
        for s in real:
            definition = clean_gloss(s["glosses"][-1])
            if not definition or definition in seen_defs:
                continue
            seen_defs.add(definition)
            sense_counter[ln] = sense_counter.get(ln, 0) + 1
            batch.append((word, ln, pos, sense_counter[ln], definition, jdump(sense_labels(s)), syn_json,
                          "[]", SOURCE, url, pick_example(s, word)))
            stats["senses"] += 1
            added = True
        if added:
            stats["entries"] += 1
            lemmas.add(ln)
            form_links.append((ln, ln))
            for f in d.get("forms", []):
                form = f.get("form", "").strip()
                if form and " " not in form and form not in ("ev.", "mv.") and not form.startswith("-"):
                    form_links.append((norm(form), ln))
        if len(batch) >= 5000:
            flush()
        if progress and n % 50000 == 0:
            progress(n, stats)
    flush()

    # Alleen doorverwijzingen naar lemma's die echt een betekenis hebben
    links = {(f, l) for f, l in form_links if l in lemmas and f}
    db.executemany("INSERT OR IGNORE INTO dict_forms (form_norm, lemma_norm) VALUES (?,?)", sorted(links))
    stats["forms"] = len(links)
    relink_cards(db)
    db.commit()
    db.execute("ANALYZE")
    return stats
