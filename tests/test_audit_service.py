from neobank.audit.models import AuditAction, AuditLogEntry
from neobank.audit.service import AuditService


class FakeAuditLogRepository:
    def __init__(self) -> None:
        self._entries: list[AuditLogEntry] = []
        self._next_id = 1

    def insert_entry(self, actor_email, action, target_type, target_id, details=""):
        entry = AuditLogEntry(
            id=self._next_id, actor_email=actor_email, action=action,
            target_type=target_type, target_id=target_id, details=details,
        )
        self._next_id += 1
        self._entries.append(entry)
        return entry

    def list_for_target(self, target_type, target_id):
        return [e for e in self._entries if e.target_type == target_type and e.target_id == target_id]


def test_record_creates_an_entry():
    audit = AuditService(FakeAuditLogRepository())
    entry = audit.record("admin@example.com", AuditAction.ACCOUNT_FROZEN, "account", 42, "manual freeze")
    assert entry.target_id == 42
    assert entry.action == AuditAction.ACCOUNT_FROZEN


def test_history_for_filters_by_target():
    audit = AuditService(FakeAuditLogRepository())
    audit.record("admin@example.com", AuditAction.ACCOUNT_FROZEN, "account", 1)
    audit.record("admin@example.com", AuditAction.ACCOUNT_CLOSED, "account", 2)
    history = audit.history_for("account", 1)
    assert len(history) == 1
    assert history[0].action == AuditAction.ACCOUNT_FROZEN


def test_history_for_empty_target_is_empty():
    audit = AuditService(FakeAuditLogRepository())
    assert audit.history_for("account", 999) == []
