"""访展选择请求."""
import json

from runtime.errors import BusinessError


def get(conn, record_id):
    if type(record_id) is not str or not record_id:
        raise BusinessError("Missing record ID", 400, code="input")
    row = conn.execute(
        "SELECT * FROM queries WHERE record_id=?",
        (record_id,),
    ).fetchone()
    if row is None:
        raise BusinessError("Unknown 访展选择请求", 404, code="not_found")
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
        rows = conn.execute('SELECT * FROM queries WHERE "fair_id"=? AND record_id>? ORDER BY record_id LIMIT ?', (criterion, after, limit + 1)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM queries WHERE record_id>? ORDER BY record_id LIMIT ?",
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
        "SELECT revision,snapshot,recorded_at FROM queries_revisions "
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
    day = body.get('day')
    if type(day) is not int or not 1 <= day <= 40000:
        raise BusinessError("day must be an integer in 1–40000", 400, code="input")
    start = body.get('start')
    if type(start) is not int or not 0 <= start <= 23:
        raise BusinessError("start must be an integer in 0–23", 400, code="input")
    end = body.get('end')
    if type(end) is not int or not 1 <= end <= 24:
        raise BusinessError("end must be an integer in 1–24", 400, code="input")
    budget = body.get('budget')
    if type(budget) is not int or not 0 <= budget <= 2000:
        raise BusinessError("budget must be an integer in 0–2000", 400, code="input")
    values = dict(fair_id=fair_id, venues=venues, day=day, start=start, end=end, budget=budget)
    previous = conn.execute("SELECT * FROM queries WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if any(previous[key] != value for key, value in values.items()):
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    validate(conn, values)
    conn.execute(
        'INSERT INTO queries ("record_id", "fair_id", "venues", "day", "start", "end", "budget") VALUES (?, ?, ?, ?, ?, ?, ?)',
        (record_id, fair_id, venues, day, start, end, budget),
    )
    return get(conn, record_id)


from domain import fairs,venues,hours,bundles

def validate(conn,value):
    fair=fairs.get(conn,value['fair_id'])
    if value['start']>=value['end'] or not fairs.covers(fair,value['day']):
        raise BusinessError('Requested period outside exhibition',422,code='hours')
    for key in bundles.venue_ids(value['venues']):
        if venues.get(conn,key)['fair_id']!=fair['record_id']:
            raise BusinessError('Requested venue outside fair',422,code='venue')

def recommend(conn,body,role):
    query=get(conn,body.get('record_id'))
    fair=fairs.get(conn,query['fair_id'])
    desired=bundles.venue_ids(query['venues'])
    venue_rows=conn.execute(
        f"SELECT record_id,status FROM venues WHERE record_id IN ({','.join('?' for _ in desired)})",
        tuple(desired),
    ).fetchall()
    venue_status={row['record_id']:row['status'] for row in venue_rows}
    closed=sorted(key for key in desired if not hours.coverage(conn,key,query['day'],query['start'],query['end']))
    if closed:
        return {'candidates':[],'closed':closed,'fair_revision':fair['revision']}
    # 一次性取齐候选票及其覆盖展馆状态，避免逐票逐馆查询，保证大量票款下列全仍在毫秒级。
    rows=conn.execute(
        "SELECT record_id,venues,cost,stock,revision FROM bundles "
        "WHERE fair_id=? AND status='active' AND stock>0 AND cost<=? ORDER BY record_id",
        (fair['record_id'],query['budget']),
    ).fetchall()
    needed=set()
    offers=[]
    for row in rows:
        offer=bundles.venue_ids(row['venues'])
        offers.append((row,offer))
        needed |= offer
    if needed:
        offer_rows=conn.execute(
            f"SELECT record_id,status FROM venues WHERE record_id IN ({','.join('?' for _ in needed)})",
            tuple(needed),
        ).fetchall()
        open_status={row['record_id']:row['status']=='open' for row in offer_rows}
    else:
        open_status={}
    candidates=[]
    for row,offer in offers:
        if not desired<=offer or any(not open_status.get(key) for key in offer):
            continue
        candidates.append({'pass':row['record_id'],'cost':row['cost'],'extra':len(offer-desired),'revision':row['revision']})
    candidates.sort(key=lambda row:(row['extra'],row['cost'],row['pass']))
    return {'candidates':candidates,'closed':[],'fair_revision':fair['revision']}
