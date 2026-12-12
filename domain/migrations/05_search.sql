CREATE TABLE queries (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    "fair_id" TEXT REFERENCES fairs(record_id) NOT NULL,
    "venues" TEXT CHECK (length(trim(venues)) BETWEEN 1 AND 180) NOT NULL,
    "day" INTEGER CHECK ("day" BETWEEN 1 AND 40000) NOT NULL,
    "start" INTEGER CHECK ("start" BETWEEN 0 AND 23) NOT NULL,
    "end" INTEGER CHECK ("end" BETWEEN 1 AND 24) NOT NULL,
    "budget" INTEGER CHECK ("budget" BETWEEN 0 AND 2000) NOT NULL
);
CREATE INDEX queries_by_fair_id
    ON queries ("fair_id", record_id);

CREATE TABLE queries_revisions (
    record_id TEXT NOT NULL REFERENCES queries(record_id),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(record_id, revision)
);
CREATE TRIGGER queries_capture_insert
AFTER INSERT ON queries
BEGIN
    INSERT INTO queries_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'venues', new."venues", 'day', new."day", 'start', new."start", 'end', new."end", 'budget', new."budget"));
END;
CREATE TRIGGER queries_capture_revision
AFTER UPDATE ON queries
BEGIN
    SELECT CASE WHEN old.record_id != new.record_id OR new.revision != old.revision + 1
                THEN RAISE(ABORT, 'A revised record must keep its identity and advance one revision') END;
    INSERT INTO queries_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'venues', new."venues", 'day', new."day", 'start', new."start", 'end', new."end", 'budget', new."budget"));
END;
