"""Unverified OCR assists original review but never establishes downstream facts."""
from copy import deepcopy
from datetime import date
import json

import pytest

from demo.backend.api.common import document_fact
from demo.backend.models import Document
from demo.backend.officer_summary import summary_payload
from demo.backend.rules.doc_types import DocType
from demo.backend.rules.facts import build_facts
from demo.backend.rules.household import qualification_members
from demo.backend.rules.identity import Identity
from demo.backend.rules.required_docs import DocRequirement
from demo.backend.upload_assessment import assess_nhis_identity
from demo.backend.tests.test_nhis_qualification import converted

UNCERTAINTIES = [(.99, "PDF_TEXT_UNVERIFIED"), (.4, "TEXT_NOT_SHOWN:1"), (.4, "TEXT_SHOWN_UNCHECKED:PAGE_LIMIT"),
                 (.6, ""), (.99, "TEXT_NOT_SHOWN:1"), (.99, "TEXT_SHOWN_UNCHECKED:ERROR")]


def stored(kind, fields, confidence, reason, *, document_id=1, slot="resident_abstract"):
    return Document(id=document_id, application_id=1, slot_key=slot,
                    doc_type=str(kind), expected_doc_type=str(kind), file_path="FAKE-synthetic.pdf",
                    file_format="pdf", stage1_status="NEEDS_REVIEW",
                    ocr_json={"fields": fields, "confidence": confidence, "fallback_reason": reason,
                              "image_quality": .99, "tier": "pdftext", "issue_date": "2026-03-03"})


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
def test_unverified_dates_cannot_be_saved_as_scoring_facts(confidence, reason):
    fields = {"전입일": "2010-01-01", "주소이력건수": "2"}
    resident = stored(DocType.RESIDENT_ABSTRACT, fields, confidence, reason)
    work = stored(DocType.LABOR_CONTRACT, {"취업일": "2012-01-01"}, confidence, reason,
                  document_id=2, slot="work_proof")
    facts = build_facts({}, [document_fact(resident), document_fact(work)])
    assert facts.transfer_in_date is None
    assert facts.employment_date is None
    # The original extraction remains available for original review and audit.
    assert document_fact(resident)["fields"] == fields
    assert resident.ocr_json["fields"] == fields


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
def test_summary_and_follow_up_evidence_do_not_assert_unverified_identity_or_dates(confidence, reason):
    fields = {"성명": "합성다름", "생년월일": "1998-02-03", "전입일": "2010-01-01", "발급일": "2026-03-03"}
    doc = {"slot_key": "resident_abstract", "label": "초본", "status": "NEEDS_REVIEW",
           "ocr_confidence": confidence, "ocr_fallback_reason": reason, "extracted": deepcopy(fields)}
    result = summary_payload({"documents": [doc]}, {"name": "합성신청", "birth": "1997-01-01", "transferIn": "2020-01-01"})
    assert result["documents"][0]["facts"] == {}
    assert result["documents"][0]["facts_status"] == "UNVERIFIED_OCR"
    assert result["observations"] == []
    assert not any(item["code"].startswith("OBS_") for item in result["evidence_codes"])
    assert doc["extracted"] == fields


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
def test_unverified_members_do_not_link_different_applications(confidence, reason):
    members = [{"성명": "합성가족", "생년월일": "1997-01-01"}]
    row = stored(DocType.NHIS_QUALIFICATION, {"가구원목록": json.dumps(members, ensure_ascii=False)}, confidence, reason)
    assert qualification_members([document_fact(row)]) is None
    assert row.ocr_json["fields"]["가구원목록"]


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
@pytest.mark.parametrize("verified_payment", [False, True])
def test_uncertain_qualification_cannot_confirm_another_payment_subscriber(confidence, reason, verified_payment):
    qualification_ocr = converted()
    qualification = stored(DocType.NHIS_QUALIFICATION, qualification_ocr.fields,
                           confidence, reason, slot="nhis_qualification")
    qualification.ocr_json["tier"] = "localocr"
    qualification.ocr_json["classification_confidence"] = .99
    subscriber = qualification_ocr.fields["성명"]
    payment_fields = {"성명": subscriber, "생년월일": "1990-01-01", "발급일": "2026-03-03"}
    payment = stored(DocType.NHIS_PAYMENT, payment_fields, .99, "", document_id=2, slot="nhis_payment")
    if verified_payment:
        payment.ocr_json.update(tier="localocr", engine="own", fallback_reason="PDF_RASTER_ONLY")
    requirements = [DocRequirement("nhis_qualification", DocType.NHIS_QUALIFICATION, "가상 자격확인서"),
                    DocRequirement("nhis_payment", DocType.NHIS_PAYMENT, "가상 납부확인서")]
    assessments = assess_nhis_identity(Identity("가짜가족", date(2001, 1, 1)), requirements, [qualification, payment])
    result = next(result for row, result in assessments if row.id == payment.id)
    assert result.status == "NEEDS_REVIEW"
    assert "NHIS_DEPENDENT_INSURED_PERSON" not in result.codes
    expected = "NHIS_SUBSCRIBER_IDENTITY_REVIEW" if verified_payment else "NHIS_SUBSCRIBER_UNVERIFIED"
    assert expected in result.codes
    assert "NHIS_SUBSCRIBER_CONFLICT" not in result.codes


