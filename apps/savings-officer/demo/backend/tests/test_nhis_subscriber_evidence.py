"""Subscriber review, independent of a failed payment amount check."""
from datetime import date
import json

import pytest

from demo.backend import models
from demo.backend.api.common import document_fact
from demo.backend.api.officer import _document_view
from demo.backend.review_reasons import annotate_findings, project_reasons
from demo.backend.rules.doc_check import check_document
from demo.backend.rules.doc_types import DocType
from demo.backend.rules.facts import build_facts
from demo.backend.rules.identity import Identity
from demo.backend.tests.test_nhis_qualification import converted, checked
from demo.backend.tests.test_p2_nhis_uploads import image_pdf, use_own_words
from demo.backend.tests.test_payment_failure_certainty import convert, payment, requirement
from demo.backend.tests.test_portal_uploads import assert_upload_status, client, new_app, upload
from demo.backend.upload_assessment import assess_nhis_identity
from engine_v2.extractors.payment_completeness import FIELD
from engine_v2.tests import p2_payment_samples as sample


def missing_zero():
    cells, size = sample.payment()
    return [c for c in cells if not (c[0] < 500 and c[4] == "0" and c[1] == 962)], size


@pytest.mark.parametrize("weak", [None, sample.NAME, "1990.01.01."])
def test_amount_failure_in_upload_and_paired_recheck(client, tmp_path, monkeypatch, weak):
    cells, size = missing_zero()
    cells = [(*c[:5], .849) if c[4] == weak else c for c in cells]
    use_own_words(monkeypatch, cells, size)
    path = image_pdf(tmp_path / "FAKE-amount.pdf", size)
    aid = new_app(client, name=sample.NAME, birth=sample.BIRTH)
    public, raw = upload(client, aid, path, "nhis_payment")
    assert_upload_status(public, "NEEDS_REVIEW")
    assert public["findings"] == [] and "subscriber_confidence" not in str(public)
    assert raw["confidence"] == .4
    assert "monthly_amounts_numeric" in raw["fields"]["판독검증실패"]
    with models.get_session() as session:
        row = session.get(models.Document, public["document_id"])
        view = _document_view(row, {})
        identity = Identity(sample.NAME, date.fromisoformat(sample.BIRTH))
        [(_, result)] = assess_nhis_identity(identity, [requirement()], [row])
        assert result.status == "NEEDS_REVIEW"
        assert build_facts({}, [document_fact(row)], requirement().premium_months).monthly_premium is None
    reasons = project_reasons([{"stage": "stage1_document", "code": "LOW_OCR_CONFIDENCE",
                                "doc_type": str(DocType.NHIS_PAYMENT)}], [view])
    for items in (view["finding_views"], reasons):
        codes = [item["code"] for item in items]
        assert "NHIS_SUBSCRIBER_IDENTITY_REVIEW" not in codes
        assert ("NHIS_SUBSCRIBER_UNVERIFIED" in codes) == bool(weak)
        assert any(item["title"] == "건강보험료 금액 검증 보류" for item in items)
        assert all(item["category"] != "conflict" for item in items)
    assert ("NHIS_SUBSCRIBER_UNVERIFIED" in result.codes) == bool(weak)


@pytest.mark.parametrize("case", ["legacy", "missing_origin", "invisible", "multi", "missing_birth",
                                  "mismatch", "bad_date", "name", "extra_check", "weak", "boolean",
                                  "threshold", "invalid", "no_box", "wrong_engine", "low_type"])
