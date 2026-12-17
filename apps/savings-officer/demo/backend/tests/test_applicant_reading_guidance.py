"""Applicants see only UPLOADED/REUPLOAD_REQUIRED; officer-review needs and read values stay private."""
from copy import deepcopy

import pytest
from sqlmodel import select

from demo.backend import models
from demo.backend.api.common import document_dict
from demo.backend.tests.security_support import claim_synthetic_application
from demo.backend.tests.test_eligibility_blockers import ready
from demo.backend.tests.test_income_review import make_application
from demo.backend.tests.test_portal_uploads import client


def finding(code, severity="NEEDS_REVIEW"):
    return {"code": code, "severity": severity, "message": "PRIVATE 999999 score",
            "detail": "/private/storage/internal.pdf", "how_to_fix": "PRIVATE threshold"}


HIDDEN_KEYS = {"review_notices", "extracted", "detected_doc_type"}


@pytest.mark.parametrize("code", [
    "RESIDENT_APPLICANT_UNREADABLE", "IDENTITY_UNCERTAIN", "NHIS_SUBSCRIBER_IDENTITY_REVIEW",
    "NHIS_SUBSCRIBER_CONFLICT", "NHIS_SUBSCRIBER_UNVERIFIED",
    "REQUIRED_FIELD_UNREADABLE", "DECLARED_DATE_UNCERTAIN", "LOW_OCR_CONFIDENCE", "PDF_TEXT_UNVERIFIED",
    "RESIDENT_ABSTRACT_MANUAL_REVIEW", "UNKNOWN_DOCUMENT_TYPE", "WRONG_DOCUMENT_TYPE", "MISSING_BILLING_MONTHS",
])
def test_uncertain_reading_is_indistinguishable_from_a_clean_upload(code):
    """담당자 확인이 필요한 서류와 문제없이 읽은 서류의 신청자 응답이 같다. 저장 근거는 그대로다."""
    def shown(findings, status):
        doc = models.Document(application_id=1, slot_key="work_proof", file_path="FAKE.pdf", file_format="pdf",
                              doc_type="주민등록초본", stage1_status=status, findings_json=findings,
                              uploaded_at=models.datetime(2026, 3, 3, 9, 0, 0),
                              ocr_json={"fields": {"성명": "합성신청자", "발급일": "2026-03-03"}})
        public = document_dict(doc)
        assert doc.findings_json == original and doc.stage1_status == status
        public.pop("document_version"), public.pop("file_url")
        return public

    original = [finding(code), finding("OVER_LIMIT", "FAIL")]
    review = shown(deepcopy(original), "NEEDS_REVIEW")
    original = []
    clean = shown([], "PASS")
    assert review == clean
    assert review["status"] == "UPLOADED" and review["findings"] == []
    assert not HIDDEN_KEYS & set(review)
    assert not any(value in str(review) for value in ["PRIVATE", "999999", "threshold", "/private/storage", "합성신청자", "담당자"])


def test_declared_date_failure_is_actionable_and_blocks_current_direct_submit(client):
    app = ready(make_application(premium=1))
    claim_synthetic_application(client, app.id)
    assert client.get(f"/api/applications/{app.id}/final-check").json()["can_submit"]
    with models.get_session() as session:
        doc = session.exec(select(models.Document).where(models.Document.application_id == app.id,
                            models.Document.slot_key == "nhis_qualification")).one()
        doc.stage1_status = "FAIL"
        doc.findings_json = [{**finding("DECLARED_DATE_MISMATCH", "FAIL"),
                              "message": "입력한 발급일을 확인해 주세요.", "how_to_fix": "서류 발급일과 입력일을 맞춰 다시 올려 주세요."},
                             finding("LOW_OCR_CONFIDENCE")]
        session.add(doc)
        session.commit()
        document_id = doc.id
        original = deepcopy(doc.findings_json)
    listing = client.get(f"/api/applications/{app.id}/documents").json()
    prepared = client.get(f"/api/applications/{app.id}/final-check").json()
    public = next(d for d in listing if d["document_id"] == document_id)
    final_doc = next(d for d in prepared["documents"] if d["document_id"] == document_id)
    assert public == final_doc
    assert public["status"] == "REUPLOAD_REQUIRED"
    assert not HIDDEN_KEYS & set(public)
    assert [f["code"] for f in public["findings"]] == ["DECLARED_DATE_MISMATCH"]
    assert "detail" not in public["findings"][0]
    assert not prepared["can_submit"]
    assert any(b["target"] == "nhis_qualification" for b in prepared["blockers"])
    assert client.post(f"/api/applications/{app.id}/submit").status_code == 400
    with models.get_session() as session:
        assert session.get(models.Document, document_id).findings_json == original
        assert session.get(models.Document, document_id).stage1_status == "FAIL"
        assert session.get(models.Application, app.id).status == models.STATUS_DRAFT


def test_confirmed_missing_field_requires_repair_but_uncertain_reading_does_not():
    source = {"code": "MISSING_REQUIRED_FIELD", "severity": "FAIL",
              "message": "필수 항목이 빠졌습니다.", "how_to_fix": "모든 항목이 있는 원본을 올려 주세요.",
              "detail": "PRIVATE source evidence"}
    doc = models.Document(application_id=1, slot_key="work_proof", file_path="FAKE.pdf",
                          file_format="pdf", stage1_status="FAIL", findings_json=[source])
    shown = document_dict(doc)
    assert shown["status"] == "REUPLOAD_REQUIRED"
    assert shown["findings"] == [{key: source[key] for key in ("code", "severity", "message", "how_to_fix")}]
    assert "detail" not in str(shown)
    assert doc.stage1_status == "FAIL" and doc.findings_json == [source]


@pytest.mark.parametrize("code", ["RESIDENT_APPLICANT_UNREADABLE", "REQUIRED_FIELD_UNREADABLE",
                                  "WRONG_DOCUMENT_TYPE"])
def test_hidden_officer_review_does_not_block_otherwise_ready_application(client, code):
    app = ready(make_application(premium=1))
    claim_synthetic_application(client, app.id)
    with models.get_session() as session:
        doc = session.exec(select(models.Document).where(models.Document.application_id == app.id,
                            models.Document.slot_key == "resident_abstract")).one()
        doc.stage1_status = "NEEDS_REVIEW"
        doc.findings_json = [finding(code)]
        session.add(doc)
        session.commit()
    prepared = client.get(f"/api/applications/{app.id}/final-check").json()
    doc = next(d for d in prepared["documents"] if d["slot_key"] == "resident_abstract")
    assert doc["status"] == "UPLOADED" and not HIDDEN_KEYS & set(doc)
    assert prepared["can_submit"] and prepared["blockers"] == []
    assert client.post(f"/api/applications/{app.id}/submit").status_code == 200
