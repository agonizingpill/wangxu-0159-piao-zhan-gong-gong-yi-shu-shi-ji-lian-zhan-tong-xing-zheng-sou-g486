from runtime.dispatch import invoke
from runtime.errors import BusinessError
from tests.support import ServiceCase, contains


class FairsTests(ServiceCase):
    def test_source_record_saved(self):
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'})
        result = invoke('active-fairs', {'day': 12}, 'viewer', self.database)
        contains(self, result, {'fairs': ['F1', 'F2']})

    def test_source_replay_is_idempotent(self):
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'revision': 1})

    def test_invalid_source_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 9, 'status': 'published'}, 'admin', self.database)
        self.assertEqual(rejected.exception.status, 422)
        self.assertEqual(rejected.exception.code, 'period')

    def test_source_write_requires_editor(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('publish-fair', {'record_id': 'F2-denied', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_cancelled_fair_removed(self):
        result = invoke('cancel-fair', {'record_id': 'F1', 'expected': 1}, 'admin', self.database)
        contains(self, result, {'status': 'cancelled'})
        result = invoke('active-fairs', {'day': 12}, 'viewer', self.database)
        contains(self, result, {'fairs': []})

    def test_outside_calendar(self):
        result = invoke('active-fairs', {'day': 17}, 'viewer', self.database)
        contains(self, result, {'fairs': []})

    def test_history_requires_write_role(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-fairs', {'record_id': 'F2'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_new_record_has_history(self):
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'record_id': 'F2', 'revision': 1})
        result = invoke('history-fairs', {'record_id': 'F2'}, 'operator', self.database)
        contains(self, result, {'revision': 1, 'next_revision': None, 'history': [{'revision': 1, 'snapshot': {'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}}]})
        result = invoke('history-fairs', {'record_id': 'F2', 'after_revision': 1}, 'operator', self.database)
        contains(self, result, {'history': []})

    def test_partition_filter_rejects_non_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-fairs', {'name': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        result = invoke('list-fairs', {'name': '春日装置展', 'after': 'zzzz'}, 'viewer', self.database)
        contains(self, result, {'items': [], 'next': None})

    def test_query_cursor_rejects_boolean(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-fairs', {'limit': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-fairs', {'after': []}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_read_missing_record_denied(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-fairs', {'record_id': 'unregistered-id'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 404)
        self.assertEqual(rejected.exception.code, 'not_found')

    def test_history_page_boundary(self):
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('history-fairs', {'record_id': 'F2', 'limit': 1}, 'operator', self.database)
        contains(self, result, {'next_revision': None})
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-fairs', {'record_id': 'F2', 'after_revision': 2}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_source_id_cannot_be_reassigned(self):
        result = invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        contains(self, result, {'revision': 1})
        with self.assertRaises(BusinessError) as rejected:
            invoke('publish-fair', {'record_id': 'F2', 'name': '春日装置展x', 'start_day': 10, 'end_day': 16, 'status': 'published'}, 'admin', self.database)
        self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(rejected.exception.code, 'duplicate')

