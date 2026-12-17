"""11-30 D10: an uncorroborated 주민등록초본 is never an automatic PASS (doc_check.RESIDENT_ABSTRACT_AUTO_PASS_HOLD).

Synthetic only. A text-layer 초본 whose drawn page differs from its text layer (another person's 초본 with the applicant's
name in the text layer) passed automatically on both programs' main; the render-OCR cross-check meant to stop it was
broken twice by independent review. Until reading consistency can be verified, every PASS in the 초본 slot becomes
NEEDS_REVIEW with exactly one extra reason, RESIDENT_ABSTRACT_MANUAL_REVIEW. Unchanged: definite FAILs, OCR and field
values, other documents, the scan guard, what the applicant API exposes, and the fixture test double (kept off servers
by FixtureOcr isolation).
"""
import copy
from datetime import date

import pytest

from demo.backend import models
from demo.backend.api import common
from demo.backend.api.review import _run_review
from demo.backend.ocr import read_document
from demo.backend.ocr.base import OcrResult
from demo.backend.review_reasons import annotate_findings, describe
from demo.backend.rules import doc_check
from demo.backend.rules.doc_check import CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW as HOLD, CheckResult, check_document
from demo.backend.rules.doc_types import DocType
from demo.backend.rules.identity import Identity
from demo.backend.rules.programs import PROGRAMS
from demo.backend.rules.required_docs import ApplicantDocInput, WorkCategory, build_checklist, find_slot
from demo.backend.tests.test_p2_resident_uploads import image_pdf, use_own_words
from demo.backend.tests.test_portal_uploads import client, new_app, upload  # noqa: F401 (fixture)
from demo.backend.tests.test_resident_slot_type_gate import TEXT_ABSTRACT, text_pdf
from engine_v2.tests import p2_resident_samples as sample
from engine_v2.tools import common_ocr_parity
from .resident_hold import resident_hold_off  # noqa: F401 (fixture)
from .scan_guard import scan_guard_off  # noqa: F401 (fixture)

IDENTITY = Identity(sample.NAME, date.fromisoformat(sample.BIRTH))


def _stored(response):
    with models.get_session() as session:
        return session.get(models.Document, response["document_id"])


def _codes(response):
    return [finding["code"] for finding in _stored(response).findings_json]


def _text_upload(client, tmp_path, lines=TEXT_ABSTRACT, name="FAKE-resident-text.pdf"):
    path = text_pdf(tmp_path / name, lines)
    return upload(client, new_app(client, name=sample.NAME, birth=sample.BIRTH), path, "resident_abstract")


def _abstract_slots():
    for code, program in PROGRAMS.items():
        checklist = build_checklist(program, ApplicantDocInput(work_category=WorkCategory.EMPLOYEE))
        slot = find_slot(checklist, "resident_abstract")
        if slot is not None:
            yield code, checklist, slot


def test_hold_is_on_and_common_to_both_programs():
    assert doc_check.RESIDENT_ABSTRACT_AUTO_PASS_HOLD is True
    common_blocks = common_ocr_parity.MIXED["demo/backend/rules/doc_check.py"]["include"]
    for name in ("RESIDENT_ABSTRACT_AUTO_PASS_HOLD", "CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW",
                 "RESIDENT_ABSTRACT_HOLD_DETAIL", "_resident_abstract_hold"):
        assert name in common_blocks


def test_text_layer_abstract_is_held_with_fields_kept(client, tmp_path, monkeypatch):
    response, held = _text_upload(client, tmp_path)
    row = _stored(response)
    assert row.stage1_status == "NEEDS_REVIEW"
    assert _codes(response) == [HOLD]
    finding = row.findings_json[0]
    assert finding["severity"] == "NEEDS_REVIEW" and "D10" in finding["detail"] and "글자층" in finding["detail"]
    assert held["fields"]["초본신청인성명"] == sample.NAME and held["fields"]["발급일"] == "2026-03-03"
    assert held["confidence"] >= 0.85  # 신뢰도는 낮추지 않는다

    monkeypatch.setattr(doc_check, "RESIDENT_ABSTRACT_AUTO_PASS_HOLD", False)
    response_off, lifted = _text_upload(client, tmp_path, name="FAKE-resident-text-2.pdf")
    assert _stored(response_off).stage1_status == "PASS" and _codes(response_off) == []
    assert lifted["fields"] == held["fields"] and lifted["confidence"] == held["confidence"]


