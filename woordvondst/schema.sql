-- Eigen gegevens (klein; dit bestand wordt dagelijks geback-upt). Het woordenboek staat in dict_schema.sql.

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
    dict_entry_id     INTEGER,                    -- dict_entries.id (ander bestand, dus geen foreign key)
    book              TEXT NOT NULL DEFAULT '',
    sentence          TEXT NOT NULL DEFAULT '',
    sentence_form     TEXT NOT NULL DEFAULT '',   -- de vorm zoals die in de boekzin staat
    variants          TEXT NOT NULL DEFAULT '[]', -- extra goed te rekenen vormen (invulzinnen)
    options           TEXT NOT NULL DEFAULT '[]', -- eigen afleiders (precies 3 = gebruikt)
    fsrs              TEXT NOT NULL,              -- fsrs.Card als JSON (spoor: betekenis herkennen/ophalen)
    due               TEXT NOT NULL,              -- UTC ISO, gedenormaliseerd voor queries
    fsrs_use          TEXT NOT NULL DEFAULT '',   -- tweede spoor: woord zelf gebruiken (start na eerste succes)
    due_use           TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL DEFAULT 'wachtrij',  -- pad: 'wachtrij' -> 'actief' -> 'afgestudeerd'
    priority          INTEGER NOT NULL DEFAULT 0, -- 1 = voorrang in de wachtrij
    unit              INTEGER,                    -- eenheid op het pad (groepjes van 8, bij instroom)
    introduced_on     TEXT NOT NULL DEFAULT '',   -- JJJJ-MM-DD waarop het woord het pad op kwam
    graduated_on      TEXT NOT NULL DEFAULT '',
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
CREATE INDEX IF NOT EXISTS idx_cards_status ON cards(status);

-- Instellingen (sleutel/waarde), bv. nieuw_per_dag
CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

-- Eén level per (lokale) dag: plan, voortgang, XP en sterren
CREATE TABLE IF NOT EXISTS days (
    date          TEXT PRIMARY KEY,    -- JJJJ-MM-DD (Europe/Amsterdam)
    plan          TEXT NOT NULL,       -- JSON: rondes en items
    state         TEXT NOT NULL DEFAULT '{}',  -- JSON: beantwoorde items, woord-van-de-dag-pogingen
    xp            INTEGER NOT NULL DEFAULT 0,
    stars         INTEGER NOT NULL DEFAULT 0,
    completed_at  TEXT
);
