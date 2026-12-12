"""冬日版画周第十二天撤展—接手—改票场景的样本数据与端到端回放。"""
from domain.commands import OPERATIONS
from runtime.errors import BusinessError

DAY = 12
WINDOW = {"day": DAY, "start": 11, "end": 12}
BUDGET = 50
PAPER_CRAFT = "paper_carving"
WEAVING_CRAFT = "weaving_dyeing"


def _call(conn, operation, body):
    return OPERATIONS[operation][0](conn, body, "admin")


def build(conn):
    """在基础样本之上补齐题目中的 64 款三馆票、撤展馆手艺与两家接手馆。"""
    # 基础样本已有 V1 木纹、V2 云石、V3 纸刻间（东）、B1 双馆票、B2 一款三馆票。
    # V4 织染间（东）撤展馆，V5 西区纸艺坊、V6 东区染坊为接手馆。
    _call(conn, "add-venue", {"record_id": "V4", "fair_id": "F1", "name": "织染间",
                              "district": "east", "status": "open"})
    _call(conn, "add-venue", {"record_id": "V5", "fair_id": "F1", "name": "纸艺坊",
                              "district": "west", "status": "open"})
    _call(conn, "add-venue", {"record_id": "V6", "fair_id": "F1", "name": "染坊",
                              "district": "east", "status": "open"})
    for venue_id in ("V4", "V5", "V6"):
        _call(conn, "publish-hours", {"record_id": f"H-{venue_id}", "venue_id": venue_id,
                                      "day": DAY, "start": 9, "end": 16, "status": "published"})

    # B2 已登记，再补 31 款含纸刻间的三馆票，凑齐纸刻 32 款。
    for index in range(3, 34):
        _call(conn, "register-pass", {"record_id": f"BP{index}", "fair_id": "F1",
                                      "venues": "V1,V2,V3", "cost": 45, "stock": 8, "status": "active"})
    for index in range(1, 33):
        _call(conn, "register-pass", {"record_id": f"BW{index}", "fair_id": "F1",
                                      "venues": "V1,V2,V4", "cost": 45, "stock": 8, "status": "active"})

    # 撤展馆与接手馆的手艺登记。
    for venue_id, craft in (("V3", PAPER_CRAFT), ("V4", WEAVING_CRAFT),
                            ("V5", PAPER_CRAFT), ("V6", WEAVING_CRAFT)):
        _call(conn, "register-venue-craft", {"record_id": f"C-{venue_id}",
                                             "venue_id": venue_id, "craft": craft})
    _call(conn, "register-successor", {"record_id": "S5", "fair_id": "F1",
                                       "venue_id": "V5", "craft": PAPER_CRAFT})
    _call(conn, "register-successor", {"record_id": "S6", "fair_id": "F1",
                                       "venue_id": "V6", "craft": WEAVING_CRAFT})

    _call(conn, "find-pass-request", {"record_id": "QS", "fair_id": "F1", "venues": "V1,V2",
                                      "day": DAY, "start": 11, "end": 12, "budget": BUDGET})
    return {"bundles": 65, "paper_passes": 32, "weaving_passes": 32, "dual_passes": 1}


def withdraw(conn):
    for venue_id in ("V3", "V4"):
        _call(conn, "withdraw-venue", {"record_id": venue_id, "expected": 1})


def replay(conn):
    """按题目叙述顺序回放，记录每一步的可核查结果。"""
    trace = []

    def note(operation, body):
        try:
            result = _call(conn, operation, body)
        except BusinessError as error:
            result = {"status": error.status, **error.payload()}
        trace.append({"operation": operation, "body": body, "result": result})
        return result

    build(conn)
    note("search-passes", {"record_id": "QS"})
    note("withdraw-venue", {"record_id": "V3", "expected": 1})
    note("withdraw-venue", {"record_id": "V4", "expected": 1})
    note("search-passes", {"record_id": "QS"})
    plan = note("plan-handover", {"fair_id": "F1", **WINDOW})
    assignments = [{"withdrawn_venue_id": item["withdrawn_venue_id"],
                    "successor_venue_id": item["successor_venue_id"]}
                   for item in plan["assignments"]]
    note("confirm-handover", {"record_id": "RB1", "fair_id": "F1", "assignments": assignments})
    note("lookup-handover", {"old_pass_id": "BP3"})
    note("search-passes", {"record_id": "QS"})
    note("register-sale", {"record_id": "SALE-1", "old_pass_id": "BP3", "quantity": 1})
    note("lookup-handover", {"old_pass_id": "BP3"})
    return {"trace": trace}