def test_normal_high_confidence_review_preserves_scoring_and_summary_contracts():
    row = stored(DocType.RESIDENT_ABSTRACT, {"성명": "합성신청", "생년월일": "1997-01-01", "전입일": "2010-01-01"}, .99, "")
    assert build_facts({}, [document_fact(row)]).transfer_in_date == date(2010, 1, 1)
    projected = {"slot_key": "resident_abstract", "ocr_confidence": .99, "extracted": row.ocr_json["fields"]}
    result = summary_payload({"documents": [projected]}, {"name": "합성신청", "birth": "1997-01-01"})
    assert result["documents"][0]["facts"]["성명 대조"] == "신청자와 일치"
    assert result["documents"][0]["facts"]["전입일"] == "2010-01-01"


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
def test_unverified_document_does_not_claim_form_input_was_document_verified(confidence, reason):
    row = stored(DocType.RESIDENT_ABSTRACT, {"전입일": "2010-01-01", "생년월일": "1997-01-01"}, confidence, reason)
    work = stored(DocType.LABOR_CONTRACT, {"취업일": "2012-01-01"}, confidence, reason, document_id=2, slot="work_proof")
    facts = build_facts({"birth": "1997-01-01", "employedAt": "2025-01-01", "transferIn": "2024-01-01"},
                        [document_fact(row), document_fact(work)])
    assert facts.transfer_in_date == date(2024, 1, 1)
    assert facts.employment_date == date(2025, 1, 1)
    for key in ("residence", "work", "age"):
        assert facts.source(key).document_id is None
        assert facts.source(key).bbox is None
        assert "신청서 입력값" in facts.source(key).origin
        assert "담당자 원본 확인 필요" in facts.source(key).origin


@pytest.mark.parametrize("confidence,reason", UNCERTAINTIES)
def test_low_confidence_own_nhis_cannot_claim_confirmed_dependent_relationship(confidence, reason):
    from demo.backend.rules.doc_check import check_document
    ocr = converted()
    ocr.confidence, ocr.fallback_reason = confidence, reason
    related = [(str(DocType.NHIS_QUALIFICATION), ocr.fields),
               (str(DocType.NHIS_PAYMENT), {"성명": ocr.fields["성명"], "생년월일": "1990-01-01"})]
    req = DocRequirement("nhis_qualification", DocType.NHIS_QUALIFICATION, "가상 자격확인서")
    result = check_document(req, ocr, identity=Identity("가짜가족", date(2001, 1, 1)), related_nhis_docs=related)
    assert "NHIS_DEPENDENT_INSURED_PERSON" not in result.codes
    assert "NHIS_SUBSCRIBER_UNVERIFIED" in result.codes
    assert "NHIS_SUBSCRIBER_CONFLICT" not in result.codes


