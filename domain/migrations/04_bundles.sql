CREATE TABLE bundles (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    "fair_id" TEXT REFERENCES fairs(record_id) NOT NULL,
    "venues" TEXT CHECK (length(trim(venues)) BETWEEN 1 AND 180) NOT NULL,
    "cost" INTEGER CHECK ("cost" BETWEEN 0 AND 2000) NOT NULL,
    "stock" INTEGER CHECK ("stock" BETWEEN 0 AND 9999) NOT NULL,
    "status" TEXT CHECK ("status" IN ('active', 'retired')) NOT NULL
);
CREATE INDEX bundles_by_fair_id
    ON bundles ("fair_id", record_id);

CREATE TABLE bundles_revisions (
    record_id TEXT NOT NULL REFERENCES bundles(record_id),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(record_id, revision)
);
CREATE TRIGGER bundles_capture_insert
AFTER INSERT ON bundles
BEGIN
    INSERT INTO bundles_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'venues', new."venues", 'cost', new."cost", 'stock', new."stock", 'status', new."status"));
END;
CREATE TRIGGER bundles_capture_revision
AFTER UPDATE ON bundles
BEGIN
    SELECT CASE WHEN old.record_id != new.record_id OR new.revision != old.revision + 1
                THEN RAISE(ABORT, 'A revised record must keep its identity and advance one revision') END;
    INSERT INTO bundles_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'venues', new."venues", 'cost', new."cost", 'stock', new."stock", 'status', new."status"));
END;
