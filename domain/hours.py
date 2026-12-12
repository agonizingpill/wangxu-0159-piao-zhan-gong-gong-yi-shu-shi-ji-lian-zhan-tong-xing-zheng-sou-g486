"""开放时段."""
import json

from runtime.errors import BusinessError


def get(conn, record_id):
    if type(record_id) is not str or not record_id:
        raise BusinessError("Missing record ID", 400, code="input")
    row = conn.execute(
        "SELECT * FROM hours WHERE record_id=?",
        (record_id,),
    ).fetchone()
    if row is None:
        raise BusinessError("Unknown 开放时段", 404, code="not_found")
    return dict(row)


def list_records(conn, body, role):
    limit = body.get("limit", 25)
    after = body.get("after", "")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise BusinessError("limit must be an integer between 1 and 100", 400, code="input")
    if type(after) is not str or len(after) > 64:
        raise BusinessError("after must be a record ID", 400, code="input")
    criterion = body.get('venue_id')
    if 'venue_id' in body:
        if type(criterion) is not str:
            raise BusinessError("venue_id has an invalid value for its filter", 400, code="input")
        rows = conn.execute('SELECT * FROM hours WHERE "venue_id"=? AND record_id>? ORDER BY record_id LIMIT ?', (criterion, after, limit + 1)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM hours WHERE record_id>? ORDER BY record_id LIMIT ?",
            (after, limit + 1),
        ).fetchall()
    return {"items": [dict(row) for row in rows[:limit]],
            "next": rows[limit - 1]["record_id"] if len(rows) > limit else None}


def history(conn, body, role):
    current = get(conn, body.get("record_id"))
    since, limit = body.get("after_revision", 0), body.get("limit", 25)
    if type(since) is not int or not 0 <= since <= current["revision"]:
        raise BusinessError("Revision cursor is out of range", 400, code="input")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise BusinessError("History limit must be in 1–100", 400, code="input")
    rows = conn.execute(
        "SELECT revision,snapshot,recorded_at FROM hours_revisions "
        "WHERE record_id=? AND revision>? ORDER BY revision LIMIT ?",
        (current["record_id"], since, limit + 1),
    ).fetchall()
    return {
        "record_id": current["record_id"], "revision": current["revision"],
        "history": [{"revision": row["revision"], "recorded_at": row["recorded_at"],
                      "snapshot": json.loads(row["snapshot"])} for row in rows[:limit]],
        "next_revision": rows[limit - 1]["revision"] if len(rows) > limit else None,
    }


def create(conn, body, role):
    record_id = body.get("record_id")
    if type(record_id) is not str or not 1 <= len(record_id.strip()) <= 64:
        raise BusinessError("record_id must identify the source record", 400, code="input")
    record_id = record_id.strip()
    venue_id = body.get('venue_id')
    if type(venue_id) is not str or not conn.execute(
        "SELECT 1 FROM venues WHERE record_id=?", (venue_id,),
    ).fetchone():
        raise BusinessError("Unknown venue_id", 422, code="reference")
    day = body.get('day')
    if type(day) is not int or not 1 <= day <= 40000:
        raise BusinessError("day must be an integer in 1–40000", 400, code="input")
    start = body.get('start')
    if type(start) is not int or not 0 <= start <= 23:
        raise BusinessError("start must be an integer in 0–23", 400, code="input")
    end = body.get('end')
    if type(end) is not int or not 1 <= end <= 24:
        raise BusinessError("end must be an integer in 1–24", 400, code="input")
    status = body.get('status')
    if status not in ('published', 'closed'):
        raise BusinessError("status is outside its supported vocabulary", 400, code="input")
    values = dict(venue_id=venue_id, day=day, start=start, end=end, status=status)
    previous = conn.execute("SELECT * FROM hours WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if any(previous[key] != value for key, value in values.items()):
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    validate(conn, values)
    conn.execute(
        'INSERT INTO hours ("record_id", "venue_id", "day", "start", "end", "status") VALUES (?, ?, ?, ?, ?, ?)',
        (record_id, venue_id, day, start, end, status),
    )
    return get(conn, record_id)


from domain import fairs,venues

def validate(conn,value):
    venue=venues.get(conn,value['venue_id']); fair=fairs.get(conn,venue['fair_id'])
    if value['start']>=value['end'] or not fairs.covers(fair,value['day']) or venue['status']!='open':
        raise BusinessError('Opening outside current venue calendar',422,code='hours')
    if value['status']!='published':
        raise BusinessError('Publish active windows',422,code='state')
    overlap=conn.execute("SELECT 1 FROM hours WHERE venue_id=? AND day=? AND status='published' AND start<? AND end>?",(value['venue_id'],value['day'],value['end'],value['start'])).fetchone()
    if overlap:
        raise BusinessError('Opening windows overlap',code='overlap')

def coverage(conn,venue_id,day,start,end):
    venue=venues.get(conn,venue_id)
    if venue['status']!='open' or not fairs.covers(fairs.get(conn,venue['fair_id']),day):
        return False
    rows=conn.execute("SELECT start,end FROM hours WHERE venue_id=? AND day=? AND status='published' ORDER BY start",(venue_id,day))
    cursor=start
    for row in rows:
        if row['start']<=cursor<row['end']:
            cursor=row['end']
        if cursor>=end:
            return True
    return False

def close(conn,body,role):
    row=get(conn,body.get('record_id'))
    if row['revision']!=body.get('expected'):
        raise BusinessError('Window changed',code='stale')
    if row['status']=='published':
        conn.execute("UPDATE hours SET status='closed',revision=revision+1 WHERE record_id=?",(row['record_id'],))
    return get(conn,row['record_id'])
