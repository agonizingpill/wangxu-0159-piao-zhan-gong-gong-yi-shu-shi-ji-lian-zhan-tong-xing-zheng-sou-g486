CREATE TABLE hours (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    "venue_id" TEXT REFERENCES venues(record_id) NOT NULL,
    "day" INTEGER CHECK ("day" BETWEEN 1 AND 40000) NOT NULL,
    "start" INTEGER CHECK ("start" BETWEEN 0 AND 23) NOT NULL,
    "end" INTEGER CHECK ("end" BETWEEN 1 AND 24) NOT NULL,
    "status" TEXT CHECK ("status" IN ('published', 'closed')) NOT NULL
);
CREATE INDEX hours_by_venue_id
    ON hours ("venue_id", record_id);

CREATE TABLE hours_revisions (
    record_id TEXT NOT NULL REFERENCES hours(record_id),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(record_id, revision)
);
CREATE TRIGGER hours_capture_insert
AFTER INSERT ON hours
BEGIN
    INSERT INTO hours_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('venue_id', new."venue_id", 'day', new."day", 'start', new."start", 'end', new."end", 'status', new."status"));
END;
CREATE TRIGGER hours_capture_revision
AFTER UPDATE ON hours
BEGIN
    SELECT CASE WHEN old.record_id != new.record_id OR new.revision != old.revision + 1
                THEN RAISE(ABORT, 'A revised record must keep its identity and advance one revision') END;
    INSERT INTO hours_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('venue_id', new."venue_id", 'day', new."day", 'start', new."start", 'end', new."end", 'status', new."status"));
END;
