"""Meerkeuze-afleiders zonder AI.

Volgorde van voorkeur:
  1. Handmatig vastgezette afleiders op de kaart (precies 3).
  2. Automatisch: definities van andere woorden met dezelfde woordsoort, eerst uit
     mijn eigen kaarten, daarna uit het woordenboek. Uitgesloten worden:
       - hetzelfde woord / andere betekenissen van hetzelfde woord
       - synoniemen volgens de bron (in beide richtingen)
       - definities die veel inhoudswoorden delen met het juiste antwoord
       - definities met een sterk afwijkende lengte (te makkelijk weg te strepen)
Zijn er geen drie veilige afleiders, dan biedt de app alleen de open vraag aan.
"""
import random
import re

from .db import get_db, jload, norm

STOP = set(
    """de het een en of van in op aan te om met voor door bij uit naar over als dat die dit
    wat wie is zijn was waren wordt worden je jij jou u hij zij ze zich iets iemand
    niet geen ook nog wel heel zo maar dan omdat waar wanneer hoe veel meer
    kan kunnen moet moeten zonder tegen tussen""".split()
)


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ÿ]+", norm(text)) if len(w) > 3 and w not in STOP}


def too_similar(a: str, b: str) -> bool:
    wa, wb = content_words(a), content_words(b)
    if not wa or not wb:
        return False
    overlap = len(wa & wb) / min(len(wa), len(wb))
    return overlap >= 0.34


TAXON = re.compile(r"^[A-Z][a-z]+ [a-z]{3,}\b|\bfamilie\b|\bsoort\b.*\b(uit|in) de\b|\bgeslacht\b")


def usable_dictionary_def(text: str) -> bool:
    """Woordenboekdefinities die als afleider te makkelijk weg te strepen of verwarrend zijn, overslaan."""
    if len(text) < 14 or "~" in text or ":" in text or "(" in text:
        return False
    if TAXON.search(text):
        return False
    low = text.lower()
    return not low.startswith(("op ", "van ", "in de betekenis", "verkleinwoord", "meervoud", "zie "))


def length_ok(a: str, b: str) -> bool:
    la, lb = len(a), len(b)
    return 0.45 <= la / max(lb, 1) <= 2.2


def auto_distractors(card, limit: int = 3) -> list[str]:
    db = get_db()
    target_def = card["definition"]
    word = card["word_norm"]
    pos = card["pos"]

    synonyms: set[str] = set()
    if card["dict_entry_id"]:
        row = db.execute("SELECT synonyms FROM dict_entries WHERE id=?", (card["dict_entry_id"],)).fetchone()
        if row:
            synonyms |= {norm(s) for s in jload(row["synonyms"])}

    candidates: list[tuple[str, str]] = []  # (woord_norm, definitie)
    for r in db.execute(
        "SELECT word_norm, definition FROM cards WHERE id != ? AND word_norm != ? AND (pos = ? OR ? = '')",
        (card["id"], word, pos, pos),
    ):
        candidates.append((r["word_norm"], r["definition"]))
    own_count = len(candidates)
    rng = random.Random(card["id"] * 7919 + len(card["fsrs"]))

    # Woordenboek: een vaste (seeded) steekproef van id's i.p.v. de hele tabel te lezen.
    lo, hi = db.execute("SELECT MIN(id), MAX(id) FROM dict_entries").fetchone()
    if lo is not None:
        size = hi - lo + 1
        ids = list(range(lo, hi + 1)) if size <= 1500 else rng.sample(range(lo, hi + 1), 1500)
        marks = ",".join("?" * len(ids))
        for r in db.execute(
            f"""SELECT lemma_norm, definition, synonyms FROM dict_entries
                WHERE id IN ({marks}) AND lemma_norm != ? AND (pos = ? OR ? = '')
                  AND labels NOT LIKE '%scheldwoord%' AND labels NOT LIKE '%vulgair%'""",
            (*ids, word, pos, pos),
        ):
            if word in {norm(s) for s in jload(r["synonyms"])} or not usable_dictionary_def(r["definition"]):
                continue
            candidates.append((r["lemma_norm"], r["definition"]))

    own, dictionary = candidates[:own_count], candidates[own_count:]
    rng.shuffle(own)
    rng.shuffle(dictionary)
    # Afleiders met een vergelijkbare lengte vallen minder op; binnen een lengteklasse blijft het willekeurig.
    tl = len(target_def)
    dictionary.sort(key=lambda c: abs(len(c[1]) - tl) // 15)

    chosen: list[str] = []
    used_words = set()
    for w, d in own + dictionary:
        if w in synonyms or w in used_words or w == word:
            continue
        if too_similar(d, target_def) or not length_ok(d, target_def):
            continue
        if any(too_similar(d, c) for c in chosen):
            continue
        chosen.append(d)
        used_words.add(w)
        if len(chosen) == limit:
            return chosen
    return []


def options_for(card, seed: int) -> list[dict] | None:
    """Vier opties (één juist) of None als er geen drie veilige afleiders zijn."""
    manual = [o.strip() for o in jload(card["options"]) if o and o.strip()]
    distractors = manual[:3] if len(manual) >= 3 else auto_distractors(card)
    if len(distractors) < 3:
        return None
    opts = [{"text": card["definition"], "correct": True}] + [
        {"text": d, "correct": False} for d in distractors
    ]
    random.Random(seed).shuffle(opts)
    return opts
