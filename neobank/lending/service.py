"""Orchestrates loan origination and repayment, using the underwriting
engine for decisioning/math and the ledger for the actual money movement."""
from __future__ import annotations

import logging

from neobank.accounts.models import AccountType
from neobank.accounts.service import AccountService
from neobank.lending.models import Loan, LoanApplication, LoanStatus
from neobank.lending.repository import LoanRepository
from neobank.lending.underwriting import (
    UnderwritingDecision,
    UnderwritingEngine,
    allocate_payment,
    calculate_early_payoff_amount,
    calculate_late_fee,
    generate_amortization_schedule,
)
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService

logger = logging.getLogger("neobank.lending.service")


class LendingService:
    def __init__(
        self, repository: LoanRepository, accounts: AccountService, ledger: LedgerService,
        notifications: NotificationService, underwriting: UnderwritingEngine | None = None,
    ) -> None:
        self._repository = repository
        self._accounts = accounts
        self._ledger = ledger
        self._notifications = notifications
        self._underwriting = underwriting or UnderwritingEngine()

    def apply_for_loan(self, application: LoanApplication) -> UnderwritingDecision:
        decision = self._underwriting.evaluate_application(application)
        self._notifications.send_loan_decision(application.customer_id, decision.approved)
        return decision

    def originate_loan(
        self, application: LoanApplication, decision: UnderwritingDecision, deposit_account_id: int
    ) -> Loan:
        """Called after `apply_for_loan` returns an approved decision:
        opens the loan's own internal account, records the loan, generates
        and stores the full amortization schedule, and disburses the
        proceeds to the customer's deposit account."""
        if not decision.approved:
            raise ValueError("Cannot originate a loan from a declined decision")

        loan_account = self._accounts.open_account(application.customer_id, AccountType.LOAN)
        loan = self._repository.insert_loan(
            customer_id=application.customer_id, loan_account_id=loan_account.id,
            principal_cents=decision.approved_amount_cents,
            annual_rate_bps=decision.annual_rate_bps, term_months=application.term_months,
        )
        schedule = generate_amortization_schedule(
            decision.approved_amount_cents, decision.annual_rate_bps, application.term_months
        )
        self._repository.insert_schedule_entries(loan.id, schedule)

        self._ledger.postings.post_loan_disbursement(
            loan_account_id=loan_account.id, deposit_account_id=deposit_account_id,
            amount_cents=decision.approved_amount_cents, idempotency_key=f"loan_disbursement_{loan.id}",
        )
        self._repository.update_status(loan.id, LoanStatus.DISBURSED)
        logger.info(
            "loan originated and disbursed",
            extra={"loan_id": loan.id, "customer_id": application.customer_id,
                   "principal_cents": decision.approved_amount_cents},
        )
        return loan

    def make_repayment(
        self,
        loan_id: int,
        deposit_account_id: int,
        payment_cents: int,
        scheduled_interest_cents: int,
        outstanding_late_fee_cents: int,
        days_late: int,
    ) -> None:
        loan = self._repository.get_by_id(loan_id)
        if loan is None or not loan.is_active():
            raise ValueError(f"Loan {loan_id} is not active")

        late_fee = calculate_late_fee(days_late)
        total_fee_due = outstanding_late_fee_cents + late_fee
        allocation = allocate_payment(payment_cents, scheduled_interest_cents, total_fee_due)

        self._ledger.postings.post_loan_repayment(
            loan_account_id=loan.loan_account_id, deposit_account_id=deposit_account_id,
            principal_cents=allocation.principal_cents, interest_cents=allocation.interest_cents,
            idempotency_key=f"loan_repayment_{loan_id}_{payment_cents}_{days_late}",
        )
        self._repository.apply_principal_payment(loan_id, allocation.principal_cents)

        new_outstanding = loan.outstanding_principal_cents - allocation.principal_cents
        if new_outstanding <= 0:
            self._repository.update_status(loan_id, LoanStatus.PAID_OFF)
            logger.info("loan paid off", extra={"loan_id": loan_id})

        logger.info(
            "loan repayment applied",
            extra={"loan_id": loan_id, "principal_cents": allocation.principal_cents,
                   "interest_cents": allocation.interest_cents, "fee_cents": allocation.fee_cents},
        )

    def get_loan(self, loan_id: int) -> Loan | None:
        return self._repository.get_by_id(loan_id)

    def quote_early_payoff(self, loan_id: int, as_of_month: int) -> int:
        """The amount a customer would need to pay today to close out
        their loan entirely as of `as_of_month`, instead of continuing to
        make scheduled payments through the full remaining term -- this
        product carries no prepayment penalty, so paying off early always
        saves whatever interest hadn't accrued yet."""
        schedule = self._repository.get_schedule(loan_id)
        remaining_scheduled_total_cents = sum(e.payment_cents for e in schedule[as_of_month - 1:])
        early_payoff_savings_cents = calculate_early_payoff_amount(schedule, as_of_month)
        return remaining_scheduled_total_cents - early_payoff_savings_cents

    def pay_off_loan_early(self, loan_id: int, deposit_account_id: int, as_of_month: int) -> int:
        """Closes out a loan in a single payment for less than the sum of
        its remaining scheduled payments, crediting the customer for the
        interest they won't end up paying. Returns the amount charged, in
        cents."""
        loan = self._repository.get_by_id(loan_id)
        if loan is None or not loan.is_active():
            raise ValueError(f"Loan {loan_id} is not active")

        amount_due_cents = self.quote_early_payoff(loan_id, as_of_month)

        self._ledger.postings.post_loan_repayment(
            loan_account_id=loan.loan_account_id, deposit_account_id=deposit_account_id,
            principal_cents=amount_due_cents, interest_cents=0,
            idempotency_key=f"loan_early_payoff_{loan_id}_{as_of_month}",
        )
        self._repository.apply_principal_payment(loan_id, loan.outstanding_principal_cents)
        self._repository.update_status(loan_id, LoanStatus.PAID_OFF)
        logger.info(
            "loan paid off early",
            extra={"loan_id": loan_id, "as_of_month": as_of_month, "amount_due_cents": amount_due_cents},
        )
        return amount_due_cents