@pytest.mark.parametrize("confidence", [None, True, False, float("nan"), float("inf"), "unreadable"])
def test_invalid_confidence_does_not_establish_scoring_dates(confidence):
    row = stored(DocType.RESIDENT_ABSTRACT, {"전입일": "2010-01-01"}, confidence, "")
    assert build_facts({}, [document_fact(row)]).transfer_in_date is None


def test_threshold_and_legacy_minimal_facts_preserve_existing_contract():
    fields = {"전입일": "2010-01-01"}
    row = stored(DocType.RESIDENT_ABSTRACT, fields, .85, "")
    assert build_facts({}, [document_fact(row)]).transfer_in_date == date(2010, 1, 1)
    assert build_facts({}, [{"doc_type": str(DocType.RESIDENT_ABSTRACT), "fields": fields}]).transfer_in_date == date(2010, 1, 1)


def test_new_review_snapshot_never_persists_unverified_date_facts(tmp_path, monkeypatch):
    from sqlmodel import create_engine, select
    from demo.backend import models
    from demo.backend.api.review import _run_review
    from demo.backend.engine_adapter import apply_runtime_overrides
    from demo.backend.tests.test_income_review import make_application
    engine = create_engine(f"sqlite:///{tmp_path / 'FAKE-uncertain-review.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(models, "engine", engine)
    models.init_db()
    apply_runtime_overrides()
    try:
        app = make_application(premium=1)
        with models.get_session() as session:
            original = session.exec(select(models.Document).where(models.Document.application_id == app.id,
                                        models.Document.doc_type == str(DocType.RESIDENT_ABSTRACT))).one()
            original.ocr_json = {**original.ocr_json, "confidence": .4, "fallback_reason": "TEXT_NOT_SHOWN:1"}
            original_id = original.id
            original.stage1_status = "NEEDS_REVIEW"
            session.add(original)
            session.commit()
        review = _run_review(app)
        with models.get_session() as session:
            session.add(review)
            session.commit()
            saved = session.exec(select(models.Review).where(models.Review.application_id == app.id)).one()
            residence = next(item for item in saved.score_json["items"] if item["key"] == "residence")
            assert residence["incomplete"]
            assert residence["source_document_id"] is None
            assert "2020-01-01" not in residence["basis"]
            original = session.get(models.Document, original_id)
            assert original.ocr_json["fields"]["전입일"] == "2020-01-01"
    finally:
        engine.dispose()


@pytest.mark.parametrize("source_kind", ["source_document_id", "source_slot_key"])
def test_summary_does_not_reassert_old_unverified_saved_scores(source_kind):
    doc = {"document_id": 1, "slot_key": "resident_abstract", "ocr_confidence": .4,
           "ocr_fallback_reason": "TEXT_NOT_SHOWN:1", "extracted": {"전입일": "2010-01-01"}}
    score = {"total": 99, "items": [{"key": "residence", "score": 25, "basis": "2010-01-01 문서 전입일", "incomplete": False,
                                    source_kind: 1 if source_kind == "source_document_id" else "resident_abstract"}],
             "tiebreak": [-99, 120, -5000, -1000, -700000]}
    detail = {"documents": [doc], "score_sheet": deepcopy(score)}
    result = summary_payload(detail)
    projected = result["score_sheet"]
    assert projected["total"] is None and projected["incomplete"]
    assert projected["items"][0]["score"] is None
    assert "2010-01-01" not in projected["items"][0]["basis"]
    assert "residence_days" not in projected["tiebreak"]
    assert detail["score_sheet"] == score


def test_officer_projection_marks_old_score_basis_without_rewriting_snapshot():
    from demo.backend.rules.ocr_trust import project_score_uncertainty
    doc = {"document_id": 1, "slot_key": "resident_abstract", "ocr_confidence": .4}
    score = {"total": 90, "items": [{"key": "residence", "score": 25, "basis": "2010-01-01 문서 전입일",
                                     "source_document_id": 1}]}
    before = deepcopy(score)
    projected = project_score_uncertainty(score, [doc])
    assert projected["total"] == 90
    assert projected["items"][0]["score"] == 25
    assert projected["items"][0]["unverified_ocr_source"]
    assert projected["items"][0]["basis"].startswith("미확인 보조값 기반 심사 기록")
    assert score == before
    assert project_score_uncertainty(score, [{**doc, "ocr_confidence": .99}]) == before


def test_historical_income_source_includes_unverified_qualification_dependency():
    from demo.backend.rules.ocr_trust import project_score_uncertainty
    docs = [{"document_id": 1, "slot_key": "nhis_qualification", "detected_doc_type": str(DocType.NHIS_QUALIFICATION),
             "ocr_confidence": .4, "ocr_fallback_reason": "TEXT_NOT_SHOWN:1"},
            {"document_id": 2, "slot_key": "nhis_payment", "detected_doc_type": str(DocType.NHIS_PAYMENT), "ocr_confidence": .99}]
    score = {"income_status": "MET", "total": 88,
             "items": [{"key": "income", "score": 37, "basis": "가구원 3명, 소득 120%", "source_document_id": 2}]}
    projected = project_score_uncertainty(score, docs)
    assert projected["items"][0].get("unverified_ocr_source") is True
    assert projected["items"][0]["basis"].startswith("미확인 보조값 기반 심사 기록")
    assert project_score_uncertainty(projected, docs) == projected
    assert project_score_uncertainty(score, [{**docs[0], "ocr_confidence": .99, "ocr_fallback_reason": ""}, docs[1]]) == score
    assert score["income_status"] == "MET" and score["items"][0]["basis"] == "가구원 3명, 소득 120%"


@pytest.mark.parametrize("stored_status", ["MET", "OVER_LIMIT"])
def test_summary_qualification_dependency_cannot_reassert_old_income_eligibility(stored_status):
    docs = [{"document_id": 1, "slot_key": "nhis_qualification", "detected_doc_type": str(DocType.NHIS_QUALIFICATION),
             "ocr_confidence": .4, "ocr_fallback_reason": "TEXT_NOT_SHOWN:1"},
            {"document_id": 2, "slot_key": "nhis_payment", "detected_doc_type": str(DocType.NHIS_PAYMENT), "ocr_confidence": .99}]
    score = {"income_status": stored_status, "income_percent": 120, "total": 88,
             "items": [{"key": "income", "score": 37, "basis": "가구원 3명, 소득 120%", "source_document_id": 2}],
             "tiebreak": [-88, 120, -1000, -1000, -700000]}
    old_basis = "가구원 3명, 소득 120% → 충족" if stored_status == "MET" else "소득 140% 초과 확정"
    detail = {"documents": docs, "score_sheet": deepcopy(score),
              "eligibility": [{"key": "income", "label": "소득", "ok": stored_status == "MET", "basis": old_basis}]}
    result = summary_payload(detail)
    assert result["score_sheet"]["income_status"] == "UNDETERMINED"
    assert result["score_sheet"]["income_percent"] is None and result["score_sheet"]["total"] is None
    assert "income_percent" not in result["score_sheet"]["tiebreak"]
    eligibility = result["eligibility"][0]
    assert eligibility["ok"] is None and eligibility["unverified_ocr_source"]
    assert old_basis not in eligibility["basis"] and "원본" in eligibility["basis"]
    assert not any(item["code"] == "ELIGIBILITY_INCOME" for item in result["evidence_codes"])
    assert detail["score_sheet"] == score
