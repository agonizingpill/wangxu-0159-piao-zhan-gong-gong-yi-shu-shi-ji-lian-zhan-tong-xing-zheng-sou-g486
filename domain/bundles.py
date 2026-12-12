"""联展票产品."""
import json

from runtime.errors import BusinessError


def get(conn, record_id):
    if type(record_id) is not str or not record_id:
        raise BusinessError("Missing record ID", 400, code="input")
    row = conn.execute(
        "SELECT * FROM bundles WHERE record_id=?",
        (record_id,),
    ).fetchone()
    if row is None:
        raise BusinessError("Unknown 联展票产品", 404, code="not_found")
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
        rows = conn.execute('SELECT * FROM bundles WHERE "fair_id"=? AND record_id>? ORDER BY record_id LIMIT ?', (criterion, after, limit + 1)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM bundles WHERE record_id>? ORDER BY record_id LIMIT ?",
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
        "SELECT revision,snapshot,recorded_at FROM bundles_revisions "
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
    if type(body.get('venues')) is not str:
        raise BusinessError("venues must be text", 400, code="input")
    venues = body['venues'].strip()
    if not 1 <= len(venues) <= 180:
        raise BusinessError("venues length outside 1–180", 400, code="input")
    cost = body.get('cost')
    if type(cost) is not int or not 0 <= cost <= 2000:
        raise BusinessError("cost must be an integer in 0–2000", 400, code="input")
    stock = body.get('stock')
    if type(stock) is not int or not 0 <= stock <= 9999:
        raise BusinessError("stock must be an integer in 0–9999", 400, code="input")
    status = body.get('status')
    if status not in ('active', 'retired'):
        raise BusinessError("status is outside its supported vocabulary", 400, code="input")
    values = dict(fair_id=fair_id, venues=venues, cost=cost, stock=stock, status=status)
    previous = conn.execute("SELECT * FROM bundles WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if any(previous[key] != value for key, value in values.items()):
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    validate(conn, values)
    conn.execute(
        'INSERT INTO bundles ("record_id", "fair_id", "venues", "cost", "stock", "status") VALUES (?, ?, ?, ?, ?, ?)',
        (record_id, fair_id, venues, cost, stock, status),
    )
    return get(conn, record_id)


from domain import fairs,venues

def venue_ids(raw):
    ids=raw.split(',')
    if len(ids)!=len(set(ids)) or any(not part or part!=part.strip() for part in ids):
        raise BusinessError('Provide comma-separated unique venue IDs',422,code='venues')
    return set(ids)

def validate(conn,value):
    fair=fairs.get(conn,value['fair_id'])
    if fair['status']!='published' or value['status']!='active':
        raise BusinessError('Admission product needs active fair',422,code='fair')
    for key in venue_ids(value['venues']):
        venue=venues.get(conn,key)
        if venue['fair_id']!=fair['record_id'] or venue['status']!='open':
            raise BusinessError('Pass contains venue outside fair',422,code='venue')

def adjust(conn,body,role):
    row=get(conn,body.get('record_id'))
    if row['revision']!=body.get('expected'):
        raise BusinessError('Pass changed',code='stale')
    count, state=body.get('stock'),body.get('status')
    if type(count) is not int or not 0<=count<=9999 or state not in ('active','retired'):
        raise BusinessError('Invalid stock status',400,code='input')
    conn.execute('UPDATE bundles SET stock=?,status=?,revision=revision+1 WHERE record_id=?',(count,state,row['record_id']))
    return get(conn,row['record_id'])
