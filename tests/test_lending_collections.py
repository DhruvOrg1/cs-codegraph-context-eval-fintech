from neobank.lending.collections import (
    DelinquencyBucket,
    assess_delinquency,
    bucket_for_days_past_due,
    rank_collections_queue,
)


def test_current_loan_has_no_delinquency():
    assert bucket_for_days_past_due(0) == DelinquencyBucket.CURRENT


def test_bucket_progression():
    assert bucket_for_days_past_due(15) == DelinquencyBucket.DAYS_1_29
    assert bucket_for_days_past_due(45) == DelinquencyBucket.DAYS_30_59
    assert bucket_for_days_past_due(75) == DelinquencyBucket.DAYS_60_89
    assert bucket_for_days_past_due(120) == DelinquencyBucket.DAYS_90_179
    assert bucket_for_days_past_due(200) == DelinquencyBucket.CHARGE_OFF_ELIGIBLE


def test_current_loan_not_in_collections_queue():
    assessment = assess_delinquency(loan_id=1, days_past_due=0, outstanding_principal_cents=100_000)
    assert assessment.should_enter_collections_queue is False
    assert assessment.priority_score == 0


def test_loan_past_queue_threshold_enters_queue():
    assessment = assess_delinquency(loan_id=1, days_past_due=45, outstanding_principal_cents=100_000)
    assert assessment.should_enter_collections_queue is True
    assert assessment.priority_score > 0


def test_charge_off_eligible_flag():
    assessment = assess_delinquency(loan_id=1, days_past_due=200, outstanding_principal_cents=50_000)
    assert assessment.is_charge_off_eligible is True


def test_collections_queue_ranks_by_priority_descending():
    assessments = [
        assess_delinquency(loan_id=1, days_past_due=35, outstanding_principal_cents=10_000),
        assess_delinquency(loan_id=2, days_past_due=100, outstanding_principal_cents=500_000),
        assess_delinquency(loan_id=3, days_past_due=5, outstanding_principal_cents=1_000_000),  # not queued
    ]
    ranked = rank_collections_queue(assessments)
    assert len(ranked) == 2
    assert ranked[0].loan_id == 2  # higher balance and more days past due