@pytest.mark.parametrize("lines, code", [
    ([line.replace("2026년 3월 3일", "2025년 1월 3일") for line in TEXT_ABSTRACT], "DOCUMENT_ISSUED_TOO_EARLY"),
    ([line.replace("신청인 : 가상인", "신청인 : 나다른") for line in TEXT_ABSTRACT], "IDENTITY_MISMATCH"),
])
def test_definite_fail_is_unchanged(client, tmp_path, monkeypatch, lines, code):
    response, held = _text_upload(client, tmp_path, lines)
    assert _stored(response).stage1_status == "FAIL" and code in _codes(response) and HOLD not in _codes(response)
    monkeypatch.setattr(doc_check, "RESIDENT_ABSTRACT_AUTO_PASS_HOLD", False)
    response_off, lifted = _text_upload(client, tmp_path, lines, name="FAKE-resident-text-2.pdf")
    assert _stored(response_off).findings_json == _stored(response).findings_json
    assert lifted["fields"] == held["fields"]


def test_scanned_abstract_keeps_the_scan_guard_and_names_the_hold(client, tmp_path, monkeypatch):
    use_own_words(monkeypatch, sample.resident())
    path = image_pdf(tmp_path / "FAKE-resident-scan.pdf", sample.resident())
    response, stored = upload(client, new_app(client, name=sample.NAME, birth=sample.BIRTH), path, "resident_abstract")
    assert _stored(response).stage1_status == "NEEDS_REVIEW"
    assert _codes(response) == ["ADDRESS_HISTORY_INCOMPLETE", HOLD]
    assert stored["fields"]["주소이력불확실사유"] == "SCAN_UNVERIFIED"


def test_complete_scan_is_still_held_when_only_the_scan_guard_is_lifted(client, tmp_path, monkeypatch, scan_guard_off):
    use_own_words(monkeypatch, sample.resident())
    path = image_pdf(tmp_path / "FAKE-resident-scan.pdf", sample.resident())
    response, stored = upload(client, new_app(client, name=sample.NAME, birth=sample.BIRTH), path, "resident_abstract")
    assert _stored(response).stage1_status == "NEEDS_REVIEW" and _codes(response) == [HOLD]
    assert stored["fields"]["전입일"] == "2023-08-30"


@pytest.mark.parametrize("tier, engine", [("pdftext", "pdftext"), ("localocr", "pdftext"), ("localocr", "own"),
                                          ("jbai", ""), ("none", "")])
def test_every_reading_path_is_held(tmp_path, monkeypatch, tier, engine):
    base = read_document(str(text_pdf(tmp_path / "FAKE-resident-text.pdf", TEXT_ABSTRACT)), DocType.RESIDENT_ABSTRACT)
    for code, checklist, slot in _abstract_slots():
        ocr = copy.deepcopy(base)
        ocr.tier, ocr.engine = tier, engine
        monkeypatch.setattr(doc_check, "RESIDENT_ABSTRACT_AUTO_PASS_HOLD", False)
        lifted = check_document(slot, copy.deepcopy(ocr), None, "pdf", IDENTITY)
        monkeypatch.setattr(doc_check, "RESIDENT_ABSTRACT_AUTO_PASS_HOLD", True)
        held = check_document(slot, ocr, None, "pdf", IDENTITY)
        assert lifted.status == "PASS", (code, tier, [f.code for f in lifted.findings])
        assert held.status == "NEEDS_REVIEW", (code, tier)
        assert [f.code for f in held.findings] == [HOLD]
        assert ocr.fields == base.fields


def test_fixture_test_double_is_left_to_fixture_isolation(tmp_path):
    # 시험·시드 도구 전용 고정 판독(파일을 읽지 않음)은 보류하지 않는다. 서버가 그 계층을 켤 수 없다는 것은
    # test_fixture_ocr_isolation(CI 필수)이 지킨다. 실제 판독 계층은 위 시험처럼 모두 보류된다.
    base = read_document(str(text_pdf(tmp_path / "FAKE-resident-text.pdf", TEXT_ABSTRACT)), DocType.RESIDENT_ABSTRACT)
    base.tier, base.engine = "fixture", ""
    for _code, _checklist, slot in _abstract_slots():
        result = check_document(slot, copy.deepcopy(base), None, "pdf", IDENTITY)
        assert HOLD not in [f.code for f in result.findings]


