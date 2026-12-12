from runtime.dispatch import invoke
from runtime.errors import BusinessError
from tests.support import ServiceCase, contains


class BundlesTests(ServiceCase):
    def test_source_record_saved(self):
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'})

    def test_source_replay_is_idempotent(self):
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'revision': 1})

    def test_invalid_source_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V1', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 422)
        self.assertEqual(rejected.exception.code, 'venues')

    def test_source_write_requires_editor(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('register-pass', {'record_id': 'B3-denied', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_exhaustion_recorded(self):
        result = invoke('update-pass-stock', {'record_id': 'B1', 'expected': 1, 'stock': 0, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'stock': 0, 'revision': 2})

    def test_stale_stock_rejected(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('update-pass-stock', {'record_id': 'B1', 'expected': 2, 'stock': 0, 'status': 'active'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(rejected.exception.code, 'stale')

    def test_history_requires_write_role(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-bundles', {'record_id': 'B3'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_new_record_has_history(self):
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'record_id': 'B3', 'revision': 1})
        result = invoke('history-bundles', {'record_id': 'B3'}, 'operator', self.database)
        contains(self, result, {'revision': 1, 'next_revision': None, 'history': [{'revision': 1, 'snapshot': {'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}}]})
        result = invoke('history-bundles', {'record_id': 'B3', 'after_revision': 1}, 'operator', self.database)
        contains(self, result, {'history': []})

    def test_partition_filter_rejects_non_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-bundles', {'fair_id': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        result = invoke('list-bundles', {'fair_id': 'F1', 'after': 'zzzz'}, 'viewer', self.database)
        contains(self, result, {'items': [], 'next': None})

    def test_query_cursor_rejects_boolean(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-bundles', {'limit': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-bundles', {'after': []}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_read_missing_record_denied(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-bundles', {'record_id': 'unregistered-id'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 404)
        self.assertEqual(rejected.exception.code, 'not_found')

    def test_history_page_boundary(self):
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('history-bundles', {'record_id': 'B3', 'limit': 1}, 'operator', self.database)
        contains(self, result, {'next_revision': None})
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-bundles', {'record_id': 'B3', 'after_revision': 2}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_source_id_cannot_be_reassigned(self):
        result = invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        with self.assertRaises(BusinessError) as rejected:
            invoke('register-pass', {'record_id': 'B3', 'fair_id': 'F1', 'venues': 'V1,V2x', 'cost': 38, 'stock': 8, 'status': 'active'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(rejected.exception.code, 'duplicate')

