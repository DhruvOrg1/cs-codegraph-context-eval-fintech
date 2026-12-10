"""FastAPI application entrypoint: wires repositories, services, and routers
together behind one shared connection pool.
"""
from __future__ import annotations

from fastapi import FastAPI

from neobank.accounts.repository import AccountRepository
from neobank.accounts.routes import get_accounts_router
from neobank.accounts.service import AccountService
from neobank.audit.repository import AuditLogRepository
from neobank.audit.routes import get_audit_router
from neobank.audit.service import AuditService
from neobank.cards.repository import CardRepository
from neobank.cards.routes import get_cards_router
from neobank.cards.service import CardService
from neobank.compliance.repository import ComplianceRepository
from neobank.compliance.routes import get_compliance_router
from neobank.compliance.service import ComplianceService
from neobank.config import load_config
from neobank.db.connection import ConnectionPool
from neobank.fraud.repository import FraudRepository
from neobank.fraud.routes import get_fraud_router
from neobank.fraud.service import FraudService
from neobank.ledger.posting_engine import PostingEngine
from neobank.ledger.repository import LedgerRepository
from neobank.ledger.routes import get_ledger_router
from neobank.ledger.service import LedgerService
from neobank.lending.repository import LoanRepository
from neobank.lending.routes import get_lending_router
from neobank.lending.service import LendingService
from neobank.notifications.service import NotificationService
from neobank.payments.repository import TransferRepository
from neobank.payments.routes import get_payments_router
from neobank.payments.service import TransferService
from neobank.statements.repository import StatementRepository
from neobank.statements.routes import get_statements_router
from neobank.statements.service import StatementService
from neobank.utils.logging_utils import configure_logging


def create_app() -> FastAPI:
    configure_logging()
    config = load_config()
    pool = ConnectionPool(config.db)

    ledger_repo = LedgerRepository(pool)
    posting_engine = PostingEngine(ledger_repo)
    ledger = LedgerService(ledger_repo, posting_engine)

    accounts_repo = AccountRepository(pool)
    accounts = AccountService(accounts_repo, ledger)

    notifications = NotificationService()

    transfers_repo = TransferRepository(pool)
    payments = TransferService(transfers_repo, accounts, ledger, notifications)

    cards_repo = CardRepository(pool)
    cards = CardService(cards_repo, accounts, ledger, notifications)

    loans_repo = LoanRepository(pool)
    lending = LendingService(loans_repo, accounts, ledger, notifications)

    fraud_repo = FraudRepository(pool)
    fraud = FraudService(fraud_repo, notifications)
    payments.set_fraud_service(fraud)

    compliance_repo = ComplianceRepository(pool)
    compliance = ComplianceService(compliance_repo)

    statements_repo = StatementRepository(pool)
    statements = StatementService(statements_repo, notifications)

    audit_repo = AuditLogRepository(pool)
    audit = AuditService(audit_repo)

    app = FastAPI(title="NeoBank")
    app.include_router(get_ledger_router(ledger))
    app.include_router(get_accounts_router(accounts))
    app.include_router(get_payments_router(payments))
    app.include_router(get_cards_router(cards))
    app.include_router(get_lending_router(lending))
    app.include_router(get_fraud_router(fraud))
    app.include_router(get_compliance_router(compliance))
    app.include_router(get_statements_router(statements))
    app.include_router(get_audit_router(audit))
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
