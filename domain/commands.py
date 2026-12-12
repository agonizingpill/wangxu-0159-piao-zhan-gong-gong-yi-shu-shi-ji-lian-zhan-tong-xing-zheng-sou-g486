"""Operations exposed to the HTTP and local CLI dispatchers."""
from domain import fairs, venues, hours, bundles, search, handover

OPERATIONS = {
    'active-fairs': (fairs.calendar, ("admin", "operator", "viewer")),
    'add-venue': (venues.create, ("admin", "operator")),
    'cancel-fair': (fairs.cancel, ("admin",)),
    'close-hours': (hours.close, ("admin", "operator")),
    'confirm-handover': (handover.confirm, ("admin", "operator")),
    'find-pass-request': (search.create, ("admin", "operator")),
    'history-bundles': (bundles.history, ("admin", "operator")),
    'history-fairs': (fairs.history, ("admin", "operator")),
    'history-hours': (hours.history, ("admin", "operator")),
    'history-search': (search.history, ("admin", "operator")),
    'history-venues': (venues.history, ("admin", "operator")),
    'list-bundles': (bundles.list_records, ("admin", "operator", "viewer")),
    'list-fairs': (fairs.list_records, ("admin", "operator", "viewer")),
    'list-hours': (hours.list_records, ("admin", "operator", "viewer")),
    'list-search': (search.list_records, ("admin", "operator", "viewer")),
    'list-venues': (venues.list_records, ("admin", "operator", "viewer")),
    'lookup-handover': (handover.lookup, ("admin", "operator", "viewer")),
    'participating-venues': (venues.available, ("admin", "operator", "viewer")),
    'plan-handover': (handover.plan, ("admin", "operator", "viewer")),
    'publish-fair': (fairs.create, ("admin",)),
    'publish-hours': (hours.create, ("admin", "operator")),
    'register-pass': (bundles.create, ("admin", "operator")),
    'register-sale': (handover.register_sale, ("admin", "operator")),
    'register-successor': (handover.register_successor, ("admin", "operator")),
    'register-venue-craft': (handover.register_craft, ("admin", "operator")),
    'search-passes': (search.recommend, ("admin", "operator", "viewer")),
    'update-pass-stock': (bundles.adjust, ("admin", "operator")),
    'withdraw-venue': (venues.release, ("admin",)),
}

NO_REPLAY = ('active-fairs', 'history-bundles', 'history-fairs', 'history-hours', 'history-search', 'history-venues', 'list-bundles', 'list-fairs', 'list-hours', 'list-search', 'list-venues', 'lookup-handover', 'participating-venues', 'plan-handover', 'search-passes')
