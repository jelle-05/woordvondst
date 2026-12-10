-- Woordenboek: eigen bestand (gekoppeld als schema 'dict'). Herbouwbaar uit de bron, dus geen dagelijkse back-up nodig.
CREATE TABLE IF NOT EXISTS dict.dict_entries (
    id          INTEGER PRIMARY KEY,
    lemma       TEXT NOT NULL,
    lemma_norm  TEXT NOT NULL,
    pos         TEXT NOT NULL DEFAULT '',
    sense_no    INTEGER NOT NULL DEFAULT 1,
    definition  TEXT NOT NULL,
    labels      TEXT NOT NULL DEFAULT '[]',   -- JSON-lijst, bv. ["verouderd"]
    synonyms    TEXT NOT NULL DEFAULT '[]',   -- JSON-lijst van lemma's
    options     TEXT NOT NULL DEFAULT '[]',   -- JSON: handmatig gecontroleerde afleiders
    source      TEXT NOT NULL DEFAULT '',
    source_url  TEXT NOT NULL DEFAULT '',
    example     TEXT NOT NULL DEFAULT ''      -- korte voorbeeldzin uit de bron
);
CREATE INDEX IF NOT EXISTS dict.idx_dict_lemma ON dict_entries(lemma_norm);

-- Verbogen/vervoegde vormen -> lemma
CREATE TABLE IF NOT EXISTS dict.dict_forms (
    form_norm   TEXT NOT NULL,
    lemma_norm  TEXT NOT NULL,
    PRIMARY KEY (form_norm, lemma_norm)
);