def test_other_documents_and_other_slots_are_not_touched():
    for code, program in PROGRAMS.items():
        for req in build_checklist(program, ApplicantDocInput(work_category=WorkCategory.EMPLOYEE)):
            if req.accepts(DocType.RESIDENT_ABSTRACT):
                continue
            for detected in req.doc_type_choices:
                ocr = OcrResult(detected_doc_type=detected, confidence=1.0, image_quality=1.0)
                result = CheckResult("PASS", [])
                assert doc_check._resident_abstract_hold(req, ocr, result).status == "PASS", (code, req.slot_key)
                assert result.findings == []


def test_wrong_document_in_the_abstract_slot_keeps_its_own_reason():
    for _code, _checklist, slot in _abstract_slots():
        ocr = OcrResult(detected_doc_type=DocType.RESIDENT_CERTIFICATE, confidence=1.0, image_quality=1.0)
        result = CheckResult("NEEDS_REVIEW", [])
        assert doc_check._resident_abstract_hold(slot, ocr, result).findings == []
        # 초본 칸에서는 어떤 경로로도 PASS가 남지 않는다.
        assert doc_check._resident_abstract_hold(slot, ocr, CheckResult("PASS", [])).status == "NEEDS_REVIEW"


def test_applicant_response_scope_is_unchanged(client, tmp_path):
    response, _ = _text_upload(client, tmp_path)
    public = common.document_dict(_stored(response))
    assert "detail" not in str(public) and "D10" not in str(public) and "글자층" not in str(public)
    if hasattr(common, "REUPLOAD_CODES"):
        # 보류 여부도 신청자에게 드러나지 않는다: 공개 상태는 다른 업로드와 같은 UPLOADED다.
        assert public["status"] == "UPLOADED" and public["findings"] == []
        assert "review_notices" not in public
    else:
        # youth 신청자 API: 판정과 일반 안내 문구만(코드·문구·안내·링크·등급), 담당자 근거는 싣지 않는다.
        assert public["status"] == "NEEDS_REVIEW"
        assert [set(item) <= {"code", "message", "how_to_fix", "link", "severity"} for item in public["findings"]] == [True]
        assert public["findings"][0]["message"] == "주민등록초본은 담당자가 원본을 직접 확인합니다."


def test_officer_sees_the_actual_reason():
    view = describe(HOLD)
    assert view["category"] == "manual" and "자동 적합 보류" in view["title"]
    assert "신청인·발급일·주소 이력" in view["explanation"]
    assert any("신청인 성명·생년월일" in item for item in view["details"])
    annotated = annotate_findings([{"code": HOLD, "message": "주민등록초본은 담당자가 원본을 직접 확인합니다.",
                                    "severity": "NEEDS_REVIEW", "detail": "근거"}], {})
    assert annotated[0]["detail"] == "근거" and annotated[0]["stored_message"].startswith("주민등록초본은")


def test_held_abstract_reaches_the_application_review(client, tmp_path, monkeypatch):
    # 신청 단위 판정: 보류된 초본은 엔진에 신뢰도 0.4(engine_adapter의 확인필요 상한)로 넘어가 1단계 확인 사유가 된다.
    # 같은 업로드를 보류 없이 돌리면 그 사유가 없다 — 보류가 신청 단위 자동 적합까지 막는다는 것을 본다.
    def review(name):
        aid = new_app(client, name=sample.NAME, birth=sample.BIRTH)
        upload(client, aid, text_pdf(tmp_path / name, TEXT_ABSTRACT), "resident_abstract")
        with models.get_session() as session:
            app = session.get(models.Application, aid)
        payload = _run_review(app).review_payload_json
        document = next(d for d in payload["documents"] if d["slot_key"] == "resident_abstract")
        reasons = [r for r in payload["reasons"] if r["stage"] == "stage1_document" and r.get("doc_type") == "주민등록초본"]
        return document["ocr_confidence"], reasons

    confidence, reasons = review("FAKE-held.pdf")
    assert confidence <= 0.4 and [r["code"] for r in reasons] == ["LOW_OCR_CONFIDENCE"]
    monkeypatch.setattr(doc_check, "RESIDENT_ABSTRACT_AUTO_PASS_HOLD", False)
    confidence, reasons = review("FAKE-lifted.pdf")
    assert confidence > 0.85 and reasons == []
