"""撤展接手与改票：手艺登记、接手匹配、套票转移和迟到销售补登."""
from runtime.errors import BusinessError

from domain import bundles, fairs, hours, venues

CRAFTS = ("paper_carving", "weaving_dyeing")


def _record_id(body):
    record_id = body.get("record_id")
    if type(record_id) is not str or not 1 <= len(record_id.strip()) <= 64:
        raise BusinessError("record_id must identify the source record", 400, code="input")
    return record_id.strip()


def _craft(body):
    craft = body.get("craft")
    if craft not in CRAFTS:
        raise BusinessError("craft is outside its supported vocabulary", 400, code="input")
    return craft


def register_craft(conn, body, role):
    """登记展馆手艺，撤展馆和接手馆都先登记，作为匹配依据。"""
    record_id = _record_id(body)
    venue = venues.get(conn, body.get("venue_id"))
    craft = _craft(body)
    previous = conn.execute("SELECT * FROM venue_crafts WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if previous["venue_id"] != venue["record_id"] or previous["craft"] != craft:
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    if conn.execute("SELECT 1 FROM venue_crafts WHERE venue_id=?", (venue["record_id"],)).fetchone():
        raise BusinessError("Venue craft already registered", code="duplicate")
    conn.execute(
        "INSERT INTO venue_crafts(record_id, venue_id, craft) VALUES(?,?,?)",
        (record_id, venue["record_id"], craft),
    )
    row = conn.execute("SELECT * FROM venue_crafts WHERE record_id=?", (record_id,)).fetchone()
    return dict(row)


def register_successor(conn, body, role):
    """登记同届愿意接手的展馆；展馆须仍在营业，每个馆只能登记一次。"""
    record_id = _record_id(body)
    venue = venues.get(conn, body.get("venue_id"))
    fair = fairs.get(conn, venue["fair_id"])
    if fair["status"] != "published" or venue["status"] != "open":
        raise BusinessError("Successor must be an open venue of a published fair", 422, code="state")
    craft = _craft(body)
    previous = conn.execute("SELECT * FROM successors WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        values = (fair["record_id"], venue["record_id"], craft, "available")
        if tuple(previous[key] for key in ("fair_id", "venue_id", "craft", "status")) != values:
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return dict(previous)
    if conn.execute("SELECT 1 FROM successors WHERE venue_id=?", (venue["record_id"],)).fetchone():
        raise BusinessError("Venue already registered as a successor", code="duplicate")
    conn.execute(
        "INSERT INTO successors(record_id, fair_id, venue_id, craft, status) VALUES(?,?,?,?,'available')",
        (record_id, fair["record_id"], venue["record_id"], craft),
    )
    row = conn.execute("SELECT * FROM successors WHERE record_id=?", (record_id,)).fetchone()
    return dict(row)


def _withdrawn(conn, fair_id):
    rows = conn.execute(
        "SELECT v.record_id AS record_id, v.district AS district, v.status AS status, c.craft AS craft "
        "FROM venues v JOIN venue_crafts c ON c.venue_id = v.record_id "
        "WHERE v.fair_id=? AND v.status='withdrawn' ORDER BY v.record_id",
        (fair_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _available_successors(conn, fair_id):
    rows = conn.execute(
        "SELECT s.record_id AS record_id, s.venue_id AS venue_id, s.craft AS craft, "
        "v.district AS district, v.status AS venue_status "
        "FROM successors s JOIN venues v ON v.record_id = s.venue_id "
        "WHERE s.fair_id=? AND s.status='available' ORDER BY s.record_id",
        (fair_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _window(body):
    if not {"day", "start", "end"} <= body.keys():
        return None
    day, start, end = body.get("day"), body.get("start"), body.get("end")
    if type(day) is not int or type(start) is not int or type(end) is not int:
        raise BusinessError("Window fields must be integers", 400, code="input")
    if not (1 <= day <= 40000 and 0 <= start <= 23 and 1 <= end <= 24 and start < end):
        raise BusinessError("Window is outside its supported range", 400, code="input")
    return day, start, end


def _solutions(conn, withdrawn, successors, window):
    """回溯枚举一对一匹配（手艺相同），最多保留两个方案用于判定唯一性。"""
    ordered = {}
    for withdrawn_venue in withdrawn:
        options = [s for s in successors if s["craft"] == withdrawn_venue["craft"]
                   and s["venue_status"] == "open"]
        if window is not None:
            day, start, end = window
            options = [s for s in options
                       if hours.coverage(conn, s["venue_id"], day, start, end)]
        options.sort(key=lambda s, w=withdrawn_venue: (0 if s["district"] == w["district"] else 1,
                                                        s["record_id"]))
        ordered[withdrawn_venue["record_id"]] = options

    solutions = []

    def backtrack(index, assignment, used):
        if len(solutions) >= 2:
            return
        if index == len(withdrawn):
            solutions.append(dict(assignment))
            return
        venue_id = withdrawn[index]["record_id"]
        for option in ordered[venue_id]:
            if option["venue_id"] in used:
                continue
            assignment[venue_id] = option
            used.add(option["venue_id"])
            backtrack(index + 1, assignment, used)
            used.discard(option["venue_id"])
        assignment.pop(venue_id, None)

    backtrack(0, {}, set())
    return solutions


def plan(conn, body, role):
    """给出撤展馆到接手馆的一对一匹配，优先同区，其次记录号。"""
    fair = fairs.get(conn, body.get("fair_id"))
    if fair["status"] != "published":
        raise BusinessError("Fair is not published", 422, code="state")
    window = _window(body)
    withdrawn = _withdrawn(conn, fair["record_id"])
    if not withdrawn:
        raise BusinessError("No withdrawn venue awaits a successor", 422, code="no_successor")
    missing = sorted(row["record_id"] for row in withdrawn if not row["craft"])
    if missing:
        raise BusinessError("Withdrawn venue has no registered craft", 422, code="craft")
    successors = _available_successors(conn, fair["record_id"])
    solutions = _solutions(conn, withdrawn, successors, window)
    if not solutions:
        raise BusinessError("No successor covers every withdrawn venue", 422, code="no_successor")
    chosen = solutions[0]
    assignments = []
    for withdrawn_venue in withdrawn:
        successor = chosen[withdrawn_venue["record_id"]]
        assignments.append({
            "withdrawn_venue_id": withdrawn_venue["record_id"],
            "craft": withdrawn_venue["craft"],
            "successor_venue_id": successor["venue_id"],
            "successor_record_id": successor["record_id"],
            "same_district": successor["district"] == withdrawn_venue["district"],
        })
    return {"fair_id": fair["record_id"], "assignments": assignments,
            "unique": len(solutions) == 1}


def _affected_bundles(conn, fair_id, withdrawn_ids):
    rows = conn.execute(
        "SELECT * FROM bundles WHERE fair_id=? AND status='retired' ORDER BY record_id",
        (fair_id,),
    ).fetchall()
    affected = []
    for row in rows:
        offer = bundles.venue_ids(row["venues"])
        hits = sorted(offer & withdrawn_ids)
        if hits:
            affected.append((dict(row), hits))
    return affected


def confirm(conn, body, role):
    """整批改票：同一馆的票转到同一接手馆，原价、余票整体迁移，只转一次。"""
    fair = fairs.get(conn, body.get("fair_id"))
    batch_id = _record_id(body)
    raw_assignments = body.get("assignments")
    if type(raw_assignments) is not list or not raw_assignments:
        raise BusinessError("assignments must be a non-empty list", 400, code="input")

    existing = conn.execute("SELECT * FROM rebookings WHERE batch_id=?", (batch_id,)).fetchall()
    if existing:
        return _batch_result(conn, batch_id, fair["record_id"])

    assignment = {}
    for item in raw_assignments:
        if type(item) is not dict:
            raise BusinessError("Each assignment must be an object", 400, code="input")
        withdrawn_venue = venues.get(conn, item.get("withdrawn_venue_id"))
        successor_venue = venues.get(conn, item.get("successor_venue_id"))
        if withdrawn_venue["fair_id"] != fair["record_id"] or successor_venue["fair_id"] != fair["record_id"]:
            raise BusinessError("Assignment venue outside fair", 422, code="reference")
        if withdrawn_venue["status"] != "withdrawn":
            raise BusinessError("Only withdrawn venues need a successor", 422, code="state")
        successor_row = conn.execute(
            "SELECT * FROM successors WHERE venue_id=? AND status='available'",
            (successor_venue["record_id"],),
        ).fetchone()
        if successor_row is None:
            raise BusinessError("Venue is not an available successor", 422, code="no_successor")
        craft_row = conn.execute(
            "SELECT craft FROM venue_crafts WHERE venue_id=?", (withdrawn_venue["record_id"],),
        ).fetchone()
        if craft_row is None or craft_row["craft"] != successor_row["craft"]:
            raise BusinessError("Successor craft must continue the withdrawn craft", 422, code="craft")
        if withdrawn_venue["record_id"] in assignment or successor_venue["record_id"] in assignment.values():
            raise BusinessError("Each venue takes over at most one withdrawn venue", 422, code="capacity")
        assignment[withdrawn_venue["record_id"]] = successor_venue["record_id"]

    withdrawn_ids = set(assignment)
    affected = _affected_bundles(conn, fair["record_id"], withdrawn_ids)
    if not affected:
        raise BusinessError("No retired pass waits for rebooking", 422, code="no_successor")
    for row, hits in affected:
        if len(hits) != 1:
            raise BusinessError(
                "Pass spans more than one withdrawn venue and needs a manual rebooking",
                422, code="ambiguous")

    record_no = 0
    for row, hits in affected:
        record_no += 1
        old_ids = bundles.venue_ids(row["venues"])
        new_venues = ",".join(assignment.get(venue_id, venue_id) for venue_id in old_ids)
        new_pass_id = f"{row['record_id']}:R"
        if conn.execute("SELECT 1 FROM bundles WHERE record_id=?", (new_pass_id,)).fetchone():
            raise BusinessError("Rebooked pass already exists", code="duplicate")
        successor_venue_id = assignment[hits[0]]
        conn.execute(
            'INSERT INTO bundles ("record_id", "fair_id", "venues", "cost", "stock", "status") '
            "VALUES (?,?,?,?,?,'active')",
            (new_pass_id, fair["record_id"], new_venues, row["cost"], row["stock"]),
        )
        conn.execute(
            "UPDATE bundles SET stock=0, revision=revision+1 WHERE record_id=?",
            (row["record_id"],),
        )
        conn.execute(
            "INSERT INTO rebookings(record_id, batch_id, fair_id, old_pass_id, new_pass_id, "
            "withdrawn_venue_id, successor_venue_id, cost, transferred_stock) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (f"{batch_id}:{record_no}", batch_id, fair["record_id"], row["record_id"], new_pass_id,
             hits[0], successor_venue_id, row["cost"], row["stock"]),
        )
    conn.execute(
        f"UPDATE successors SET status='assigned' WHERE venue_id IN ({','.join('?' for _ in assignment)})",
        tuple(assignment.values()),
    )
    return _batch_result(conn, batch_id, fair["record_id"])


def _batch_result(conn, batch_id, fair_id):
    rows = conn.execute(
        "SELECT * FROM rebookings WHERE batch_id=? ORDER BY record_id", (batch_id,),
    ).fetchall()
    return {
        "batch_id": batch_id, "fair_id": fair_id, "count": len(rows),
        "rebookings": [{
            "old_pass_id": row["old_pass_id"], "new_pass_id": row["new_pass_id"],
            "withdrawn_venue_id": row["withdrawn_venue_id"],
            "successor_venue_id": row["successor_venue_id"],
            "cost": row["cost"], "transferred_stock": row["transferred_stock"],
        } for row in rows],
    }


def lookup(conn, body, role):
    """凭旧票号查接手馆与按原价转过去的新票余票。"""
    old_pass = bundles.get(conn, body.get("old_pass_id"))
    row = conn.execute(
        "SELECT * FROM rebookings WHERE old_pass_id=?", (old_pass["record_id"],),
    ).fetchone()
    if row is None:
        raise BusinessError("Old pass has no rebooking", 404, code="not_found")
    new_pass = bundles.get(conn, row["new_pass_id"])
    successor = venues.get(conn, row["successor_venue_id"])
    return {
        "old_pass_id": old_pass["record_id"], "old_status": old_pass["status"],
        "new_pass_id": new_pass["record_id"], "venues": new_pass["venues"],
        "cost": new_pass["cost"], "stock": new_pass["stock"], "status": new_pass["status"],
        "withdrawn_venue_id": row["withdrawn_venue_id"],
        "successor_venue_id": successor["record_id"],
        "successor_name": successor["name"], "batch_id": row["batch_id"],
    }


def register_sale(conn, body, role):
    """迟到销售补登：同一销售单号重试不重复扣票。"""
    record_id = _record_id(body)
    old_pass = bundles.get(conn, body.get("old_pass_id"))
    quantity = body.get("quantity")
    if type(quantity) is not int or not 1 <= quantity <= 9999:
        raise BusinessError("quantity must be an integer in 1–9999", 400, code="input")

    previous = conn.execute("SELECT * FROM sales WHERE record_id=?", (record_id,)).fetchone()
    if previous:
        if previous["old_pass_id"] != old_pass["record_id"] or previous["quantity"] != quantity:
            raise BusinessError("Record ID already identifies different data", code="duplicate")
        return _sale_result(conn, previous)

    rebooking = conn.execute(
        "SELECT * FROM rebookings WHERE old_pass_id=?", (old_pass["record_id"],),
    ).fetchone()
    if rebooking is not None:
        new_pass = bundles.get(conn, rebooking["new_pass_id"])
        if new_pass["stock"] < quantity:
            raise BusinessError("Transferred pass has insufficient stock", 422, code="stock")
        conn.execute(
            "UPDATE bundles SET stock=stock-?, revision=revision+1 WHERE record_id=?",
            (quantity, new_pass["record_id"]),
        )
        new_pass_id = new_pass["record_id"]
    else:
        if old_pass["status"] != "active" or old_pass["stock"] < quantity:
            raise BusinessError("Pass has insufficient stock", 422, code="stock")
        conn.execute(
            "UPDATE bundles SET stock=stock-?, revision=revision+1 WHERE record_id=?",
            (quantity, old_pass["record_id"]),
        )
        new_pass_id = None
    conn.execute(
        "INSERT INTO sales(record_id, old_pass_id, new_pass_id, quantity) VALUES(?,?,?,?)",
        (record_id, old_pass["record_id"], new_pass_id, quantity),
    )
    sale = conn.execute("SELECT * FROM sales WHERE record_id=?", (record_id,)).fetchone()
    return _sale_result(conn, sale)


def _sale_result(conn, sale):
    result = {"record_id": sale["record_id"], "old_pass_id": sale["old_pass_id"],
              "quantity": sale["quantity"]}
    if sale["new_pass_id"]:
        result["new_pass_id"] = sale["new_pass_id"]
        result["remaining_stock"] = bundles.get(conn, sale["new_pass_id"])["stock"]
    else:
        result["remaining_stock"] = bundles.get(conn, sale["old_pass_id"])["stock"]
    return result
