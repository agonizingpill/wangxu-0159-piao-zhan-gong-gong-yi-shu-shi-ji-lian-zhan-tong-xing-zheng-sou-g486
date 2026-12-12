from runtime.dispatch import invoke
from runtime.errors import BusinessError
from tests.support import ServiceCase, contains


class SearchTests(ServiceCase):
    def test_source_record_saved(self):
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40})
        result = invoke('search-passes', {'record_id': 'Q2'}, 'viewer', self.database)
        contains(self, result, {'candidates': [{'pass': 'B1'}]})

    def test_source_replay_is_idempotent(self):
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'revision': 1})

    def test_invalid_source_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 15, 'end': 12, 'budget': 40}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 422)
        self.assertEqual(rejected.exception.code, 'hours')

    def test_source_write_requires_editor(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('find-pass-request', {'record_id': 'Q2-denied', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_closed_requested_venue_blocks_all_passes(self):
        result = invoke('close-hours', {'record_id': 'H1', 'expected': 1}, 'operator', self.database)
        contains(self, result, {'status': 'closed'})
        result = invoke('search-passes', {'record_id': 'Q1'}, 'viewer', self.database)
        contains(self, result, {'candidates': [], 'closed': ['V1']})

    def test_retired_pass_or_stock_filtered(self):
        result = invoke('update-pass-stock', {'record_id': 'B1', 'expected': 1, 'stock': 0, 'status': 'active'}, 'operator', self.database)
        contains(self, result, {'stock': 0})
        result = invoke('search-passes', {'record_id': 'Q1'}, 'viewer', self.database)
        contains(self, result, {'candidates': [{'pass': 'B2'}]})

    def test_history_requires_write_role(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-search', {'record_id': 'Q2'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_new_record_has_history(self):
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'record_id': 'Q2', 'revision': 1})
        result = invoke('history-search', {'record_id': 'Q2'}, 'operator', self.database)
        contains(self, result, {'revision': 1, 'next_revision': None, 'history': [{'revision': 1, 'snapshot': {'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}}]})
        result = invoke('history-search', {'record_id': 'Q2', 'after_revision': 1}, 'operator', self.database)
        contains(self, result, {'history': []})

    def test_partition_filter_rejects_non_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-search', {'fair_id': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        result = invoke('list-search', {'fair_id': 'F1', 'after': 'zzzz'}, 'viewer', self.database)
        contains(self, result, {'items': [], 'next': None})

    def test_query_cursor_rejects_boolean(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-search', {'limit': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-search', {'after': []}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_read_missing_record_denied(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-search', {'record_id': 'unregistered-id'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 404)
        self.assertEqual(rejected.exception.code, 'not_found')

    def test_history_page_boundary(self):
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('history-search', {'record_id': 'Q2', 'limit': 1}, 'operator', self.database)
        contains(self, result, {'next_revision': None})
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-search', {'record_id': 'Q2', 'after_revision': 2}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_source_id_cannot_be_reassigned(self):
        result = invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        with self.assertRaises(BusinessError) as rejected:
            invoke('find-pass-request', {'record_id': 'Q2', 'fair_id': 'F1', 'venues': 'V1,V2x', 'day': 12, 'start': 11, 'end': 12, 'budget': 40}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(rejected.exception.code, 'duplicate')

