import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import urllib.request

from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime import storage, web
from tests.support import ServiceCase, contains
from domain import story
from domain.commands import OPERATIONS


def prepare(conn):
    """建好撤展后的场景：64 款三馆票停售、双馆票在售、两家接手馆待命中。"""
    story.build(conn)
    story.withdraw(conn)
    plan = OPERATIONS["plan-handover"][0](conn, {"fair_id": "F1", **story.WINDOW}, "admin")
    return [{"withdrawn_venue_id": item["withdrawn_venue_id"],
             "successor_venue_id": item["successor_venue_id"]} for item in plan["assignments"]]


def rebooked_database():
    directory = TemporaryDirectory(prefix="service-handover-tests-")
    path = Path(directory.name) / "case.sqlite3"
    from app import seed
    seed(path)
    with storage.transaction(path) as conn:
        assignments = prepare(conn)
        OPERATIONS["confirm-handover"][0](
            conn, {"record_id": "RB1", "fair_id": "F1", "assignments": assignments}, "admin")
    return directory, path


class HandoverSetupTests(ServiceCase):
    def test_craft_registered_and_replayed(self):
        result = invoke("register-venue-craft",
                        {"record_id": "C-V3", "venue_id": "V3", "craft": "paper_carving"},
                        "operator", self.database)
        contains(self, result, {"record_id": "C-V3", "venue_id": "V3", "craft": "paper_carving"})
        again = invoke("register-venue-craft",
                       {"record_id": "C-V3", "venue_id": "V3", "craft": "paper_carving"},
                       "operator", self.database)
        self.assertEqual(again, result)

    def test_craft_vocabulary_rejected(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke("register-venue-craft",
                   {"record_id": "C-X", "venue_id": "V3", "craft": "engraving"},
                   "operator", self.database)
        self.assertEqual(rejected.exception.code, "input")

    def test_successor_must_be_open(self):
        invoke("withdraw-venue", {"record_id": "V3", "expected": 1}, "admin", self.database)
        with self.assertRaises(BusinessError) as rejected:
            invoke("register-successor",
                   {"record_id": "S3", "fair_id": "F1", "venue_id": "V3", "craft": "paper_carving"},
                   "operator", self.database)
        self.assertEqual(rejected.exception.code, "state")

    def test_successor_replay_idempotent(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
        result = invoke("register-successor",
                        {"record_id": "S5", "fair_id": "F1", "venue_id": "V5", "craft": "paper_carving"},
                        "operator", self.database)
        self.assertEqual(result["status"], "available")
        again = invoke("register-successor",
                       {"record_id": "S5", "fair_id": "F1", "venue_id": "V5", "craft": "paper_carving"},
                       "operator", self.database)
        self.assertEqual(again, result)

    def test_viewer_cannot_register(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke("register-venue-craft",
                   {"record_id": "C-V3", "venue_id": "V3", "craft": "paper_carving"},
                   "viewer", self.database)
        self.assertEqual(rejected.exception.status, 403)


class WithdrawalStockTests(ServiceCase):
    def test_withdraw_retires_triple_passes_but_keeps_dual_pass(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
        before = invoke("search-passes", {"record_id": "QS"}, "viewer", self.database)
        self.assertEqual(len(before["candidates"]), 65)
        invoke("withdraw-venue", {"record_id": "V3", "expected": 1}, "admin", self.database)
        invoke("withdraw-venue", {"record_id": "V4", "expected": 1}, "admin", self.database)
        after = invoke("search-passes", {"record_id": "QS"}, "viewer", self.database)
        self.assertEqual([item["pass"] for item in after["candidates"]], ["B1"])
        total = self._total_stock()
        self.assertEqual(total, 520)
        retired = invoke("list-bundles", {"fair_id": "F1", "limit": 100}, "viewer", self.database)
        retired_rows = [item for item in retired["items"] if item["status"] == "retired"]
        self.assertEqual(len(retired_rows), 64)
        self.assertTrue(all(item["stock"] == 8 for item in retired_rows))

    def _total_stock(self):
        with storage.transaction(self.database, write=False) as conn:
            return conn.execute("SELECT coalesce(sum(stock),0) AS total FROM bundles").fetchone()["total"]

    def test_naming_withdrawn_venue_still_has_no_ticket(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
        invoke("withdraw-venue", {"record_id": "V3", "expected": 1}, "admin", self.database)
        open_venues = invoke("participating-venues", {"fair_id": "F1"}, "viewer", self.database)
        self.assertNotIn("V3", [item["record_id"] for item in open_venues["venues"]])
        invoke("find-pass-request",
               {"record_id": "QV3", "fair_id": "F1", "venues": "V1,V3", "day": 12,
                "start": 11, "end": 12, "budget": 50}, "operator", self.database)
        result = invoke("search-passes", {"record_id": "QV3"}, "viewer", self.database)
        contains(self, result, {"candidates": [], "closed": ["V3"]})


class MatchingTests(ServiceCase):
    def test_matching_follows_craft_and_marks_district_preference(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
            story.withdraw(conn)
        plan = invoke("plan-handover", {"fair_id": "F1", **story.WINDOW}, "viewer", self.database)
        self.assertTrue(plan["unique"])
        by_venue = {item["withdrawn_venue_id"]: item for item in plan["assignments"]}
        contains(self, by_venue["V3"], {"successor_venue_id": "V5", "craft": "paper_carving",
                                        "same_district": False})
        contains(self, by_venue["V4"], {"successor_venue_id": "V6", "craft": "weaving_dyeing",
                                        "same_district": True})

    def test_craft_mismatch_rejected_at_confirm(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
            story.withdraw(conn)
        bad = [{"withdrawn_venue_id": "V3", "successor_venue_id": "V6"},
               {"withdrawn_venue_id": "V4", "successor_venue_id": "V5"}]
        with self.assertRaises(BusinessError) as rejected:
            invoke("confirm-handover",
                   {"record_id": "RB-BAD", "fair_id": "F1", "assignments": bad},
                   "admin", self.database)
        self.assertEqual(rejected.exception.code, "craft")

    def test_one_successor_cannot_take_two_venues(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
            # 再登记一家纸刻撤展馆，制造两个同手艺撤展馆争抢同一接手馆。
            OPERATIONS["add-venue"][0](conn, {"record_id": "V7", "fair_id": "F1", "name": "第二纸刻间",
                                              "district": "west", "status": "open"}, "admin")
            OPERATIONS["publish-hours"][0](conn, {"record_id": "H-V7", "venue_id": "V7", "day": 12,
                                                  "start": 9, "end": 16, "status": "published"}, "admin")
            OPERATIONS["register-venue-craft"][0](conn, {"record_id": "C-V7", "venue_id": "V7",
                                                         "craft": "paper_carving"}, "admin")
            OPERATIONS["withdraw-venue"][0](conn, {"record_id": "V7", "expected": 1}, "admin")
            story.withdraw(conn)
        bad = [{"withdrawn_venue_id": "V3", "successor_venue_id": "V5"},
               {"withdrawn_venue_id": "V7", "successor_venue_id": "V5"}]
        with self.assertRaises(BusinessError) as rejected:
            invoke("confirm-handover",
                   {"record_id": "RB-BAD2", "fair_id": "F1", "assignments": bad},
                   "admin", self.database)
        self.assertEqual(rejected.exception.code, "capacity")

    def test_window_requires_open_successor(self):
        with storage.transaction(self.database) as conn:
            story.build(conn)
            story.withdraw(conn)
        with self.assertRaises(BusinessError) as rejected:
            invoke("plan-handover",
                   {"fair_id": "F1", "day": 13, "start": 11, "end": 12},
                   "viewer", self.database)
        self.assertEqual(rejected.exception.code, "no_successor")


class ConfirmHandoverTests(ServiceCase):
    def setUp(self):
        super().setUp()
        with storage.transaction(self.database) as conn:
            self.assignments = prepare(conn)

    def test_confirm_transfers_all_passes_at_original_price(self):
        result = invoke("confirm-handover",
                        {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
                        "admin", self.database)
        self.assertEqual(result["count"], 64)
        self.assertTrue(all(item["cost"] == 45 and item["transferred_stock"] == 8
                            for item in result["rebookings"]))
        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) AS c FROM bundles WHERE status='active'").fetchone()["c"], 65)
            self.assertEqual(conn.execute(
                "SELECT count(*) AS c FROM bundles WHERE status='retired' AND stock=0").fetchone()["c"], 64)
            successors = conn.execute("SELECT record_id,status FROM successors ORDER BY record_id").fetchall()
            self.assertTrue(all(row["status"] == "assigned" for row in successors))

    def test_same_venue_passes_share_one_destination(self):
        invoke("confirm-handover",
               {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
               "admin", self.database)
        with storage.transaction(self.database, write=False) as conn:
            paper = conn.execute(
                "SELECT DISTINCT successor_venue_id FROM rebookings WHERE withdrawn_venue_id='V3'").fetchall()
            weaving = conn.execute(
                "SELECT DISTINCT successor_venue_id FROM rebookings WHERE withdrawn_venue_id='V4'").fetchall()
        self.assertEqual([row["successor_venue_id"] for row in paper], ["V5"])
        self.assertEqual([row["successor_venue_id"] for row in weaving], ["V6"])

    def test_lookup_by_old_pass_id(self):
        invoke("confirm-handover",
               {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
               "admin", self.database)
        result = invoke("lookup-handover", {"old_pass_id": "BW7"}, "viewer", self.database)
        contains(self, result, {"old_pass_id": "BW7", "new_pass_id": "BW7:R", "cost": 45,
                                "stock": 8, "status": "active", "successor_venue_id": "V6",
                                "successor_name": "染坊"})

    def test_lookup_unknown_old_pass(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke("lookup-handover", {"old_pass_id": "B1"}, "viewer", self.database)
        self.assertEqual(rejected.exception.status, 404)

    def test_search_lists_all_65_after_rebooking(self):
        invoke("confirm-handover",
               {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
               "admin", self.database)
        result = invoke("search-passes", {"record_id": "QS"}, "viewer", self.database)
        self.assertEqual(len(result["candidates"]), 65)
        costs = sorted(set(item["cost"] for item in result["candidates"]))
        self.assertEqual(costs, [35, 45])

    def test_repeat_confirm_is_idempotent_without_double_transfer(self):
        body = {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments}
        first = invoke("confirm-handover", body, "admin", self.database)
        second = invoke("confirm-handover", body, "admin", self.database)
        self.assertEqual(first, second)
        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS c FROM rebookings").fetchone()["c"], 64)
            self.assertEqual(conn.execute(
                "SELECT count(*) AS c FROM bundles WHERE record_id LIKE '%:R'").fetchone()["c"], 64)

    def test_second_batch_rejected_after_successors_assigned(self):
        invoke("confirm-handover",
               {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
               "admin", self.database)
        with self.assertRaises(BusinessError) as rejected:
            invoke("confirm-handover",
                   {"record_id": "RB2", "fair_id": "F1", "assignments": self.assignments},
                   "admin", self.database)
        self.assertEqual(rejected.exception.code, "no_successor")

    def test_viewer_cannot_confirm(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke("confirm-handover",
                   {"record_id": "RB1", "fair_id": "F1", "assignments": self.assignments},
                   "viewer", self.database)
        self.assertEqual(rejected.exception.status, 403)

    def test_pass_spanning_two_withdrawn_venues_rejected(self):
        # 全新库：先注册一款同时含两家待撤展馆的票，再撤展，使其随撤展停售。
        directory = TemporaryDirectory(prefix="service-ambiguous-")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "case.sqlite3"
        from app import seed
        seed(path)
        with storage.transaction(path) as conn:
            story.build(conn)
            OPERATIONS["register-pass"][0](conn, {"record_id": "B-BOTH", "fair_id": "F1",
                                                  "venues": "V1,V3,V4", "cost": 60,
                                                  "stock": 8, "status": "active"}, "admin")
            story.withdraw(conn)
            plan = OPERATIONS["plan-handover"][0](conn, {"fair_id": "F1", **story.WINDOW}, "admin")
            assignments = [{"withdrawn_venue_id": item["withdrawn_venue_id"],
                            "successor_venue_id": item["successor_venue_id"]}
                           for item in plan["assignments"]]
        with self.assertRaises(BusinessError) as rejected:
            invoke("confirm-handover",
                   {"record_id": "RB-AMB", "fair_id": "F1", "assignments": assignments},
                   "admin", path)
        self.assertEqual(rejected.exception.code, "ambiguous")
        # 失败回滚：不应留下任何改票记录或新票。
        with storage.transaction(path, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) c FROM rebookings").fetchone()["c"], 0)
            self.assertEqual(conn.execute(
                "SELECT count(*) c FROM bundles WHERE record_id LIKE '%:R'").fetchone()["c"], 0)


class ConcurrentSubmitTests(ServiceCase):
    def test_two_tellers_submit_same_batch_transfer_once(self):
        with storage.transaction(self.database) as conn:
            assignments = prepare(conn)
        body = {"record_id": "RB1", "fair_id": "F1", "assignments": assignments}
        outcomes, errors = [], []

        def submit():
            try:
                outcomes.append(invoke("confirm-handover", body, "admin", self.database,
                                       request_key="handover-key-1"))
            except BusinessError as error:
                errors.append(error.payload())

        threads = [threading.Thread(target=submit) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(outcomes[0], outcomes[1])
        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS c FROM rebookings").fetchone()["c"], 64)
            self.assertEqual(conn.execute(
                "SELECT count(*) AS c FROM bundles WHERE record_id LIKE '%:R' AND stock=8").fetchone()["c"], 64)
            total = conn.execute("SELECT coalesce(sum(stock),0) AS total FROM bundles").fetchone()["total"]
        self.assertEqual(total, 520)


class LateSaleTests(ServiceCase):
    def test_late_sale_deducts_new_pass_and_retry_is_safe(self):
        directory, path = rebooked_database()
        self.addCleanup(directory.cleanup)
        sale = {"record_id": "SALE-1", "old_pass_id": "BP3", "quantity": 1}
        first = invoke("register-sale", sale, "operator", path)
        second = invoke("register-sale", sale, "operator", path)
        self.assertEqual(first, second)
        contains(self, first, {"new_pass_id": "BP3:R", "remaining_stock": 7})
        with storage.transaction(path, write=False) as conn:
            old = conn.execute("SELECT * FROM bundles WHERE record_id='BP3'").fetchone()
            self.assertEqual(old["status"], "retired")
            self.assertEqual(old["stock"], 0)
            self.assertEqual(conn.execute("SELECT count(*) AS c FROM sales").fetchone()["c"], 1)

    def test_sale_id_cannot_change_payload(self):
        directory, path = rebooked_database()
        self.addCleanup(directory.cleanup)
        invoke("register-sale", {"record_id": "SALE-2", "old_pass_id": "BP3", "quantity": 1},
               "operator", path)
        with self.assertRaises(BusinessError) as rejected:
            invoke("register-sale", {"record_id": "SALE-2", "old_pass_id": "BP3", "quantity": 2},
                   "operator", path)
        self.assertEqual(rejected.exception.code, "duplicate")

    def test_sale_against_active_pass_still_works(self):
        result = invoke("register-sale",
                        {"record_id": "SALE-B1", "old_pass_id": "B1", "quantity": 1},
                        "operator", self.database)
        contains(self, result, {"old_pass_id": "B1", "remaining_stock": 7})
        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute(
                "SELECT stock FROM bundles WHERE record_id='B1'").fetchone()["stock"], 7)

    def test_oversold_rejected(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke("register-sale",
                   {"record_id": "SALE-BIG", "old_pass_id": "B1", "quantity": 9},
                   "operator", self.database)
        self.assertEqual(rejected.exception.code, "stock")


class SearchPerformanceTests(ServiceCase):
    def test_32_distinct_queries_list_65_within_budget_window(self):
        directory, path = rebooked_database()
        self.addCleanup(directory.cleanup)
        import os
        previous = os.environ.get("SERVICE_DATABASE")
        os.environ["SERVICE_DATABASE"] = str(path)
        self.addCleanup(lambda: os.environ.pop("SERVICE_DATABASE")
                        if previous is None else os.environ.__setitem__("SERVICE_DATABASE", previous))

        server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
        self.addCleanup(stop)

        def post(path_name, body, token=None):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}{path_name}",
                data=json.dumps(body).encode(), headers=headers)
            with urllib.request.urlopen(request) as response:
                return json.load(response)

        viewer = post("/session", {"role": "viewer", "password": "viewer-demo"})["token"]
        operator = post("/session", {"role": "operator", "password": "operator-demo"})["token"]
        query = {"fair_id": "F1", "venues": "V1,V2", "day": 12, "start": 11,
                 "end": 12, "budget": 50}
        # 预热：让服务线程完成建连、迁移和缓存预热，后续计时反映稳态接口耗时。
        for index in range(8):
            post("/commands/find-pass-request", {"record_id": f"WARM{index}", **query}, operator)
            post("/commands/search-passes", {"record_id": f"WARM{index}"}, viewer)

        import gc
        gc.collect()
        gc.disable()
        self.addCleanup(gc.enable)
        durations = []
        try:
            for index in range(32):
                query_id = f"QP{index}"
                post("/commands/find-pass-request", {"record_id": query_id, **query}, operator)
                start = time.perf_counter()
                result = post("/commands/search-passes", {"record_id": query_id}, viewer)
                durations.append((time.perf_counter() - start) * 1000)
                self.assertEqual(len(result["candidates"]), 65)
        finally:
            gc.enable()
        self.assertGreaterEqual(sum(1 for value in durations if value < 10), 31,
                                f"latencies(ms)={[round(value, 2) for value in durations]}")

