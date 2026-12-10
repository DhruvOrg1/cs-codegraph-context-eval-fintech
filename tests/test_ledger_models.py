from neobank.ledger.models import Entry, Posting, PostingDirection, TransactionType


def test_posting_signed_amount_credit_is_positive():
    posting = Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.CREDIT, amount_cents=500)
    assert posting.signed_amount_cents() == 500


def test_posting_signed_amount_debit_is_negative():
    posting = Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.DEBIT, amount_cents=500)
    assert posting.signed_amount_cents() == -500


def test_entry_is_balanced_when_debits_equal_credits():
    entry = Entry(
        id=1, transaction_type=TransactionType.TRANSFER, idempotency_key="k1", description="",
        postings=[
            Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.DEBIT, amount_cents=100),
            Posting(id=2, entry_id=1, account_id=2, direction=PostingDirection.CREDIT, amount_cents=100),
        ],
    )
    assert entry.is_balanced() is True


def test_entry_is_not_balanced_when_mismatched():
    entry = Entry(
        id=1, transaction_type=TransactionType.TRANSFER, idempotency_key="k1", description="",
        postings=[
            Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.DEBIT, amount_cents=100),
            Posting(id=2, entry_id=1, account_id=2, direction=PostingDirection.CREDIT, amount_cents=90),
        ],
    )
    assert entry.is_balanced() is False


def test_entry_total_debits_and_credits():
    entry = Entry(
        id=1, transaction_type=TransactionType.TRANSFER, idempotency_key="k1", description="",
        postings=[
            Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.DEBIT, amount_cents=100),
            Posting(id=2, entry_id=1, account_id=2, direction=PostingDirection.CREDIT, amount_cents=100),
        ],
    )
    assert entry.total_debits_cents() == 100
    assert entry.total_credits_cents() == 100


def test_postings_for_account_filters_correctly():
    entry = Entry(
        id=1, transaction_type=TransactionType.TRANSFER, idempotency_key="k1", description="",
        postings=[
            Posting(id=1, entry_id=1, account_id=1, direction=PostingDirection.DEBIT, amount_cents=100),
            Posting(id=2, entry_id=1, account_id=2, direction=PostingDirection.CREDIT, amount_cents=100),
        ],
    )
    assert len(entry.postings_for_account(1)) == 1
    assert entry.postings_for_account(1)[0].account_id == 1
