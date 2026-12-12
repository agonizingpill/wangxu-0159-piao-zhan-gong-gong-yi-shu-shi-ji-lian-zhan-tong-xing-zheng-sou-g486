from runtime.dispatch import invoke
from runtime.errors import BusinessError
from tests.support import ServiceCase, contains


class WorkflowTests(ServiceCase):
    def test_fair_cancel_blocks_all_passes(self):
        result = invoke('cancel-fair', {'record_id': 'F1', 'expected': 1}, 'admin', self.database)
        contains(self, result, {'status': 'cancelled'})
        result = invoke('participating-venues', {'fair_id': 'F1'}, 'viewer', self.database)
        contains(self, result, {'venues': []})
        result = invoke('search-passes', {'record_id': 'Q1'}, 'viewer', self.database)
        contains(self, result, {'candidates': [], 'closed': ['V1', 'V2'], 'fair_revision': 2})

