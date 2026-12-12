from runtime.dispatch import invoke
from runtime.errors import BusinessError
from tests.support import ServiceCase, contains


class VenuesTests(ServiceCase):
    def test_source_record_saved(self):
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'})

    def test_source_replay_is_idempotent(self):
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'revision': 1})

    def test_invalid_source_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('add-venue', {'record_id': 'V4', 'fair_id': 'absent', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 422)
        self.assertEqual(rejected.exception.code, 'reference')

    def test_source_write_requires_editor(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('add-venue', {'record_id': 'V4-denied', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_withdrawn_venue_removed(self):
        result = invoke('withdraw-venue', {'record_id': 'V1', 'expected': 1}, 'admin', self.database)
        contains(self, result, {'status': 'withdrawn'})
        result = invoke('participating-venues', {'fair_id': 'F1'}, 'viewer', self.database)
        contains(self, result, {'venues': [{'record_id': 'V2'}, {'record_id': 'V3'}]})

    def test_fair_cancellation_removes_venues(self):
        result = invoke('cancel-fair', {'record_id': 'F1', 'expected': 1}, 'admin', self.database)
        contains(self, result, {'status': 'cancelled'})
        result = invoke('participating-venues', {'fair_id': 'F1'}, 'viewer', self.database)
        contains(self, result, {'venues': []})

    def test_history_requires_write_role(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-venues', {'record_id': 'V4'}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 403)
        self.assertEqual(rejected.exception.code, 'forbidden')

    def test_new_record_has_history(self):
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'record_id': 'V4', 'revision': 1})
        result = invoke('history-venues', {'record_id': 'V4'}, 'operator', self.database)
        contains(self, result, {'revision': 1, 'next_revision': None, 'history': [{'revision': 1, 'snapshot': {'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}}]})
        result = invoke('history-venues', {'record_id': 'V4', 'after_revision': 1}, 'operator', self.database)
        contains(self, result, {'history': []})

    def test_partition_filter_rejects_non_value(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-venues', {'fair_id': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        result = invoke('list-venues', {'fair_id': 'F1', 'after': 'zzzz'}, 'viewer', self.database)
        contains(self, result, {'items': [], 'next': None})

    def test_query_cursor_rejects_boolean(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-venues', {'limit': True}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')
        with self.assertRaises(BusinessError) as rejected:
            invoke('list-venues', {'after': []}, 'viewer', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_read_missing_record_denied(self):
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-venues', {'record_id': 'unregistered-id'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 404)
        self.assertEqual(rejected.exception.code, 'not_found')

    def test_history_page_boundary(self):
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        result = invoke('history-venues', {'record_id': 'V4', 'limit': 1}, 'operator', self.database)
        contains(self, result, {'next_revision': None})
        with self.assertRaises(BusinessError) as rejected:
            invoke('history-venues', {'record_id': 'V4', 'after_revision': 2}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 400)
        self.assertEqual(rejected.exception.code, 'input')

    def test_source_id_cannot_be_reassigned(self):
        result = invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        contains(self, result, {'revision': 1})
        with self.assertRaises(BusinessError) as rejected:
            invoke('add-venue', {'record_id': 'V4', 'fair_id': 'F1', 'name': '映线工坊x', 'district': 'east', 'status': 'open'}, 'operator', self.database)
        self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(rejected.exception.code, 'duplicate')

