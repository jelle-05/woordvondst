-- Woordenboek (geïmporteerd; alleen-lezen tijdens gebruik)
CREATE TABLE IF NOT EXISTS dict_entries (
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
CREATE INDEX IF NOT EXISTS idx_dict_lemma ON dict_entries(lemma_norm);

-- Verbogen/vervoegde vormen -> lemma
CREATE TABLE IF NOT EXISTS dict_forms (
    form_norm   TEXT NOT NULL,
    lemma_norm  TEXT NOT NULL,
    PRIMARY KEY (form_norm, lemma_norm)
);

-- Mijn kaarten
CREATE TABLE IF NOT EXISTS cards (
    id                INTEGER PRIMARY KEY,
    word              TEXT NOT NULL,
    word_norm         TEXT NOT NULL,
    pos               TEXT NOT NULL DEFAULT '',
    definition        TEXT NOT NULL,              -- mijn uitleg
    source_definition TEXT NOT NULL DEFAULT '',   -- originele brontekst
    source            TEXT NOT NULL DEFAULT '',
    source_url        TEXT NOT NULL DEFAULT '',
    labels            TEXT NOT NULL DEFAULT '[]',
    dict_entry_id     INTEGER REFERENCES dict_entries(id) ON DELETE SET NULL,
    book              TEXT NOT NULL DEFAULT '',
    sentence          TEXT NOT NULL DEFAULT '',
    sentence_form     TEXT NOT NULL DEFAULT '',   -- de vorm zoals die in de boekzin staat
    variants          TEXT NOT NULL DEFAULT '[]', -- extra goed te rekenen vormen (invulzinnen)
    options           TEXT NOT NULL DEFAULT '[]', -- eigen afleiders (precies 3 = gebruikt)
    fsrs              TEXT NOT NULL,              -- fsrs.Card als JSON (spoor: betekenis herkennen/ophalen)
    due               TEXT NOT NULL,              -- UTC ISO, gedenormaliseerd voor queries
    fsrs_use          TEXT NOT NULL DEFAULT '',   -- tweede spoor: woord zelf gebruiken (start na eerste succes)
    due_use           TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due);
CREATE INDEX IF NOT EXISTS idx_cards_word ON cards(word_norm);

-- Oefengeschiedenis
CREATE TABLE IF NOT EXISTS reviews (
    id           INTEGER PRIMARY KEY,
    card_id      INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    reviewed_at  TEXT NOT NULL,
    mode         TEXT NOT NULL,        -- 'open', 'hint', 'omgekeerd', 'invul'
    result       TEXT NOT NULL,        -- 'wist', 'opnieuw', 'hint_goed', 'hint_fout', 'gegokt', 'gebruik_*'
    rating       INTEGER NOT NULL,     -- fsrs.Rating (1..4)
    answer_text  TEXT NOT NULL DEFAULT '',
    due_after    TEXT NOT NULL,
    track        TEXT NOT NULL DEFAULT 'betekenis'   -- 'betekenis' of 'gebruik'
);
CREATE INDEX IF NOT EXISTS idx_reviews_card ON reviews(card_id);
CREATE INDEX IF NOT EXISTS idx_cards_due_use ON cards(due_use);

-- Eén level per (lokale) dag: plan, voortgang, XP en sterren
CREATE TABLE IF NOT EXISTS days (
    date          TEXT PRIMARY KEY,    -- JJJJ-MM-DD (Europe/Amsterdam)
    plan          TEXT NOT NULL,       -- JSON: rondes en items
    state         TEXT NOT NULL DEFAULT '{}',  -- JSON: beantwoorde items, woord-van-de-dag-pogingen
    xp            INTEGER NOT NULL DEFAULT 0,
    stars         INTEGER NOT NULL DEFAULT 0,
    completed_at  TEXT
);
