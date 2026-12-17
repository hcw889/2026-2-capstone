"""11-19 T3 (held): the legacy 합계 row is read from the 건강보험료 column of the monthly values.

Before, a 고지금액 group header put the 합계 pick at the group centre (장기요양 or 0원 column) while the
months came from the 건강 sub-column, so 합계 대조 failed and the document went to review. Synthetic only.
"""
import pytest

from engine_v2.extractors import nhis_payment
from engine_v2.tests import test_payment_amount_column as synth


def _checks(pages):
    return {v.name: v.passed for v in nhis_payment.extract(pages).validations}


@pytest.mark.parametrize('zero', [False, True])
@pytest.mark.parametrize('layout, align', [
    ('normal', 'right'), ('short4', 'right'), ('short4', 'center'), ('missing_under', 'right'),
    ('missing_under', 'center'), ('sum_column', 'right'), ('sum_column', 'center'), ('fused4', 'right')])
def test_grouped_total_row_agrees_with_the_health_months(layout, align, zero):
    pages = synth.table(layout, align=align, zero=zero)
    (monthly, _, _, totals, *_), _ = nhis_payment._extract_monthly_detail(pages)
    assert [monthly[(2025, m)][0] for m in (10, 11, 12)] == [synth.HEALTH[m] for m in (10, 11, 12)]
    assert totals == [sum(synth.HEALTH[m] for m in (10, 11, 12))]
    assert _checks(pages)['monthly_total_matches']


def test_single_column_total_is_unchanged():
    pages = synth.table('normal', simple=True)
    (_, _, _, totals, *_), _ = nhis_payment._extract_monthly_detail(pages)
    assert totals == [sum(synth.HEALTH[m] for m in (10, 11, 12))] and _checks(pages)['monthly_total_matches']


def test_unlocated_health_column_reads_no_total_and_no_months():
    pages = synth.table('misread')
    (monthly, _, _, totals, *_), _ = nhis_payment._extract_monthly_detail(pages)
    assert not monthly and not totals
    assert nhis_payment.has_failed_payment_validation(
        {'판독검증실패': ', '.join(n for n, ok in _checks(pages).items() if not ok)})


@pytest.mark.parametrize("alignment", ["right", "center"])
def test_grouped_paid_health_and_totals_are_not_care(alignment):
    pages = synth.table("stacked4", align=alignment, paid_health=63000)
    parsed = nhis_payment._extract_monthly(pages)
    assert parsed[5] == [189000]
    assert [v[0] for v in parsed[4].values()] == [63000] * 3
    next(w for w in pages[0][1].words if w.text == "189,000").text = "189,001"
    assert not _checks(pages)["paid_total_matches"]


def test_empty_billed_health_does_not_take_zero_from_next_column():
    pages = synth.table("stacked4", zero=True, paid_health=55000)
    words = pages[0][1].words
    words.remove(next(w for w in words if w.text == "110,000"))
    parsed = nhis_payment._extract_monthly(pages)
    assert (2025, 10) not in parsed[0]
    assert parsed[1][2025, 10][0] == 0
    assert not _checks(pages)["monthly_amounts_numeric"]


@pytest.mark.parametrize("delta", [0, 1])
def test_grand_total_compares_all_paid_columns(delta):
    pages = synth.table("stacked4", zero=True, paid_health=55000)
    words = pages[0][1].words
    y = next(w.bbox_px[1] for w in words if w.text == "합계") + 64
    words.extend([synth._word("납부총액", 150, y), synth._word(f"{165000 + delta:,}", 800, y)])
    failed = ", ".join(k for k, v in _checks(pages).items() if not v)
    assert nhis_payment.has_failed_payment_validation({"판독검증실패": failed}) == bool(delta)