def test_payment_identity_exception_requires_both_source_fields_and_safe_origin(case):
    ocr = convert(payment(missing_zero()[0]))
    ocr.engine, ocr.fallback_reason = "own", "PDF_RASTER_ONLY"
    proof = json.loads(ocr.fields[FIELD])
    ocr.fields["판독검증실패"] = "monthly_amounts_numeric, monthly_total_matches, paid_total_matches"
    if case == "legacy":
        del proof["subscriber_confidence"]
    elif case == "missing_origin":
        ocr.fallback_reason = ""
    elif case == "invisible":
        ocr.fallback_reason += " / TEXT_NOT_SHOWN:1"
    elif case == "multi":
        ocr.page_count = 2
    elif case == "missing_birth":
        del ocr.fields["생년월일"]
    elif case == "mismatch":
        ocr.fields["생년월일"] = "1999-01-01"
    elif case == "bad_date":
        ocr.fields["생년월일"] = "?"
    elif case == "name":
        ocr.fields["성명"] = "가상타인"
    elif case == "extra_check":
        ocr.fields["판독검증실패"] += ", page_names_match"
    elif case == "no_box":
        del ocr.bboxes["성명"]
    elif case == "wrong_engine":
        ocr.engine = "pdftext"
    elif case == "low_type":
        ocr.classification_confidence = .7
    else:
        proof["subscriber_confidence"] = {"threshold": .85, "weak": .849, "invalid": 1.1, "boolean": True}[case]
    ocr.fields[FIELD] = json.dumps(proof)
    identity = Identity(sample.NAME, date.fromisoformat(sample.BIRTH))
    result = check_document(requirement(), ocr, identity=identity)
    assert result.status == "NEEDS_REVIEW" and "LOW_OCR_CONFIDENCE" in result.codes
    assert "NHIS_DEPENDENT_INSURED_PERSON" not in result.codes
    assert ("NHIS_SUBSCRIBER_IDENTITY_REVIEW" in result.codes) == (case in {"mismatch", "name"})
    assert ("NHIS_SUBSCRIBER_UNVERIFIED" in result.codes) == (case not in {"mismatch", "name", "threshold"})


@pytest.mark.parametrize("field,value", [("성명", "가상별인"), ("생년월일", "1999-12-01")])
def test_verified_pair_conflict_is_specific_and_never_an_automatic_failure(field, value):
    qualification = converted()
    subscriber = {k: qualification.fields[k] for k in ("성명", "생년월일")}
    subscriber[field] = value
    result = checked(qualification, Identity("가짜가족", date(2001, 1, 1)), [
        (str(DocType.NHIS_QUALIFICATION), qualification.fields),
        (str(DocType.NHIS_PAYMENT), subscriber),
    ])
    assert result.status == "NEEDS_REVIEW" and result.codes == ["NHIS_SUBSCRIBER_CONFLICT"]
    [view] = annotate_findings([result.findings[0].as_dict()], qualification.fields)
    assert view["category"] == "conflict" and "불일치" in view["title"]
    assert field in view["detail"] and value not in str(view)


def test_bad_birth_value_is_not_a_conflict():
    qualification = converted()
    payment_fields = {"성명": qualification.fields["성명"], "생년월일": "?"}
    result = checked(qualification, Identity("가짜가족", date(2001, 1, 1)), [
        (str(DocType.NHIS_QUALIFICATION), qualification.fields),
        (str(DocType.NHIS_PAYMENT), payment_fields),
    ])
    assert result.status == "NEEDS_REVIEW" and result.codes == ["NHIS_SUBSCRIBER_UNVERIFIED"]


def test_legacy_table_with_wrong_sum_keeps_income_on_hold_without_identity_warning():
    from engine_v2.pipeline.preprocess import PageSource
    from engine_v2.tests.test_payment_amount_column import table

    pages = table("stacked4")
    page, read = pages[0]
    page.source, read.engine = PageSource.RENDER, "own"
    next(word for word in read.words if word.text == "110,000").text = "101,000"
    ocr = convert(pages)
    ocr.engine, ocr.fallback_reason = "own", "PDF_RASTER_ONLY"
    assert ocr.fields["판독검증실패"] == "monthly_total_matches"
    result = check_document(requirement(), ocr, identity=Identity("가상시험", date(1999, 1, 1)))
    assert result.status == "NEEDS_REVIEW" and "LOW_OCR_CONFIDENCE" in result.codes
    assert not any(code.startswith("NHIS_SUBSCRIBER") for code in result.codes)


@pytest.mark.parametrize("raw", ["", "1999-01-01?", None])
def test_matching_name_cannot_clear_missing_or_malformed_birth(raw):
    from demo.backend.rules.identity import nhis_subscriber_assessment
    fields = {"성명": "가상시험", "생년월일": raw}
    result = nhis_subscriber_assessment(
        Identity("가상시험", date(1999, 1, 1)), str(DocType.NHIS_PAYMENT), fields, [])
    assert result[:2] == ("NHIS_SUBSCRIBER_UNVERIFIED", "NEEDS_REVIEW")
