CREATE TABLE venues (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    "fair_id" TEXT REFERENCES fairs(record_id) NOT NULL,
    "name" TEXT CHECK (length(trim(name)) BETWEEN 2 AND 80) NOT NULL,
    "district" TEXT CHECK ("district" IN ('east', 'west', 'central')) NOT NULL,
    "status" TEXT CHECK ("status" IN ('open', 'withdrawn')) NOT NULL
);
CREATE INDEX venues_by_fair_id
    ON venues ("fair_id", record_id);

CREATE TABLE venues_revisions (
    record_id TEXT NOT NULL REFERENCES venues(record_id),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(record_id, revision)
);
CREATE TRIGGER venues_capture_insert
AFTER INSERT ON venues
BEGIN
    INSERT INTO venues_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'name', new."name", 'district', new."district", 'status', new."status"));
END;
CREATE TRIGGER venues_capture_revision
AFTER UPDATE ON venues
BEGIN
    SELECT CASE WHEN old.record_id != new.record_id OR new.revision != old.revision + 1
                THEN RAISE(ABORT, 'A revised record must keep its identity and advance one revision') END;
    INSERT INTO venues_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('fair_id', new."fair_id", 'name', new."name", 'district', new."district", 'status', new."status"));
END;
