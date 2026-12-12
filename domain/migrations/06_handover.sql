-- 撤展接手与改票：手艺登记、接手展馆、改票映射、迟到销售记录。
CREATE TABLE venue_crafts (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    venue_id TEXT NOT NULL REFERENCES venues(record_id) UNIQUE,
    craft TEXT NOT NULL CHECK (craft IN ('paper_carving', 'weaving_dyeing')),
    registered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE successors (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    fair_id TEXT NOT NULL REFERENCES fairs(record_id),
    venue_id TEXT NOT NULL REFERENCES venues(record_id) UNIQUE,
    craft TEXT NOT NULL CHECK (craft IN ('paper_carving', 'weaving_dyeing')),
    status TEXT NOT NULL CHECK (status IN ('available', 'assigned')) DEFAULT 'available',
    registered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX successors_by_fair_craft
    ON successors (fair_id, craft, record_id);

CREATE TABLE rebookings (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    batch_id TEXT NOT NULL CHECK (length(trim(batch_id)) BETWEEN 1 AND 64),
    fair_id TEXT NOT NULL REFERENCES fairs(record_id),
    old_pass_id TEXT NOT NULL REFERENCES bundles(record_id),
    new_pass_id TEXT NOT NULL UNIQUE REFERENCES bundles(record_id),
    withdrawn_venue_id TEXT NOT NULL REFERENCES venues(record_id),
    successor_venue_id TEXT NOT NULL REFERENCES venues(record_id),
    cost INTEGER NOT NULL CHECK (cost BETWEEN 0 AND 2000),
    transferred_stock INTEGER NOT NULL CHECK (transferred_stock >= 0),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX rebookings_by_old_pass ON rebookings (old_pass_id);
CREATE INDEX rebookings_by_batch ON rebookings (batch_id);
CREATE INDEX rebookings_by_successor ON rebookings (successor_venue_id);

CREATE TABLE sales (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    old_pass_id TEXT NOT NULL REFERENCES bundles(record_id),
    new_pass_id TEXT REFERENCES bundles(record_id),
    quantity INTEGER NOT NULL CHECK (quantity >= 1),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
