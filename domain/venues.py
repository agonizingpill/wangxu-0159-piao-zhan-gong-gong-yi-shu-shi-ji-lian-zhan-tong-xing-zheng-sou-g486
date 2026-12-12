"""联合展点."""
import json

from runtime.errors import BusinessError


def get(conn, record_id):
    if type(record_id) is not str or not record_id:
        raise BusinessError("Missing record ID", 400, code="input")
    row = conn.execute(
        "SELECT * FROM venues WHERE record_id=?",
        (record_id,),
    ).fetchone()
    if row is None:
        raise BusinessError("Unknown 联合展点", 404, code="not_found")
    return dict(row)


def list_records(conn, body, role):
    limit = body.get("limit", 25)
    after = body.get("after", "")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise BusinessError("limit must be an integer between 1 and 100", 400, code="input")
    if type(after) is not str or len(after) > 64:
        raise BusinessError("after must be a record ID", 400, code="input")
    criterion = body.get('fair_id')
    if 'fair_id' in body:
        if type(criterion) is not str:
            raise BusinessError("fair_id has an invalid value for its filter", 400, code="input")
        rows = conn.execute('SELECT * FROM venues WHERE "fair_id"=? AND record_id>? ORDER BY record_id LIMIT ?', (criterion, after, limit + 1)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM venues WHERE record_id>? ORDER BY record_id LIMIT ?",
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
        "SELECT revision,snapshot,recorded_at FROM venues_revisions "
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
    fair_id = body.get('fair_id')
    if type(fair_id) is not str or not conn.execute(
        "SELECT 1 FROM fairs WHERE record_id=?", (fair_id,),
    ).fetchone():
        raise BusinessError("Unknown fair_id", 422, code="reference")
    if type(body.get('name')) is not str:
        raise BusinessError("name must be text", 400, code="input")
    name = body['name'].strip()
    if not 2 <= len(name) <= 80:
        raise BusinessError("name length outside 2–80", 400, code="input")
    district = body.get('district')
    if district not in ('east', 'west', 'central'):
        raise BusinessError("district is outside its supported vocabulary", 400, code="input")
    status = body.get('status')
    if status not in ('open', 'withdrawn'):
        raise BusinessError("status is outside its supported vocabulary", 400, code="input")
    values = dict(fair_id=fair_id, name=name, district=district, status=status)
    previous = conn.execute("SELECT * FROM venues WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if any(previous[key] != value for key, value in values.items()):
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    validate(conn, values)
    conn.execute(
        'INSERT INTO venues ("record_id", "fair_id", "name", "district", "status") VALUES (?, ?, ?, ?, ?)',
        (record_id, fair_id, name, district, status),
    )
    return get(conn, record_id)


from domain import fairs

def validate(conn,value):
    parent=fairs.get(conn,value['fair_id'])
    if parent['status']!='published' or value['status']!='open':
        raise BusinessError('Venue requires published fair',422,code='fair')
    if conn.execute('SELECT 1 FROM venues WHERE fair_id=? AND name=?',(value['fair_id'],value['name'])).fetchone():
        raise BusinessError('Duplicate fair venue',code='venue_duplicate')

def release(conn,body,role):
    row=get(conn,body.get('record_id'))
    if row['revision']!=body.get('expected'):
        raise BusinessError('Venue changed',code='stale')
    if row['status']=='open':
        # 撤展立即停售受影响的票产品，余票保留等待改票，双馆票等不含该馆的票照卖。
        for ticket in conn.execute(
            "SELECT record_id,venues FROM bundles WHERE fair_id=? AND status='active'",
            (row['fair_id'],),
        ).fetchall():
            if row['record_id'] in ticket['venues'].split(','):
                conn.execute(
                    "UPDATE bundles SET status='retired',revision=revision+1 WHERE record_id=?",
                    (ticket['record_id'],),
                )
        conn.execute("UPDATE venues SET status='withdrawn',revision=revision+1 WHERE record_id=?",(row['record_id'],))
    return get(conn,row['record_id'])

def available(conn,body,role):
    key=body.get('fair_id'); fair=fairs.get(conn,key)
    if fair['status']!='published':
        return {'venues':[]}
    rows=conn.execute("SELECT record_id,name FROM venues WHERE fair_id=? AND status='open' ORDER BY record_id",(key,))
    return {'venues':[dict(row) for row in rows]}
