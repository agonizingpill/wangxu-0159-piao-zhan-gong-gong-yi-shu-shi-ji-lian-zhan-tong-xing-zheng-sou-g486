CREATE TABLE fairs (
    record_id TEXT PRIMARY KEY CHECK (length(trim(record_id)) BETWEEN 1 AND 64),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    "name" TEXT CHECK (length(trim(name)) BETWEEN 2 AND 80) NOT NULL,
    "start_day" INTEGER CHECK ("start_day" BETWEEN 1 AND 40000) NOT NULL,
    "end_day" INTEGER CHECK ("end_day" BETWEEN 1 AND 40000) NOT NULL,
    "status" TEXT CHECK ("status" IN ('published', 'cancelled')) NOT NULL
);
CREATE INDEX fairs_by_name
    ON fairs ("name", record_id);

CREATE TABLE fairs_revisions (
    record_id TEXT NOT NULL REFERENCES fairs(record_id),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(record_id, revision)
);
CREATE TRIGGER fairs_capture_insert
AFTER INSERT ON fairs
BEGIN
    INSERT INTO fairs_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('name', new."name", 'start_day', new."start_day", 'end_day', new."end_day", 'status', new."status"));
END;
CREATE TRIGGER fairs_capture_revision
AFTER UPDATE ON fairs
BEGIN
    SELECT CASE WHEN old.record_id != new.record_id OR new.revision != old.revision + 1
                THEN RAISE(ABORT, 'A revised record must keep its identity and advance one revision') END;
    INSERT INTO fairs_revisions (record_id, revision, snapshot)
    VALUES (new.record_id, new.revision, json_object('name', new."name", 'start_day', new."start_day", 'end_day', new."end_day", 'status', new."status"));
END;
