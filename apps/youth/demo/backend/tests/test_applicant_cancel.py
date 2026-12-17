"""신청자 마이페이지 신청 취소 (가상 자료만, OCR·네트워크·실서류 없음).

취소는 삭제가 아니라 상태 `cancelled`다. 심사 행·서류·동의는 남고, 담당자 화면에서는 숨긴다.
담당자가 승인·반려를 저장한 뒤에는 취소할 수 없다.
"""
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlmodel import create_engine, select

from demo.backend import models
from demo.backend.api import files, review
from demo.backend.api.officer import _incoming_household_warnings
from demo.backend.api.review import _link_overlapping_households
from demo.backend.main import app
from demo.backend.rules.programs import JOB_PACKAGE
from demo.backend.rules.supplement import SUPPLEMENT_REQUEST_ROLES
from demo.backend.tests.security_support import claim_synthetic_application
from demo.backend.tests.test_generic_officer import review_path, submitted
from demo.backend.tests.test_generic_programs import client  # noqa: F401  (격리 DB·저장소·담당자 로그인 fixture)

CANCELLED_NOTICE = "취소한 신청입니다. 이 신청은 심사하지 않습니다."
HIDDEN = "신청자가 취소한 신청입니다."
AFTER_DECISION = "담당자 결정이 끝난 신청은 취소할 수 없습니다. 문의처로 연락해 주세요."


def seeded(client, number, *, status=models.STATUS_SUBMITTED, decision=None, final="NEEDS_REVIEW", day=1):
    """심사 행이 있는 가상 취업지원패키지 신청 하나. 이 client가 소유자가 된다."""
    with models.get_session() as session:
        row = models.Application(
            application_no=f"FAKE-CANCEL-{number:03}", program_code=JOB_PACKAGE, status=status, criteria_version=1,
            form1_json={"name": "가상신청", "address": "전북특별자치도 전주시 가상동 0"},
            submitted_at=None if status == models.STATUS_DRAFT else datetime(2026, 11, day, 9, number))
        session.add(row)
        session.commit()
        session.refresh(row)
        if status != models.STATUS_DRAFT:
            session.add(models.Review(application_id=row.id, final_status=final, officer_decision=decision,
                                      officer_role="province" if decision else None,
                                      officer_memo="가상 메모" if decision else None))
            session.commit()
        identifier = row.id
    claim_synthetic_application(client, identifier)
    return identifier


def cancel(client, identifier):
    return client.post(f"/api/applications/{identifier}/cancel")


def stored(identifier):
    with models.get_session() as session:
        row = session.get(models.Application, identifier)
        found = session.exec(select(models.Review).where(models.Review.application_id == identifier)).first()
        return row.model_dump(), (found.model_dump() if found else None)


def triggers():
    with models.engine.connect() as connection:
        return dict(connection.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type='trigger'").all())


def officer_only(client):
    """담당자 로그인 쿠키만 가진 브라우저(신청자 소유 쿠키 없음)."""
    other = TestClient(app)
    other.cookies.update({key: value for key, value in client.cookies.items() if key == "youth_officer_session"})
    return other


def stored_original(identifier, content=b"%PDF-1.4 SYNTHETIC CANCEL ORIGINAL"):
    root = files.STORAGE
    path = root / "documents" / f"FAKE-cancel-{identifier}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    with models.get_session() as session:
        row = models.Document(application_id=identifier, slot_key="photo", doc_type="사진",
                              file_path=str(path.relative_to(root.parent)), file_format="pdf")
        session.add(row)
        session.commit()
        session.refresh(row)
        return row.id


def test_draft_cancel_is_recorded_once_and_shown_on_my_page(client):
    created = client.post("/api/applications", json={"program_code": JOB_PACKAGE, "applicant_flow_version": 1})
    assert created.status_code == 200, created.text
    identifier = created.json()["id"]
    before = client.get(f"/api/applications/{identifier}/status").json()
    assert (before["can_cancel"], before["cancelled_at"]) == (True, None)

    first = cancel(client, identifier)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body == {"application_no": created.json()["application_no"], "status": "cancelled",
                    "cancelled_at": body["cancelled_at"], "message": "신청을 취소했습니다."}
    assert datetime.fromisoformat(body["cancelled_at"]).microsecond == 0
    # 응답을 놓쳐 다시 보내도 처음 취소한 시각 그대로다.
    again = cancel(client, identifier)
    assert again.status_code == 200 and again.json() == body

    status = client.get(f"/api/applications/{identifier}/status").json()
    assert (status["status"], status["cancelled_at"], status["can_cancel"]) == ("cancelled", body["cancelled_at"], False)
    assert status["progress"] and all(step["state"] == "todo" for step in status["progress"])
    assert status["result_notice"] == CANCELLED_NOTICE
    assert (status["supplement"], status["first_come"], status["subsidy"], status["rejection"]) == (None, None, None, None)
    assert "score" not in json.dumps(status)
    row, _ = stored(identifier)
    assert row["status"] == models.STATUS_CANCELLED and row["cancelled_at"] is not None


@pytest.mark.parametrize("status,decision", [(models.STATUS_SUBMITTED, None), (models.STATUS_REVIEWING, "hold")])
def test_submitted_or_held_cancel_keeps_review_files_and_guards(client, status, decision):
    guards = dict(models.REVIEW_WRITE_GUARDS + models.REVIEW_PARENT_GUARDS)
    assert triggers() == guards
    identifier = seeded(client, 1, status=status, decision=decision)
    original = stored_original(identifier)
    _, review_before = stored(identifier)
    assert client.get(f"/api/applications/{identifier}/status").json()["can_cancel"] is True

    response = cancel(client, identifier)
    assert response.status_code == 200, response.text
    row, review_after = stored(identifier)
    assert row["status"] == models.STATUS_CANCELLED and row["submitted_at"] is not None
    # 심사 행은 한 글자도 바뀌지 않는다(revision·판단·메모 그대로). 보호 트리거도 그대로다.
    assert review_after == review_before
    assert triggers() == guards
    with models.get_session() as session:
        assert session.get(models.Document, original) is not None
    # 신청자 본인은 취소한 신청의 원본을 계속 본다.
    assert client.get(f"/api/files/{original}").status_code == 200


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_application_cannot_be_cancelled_after_approval_or_rejection(client, decision):
    identifier = seeded(client, 2, status=models.STATUS_DECIDED, decision=decision, final="PASS")
    response = cancel(client, identifier)
    assert response.status_code == 409
    assert response.json()["detail"] == AFTER_DECISION
    row, _ = stored(identifier)
    assert (row["status"], row["cancelled_at"]) == (models.STATUS_DECIDED, None)
    assert client.get(f"/api/applications/{identifier}/status").json()["can_cancel"] is False


def test_only_the_applicant_can_cancel(client):
    identifier = seeded(client, 3)
    stranger = TestClient(app)
    assert cancel(stranger, identifier).status_code == 403
    assert stranger.post("/api/applications", json={"program_code": JOB_PACKAGE}).status_code == 200
    assert cancel(stranger, identifier).status_code == 403
    # 담당자 로그인만으로는 신청자 쓰기를 할 수 없다.
    assert cancel(officer_only(client), identifier).status_code == 403
    assert stored(identifier)[0]["status"] == models.STATUS_SUBMITTED


def test_cancelled_application_is_hidden_from_every_officer_route(client):
    hidden = seeded(client, 4)
    shown = seeded(client, 5)
    original = stored_original(hidden)
    officer = officer_only(client)
    assert officer.get(f"/api/files/{original}").status_code == 200
    listed = officer.get("/api/officer/applications").json()
    assert {hidden, shown} <= {row["application_id"] for row in listed["rows"]}
    revision = stored(hidden)[1]["revision"]

    assert cancel(client, hidden).status_code == 200
    listed = officer.get("/api/officer/applications").json()
    assert [row["application_id"] for row in listed["rows"]] == [shown]
    assert listed["total"] == 1 and sum(listed["queues"].values()) == 1
    for path in (f"/api/officer/applications/{hidden}", f"/api/officer/applications/{hidden}/reasons",
                 f"/api/officer/applications/{hidden}/reason-explanation",
                 f"/api/officer/applications/{hidden}/supplement-files/FAKE"):
        response = officer.get(path)
        assert response.status_code == 404, path
        assert response.json()["detail"] == HIDDEN, path
    assert officer.get(f"/api/officer/applications/{shown}").status_code == 200
    # 원본·서식 인라인 열람도 담당자에게서는 숨긴다.
    response = officer.get(f"/api/files/{original}")
    assert response.status_code == 404 and response.json()["detail"] == HIDDEN
    response = officer.get(f"/api/applications/{hidden}/forms/files/written.pdf")
    assert response.status_code == 404 and response.json()["detail"] == HIDDEN

    decision = officer.post(f"/api/officer/applications/{hidden}/decision",
                            json={"decision": "approve", "role": "province", "memo": "", "expected_revision": revision})
    assert decision.status_code == 404 and decision.json()["detail"] == HIDDEN
    role = sorted(SUPPLEMENT_REQUEST_ROLES)[0]
    supplement = officer.post(f"/api/officer/applications/{hidden}/supplement-request",
                              json={"role": role, "expected_revision": revision,
                                    "targets": [{"slot_key": "photo", "reason": "가상 사유"}]})
    assert supplement.status_code == 404 and supplement.json()["detail"] == HIDDEN
    shown_before = stored(shown)
    bulk = officer.post("/api/officer/applications/decisions",
                        json={"decision": "hold", "role": "province", "memo": "가상 보류", "application_ids": [shown, hidden],
                              "expected_revisions": {str(shown): shown_before[1]["revision"], str(hidden): revision}})
    assert bulk.status_code == 404 and bulk.json()["detail"] == HIDDEN
    # 한 건이라도 막히면 아무것도 처리하지 않는다. 취소한 신청의 심사 행도 그대로다.
    assert stored(shown) == shown_before
    row, review_row = stored(hidden)
    assert row["status"] == models.STATUS_CANCELLED and review_row["revision"] == revision
    assert review_row["officer_decision"] is None


def test_decision_and_cancel_follow_the_order_they_were_saved(client):
    officer = officer_only(client)
    approved = seeded(client, 6)
    revision = stored(approved)[1]["revision"]
    saved = officer.post(f"/api/officer/applications/{approved}/decision",
                         json={"decision": "approve", "role": "province", "memo": "", "expected_revision": revision})
    assert saved.status_code == 200, saved.text
    assert cancel(client, approved).status_code == 409

    held = seeded(client, 7)
    revision = stored(held)[1]["revision"]
    saved = officer.post(f"/api/officer/applications/{held}/decision",
                         json={"decision": "hold", "role": "province", "memo": "가상 보류", "expected_revision": revision})
    assert saved.status_code == 200, saved.text
    assert stored(held)[0]["status"] == models.STATUS_REVIEWING
    assert cancel(client, held).status_code == 200
    # 담당자가 취소 전에 연 화면에서 최신 revision으로 저장해도 취소를 덮어쓰지 않는다.
    late = officer.post(f"/api/officer/applications/{held}/decision",
                        json={"decision": "approve", "role": "province", "memo": "",
                              "expected_revision": stored(held)[1]["revision"]})
    assert late.status_code == 404 and late.json()["detail"] == HIDDEN
    assert stored(held)[0]["status"] == models.STATUS_CANCELLED


def test_writes_after_cancel_are_refused(client):
    created = client.post("/api/applications", json={"program_code": JOB_PACKAGE, "applicant_flow_version": 1}).json()
    identifier = created["id"]
    assert cancel(client, identifier).status_code == 200
    base = f"/api/applications/{identifier}"
    attempts = [
        client.patch(base, json={"form1": {"email": "fake@example.com"}}),
        client.post(base + "/consents", json={"consents": [{"consent_type": "privacy", "agreed": True}]}),
        client.put(base + "/doc-context", json={"work_category": "직장가입자", "workplace_count": 1, "paper_forms": {}}),
        client.post(base + "/subsidy-items", json={"items": []}),
        client.post(base + "/documents", data={"slot_key": "photo"},
                    files={"file": ("synthetic.pdf", b"%PDF-1.4 SYNTHETIC", "application/pdf")}),
        client.post(base + "/submit"),
    ]
    # 모두 '작성 중이 아님' 확인에서 막힌다(입력 형식 오류로 막힌 것이 아니다).
    refusals = {"제출한 신청서는 수정할 수 없습니다.", "이미 제출된 신청은 지원 항목을 바꿀 수 없습니다.", "이미 제출된 신청입니다."}
    assert [(response.status_code, response.json()) for response in attempts
            if response.status_code not in (400, 409) or response.json().get("detail") not in refusals] == []
    row, _ = stored(identifier)
    assert row["status"] == models.STATUS_CANCELLED
    with models.get_session() as session:
        assert session.exec(select(models.Document).where(models.Document.application_id == identifier)).first() is None


def test_first_come_position_skips_cancelled_applications(client):
    earlier = seeded(client, 8, day=1)
    later = seeded(client, 9, day=2)
    with models.get_session() as session:
        row = session.get(models.Application, later)
    assert review._queue_position(row) == 2
    assert cancel(client, earlier).status_code == 200
    assert review._queue_position(row) == 1
    assert client.get(f"/api/applications/{later}/status").json()["first_come"]["position"] == 1


def test_generic_program_cancel_hides_review_and_originals(client, monkeypatch):
    posting, application, document = submitted(client, monkeypatch)
    identifier = application["id"]
    path = review_path(posting, application)
    officer = officer_only(client)
    assert officer.get(path).status_code == 200
    assert officer.get(f"/api/applications/{identifier}/forms/files/written.pdf").status_code == 200
    status = client.get(f"/api/applications/{identifier}/status").json()
    assert (status["can_cancel"], status["cancelled_at"]) == (True, None)

    assert cancel(client, identifier).status_code == 200
    status = client.get(f"/api/applications/{identifier}/status").json()
    assert (status["status"], status["can_cancel"], status["result_notice"]) == ("cancelled", False, CANCELLED_NOTICE)
    assert status["cancelled_at"] and all(step["state"] == "todo" for step in status["progress"])
    for method, suffix, body in (("GET", "", None), ("PUT", "/checks", {"document_ids": [], "checklist_ids": [], "fingerprint": "a" * 64}),
                                 ("POST", "/decision", {"decision": "hold", "memo": "가상 보류", "expected_revision": 1}),
                                 ("GET", "/written.pdf", None)):
        response = officer.request(method, path + suffix, json=body)
        assert response.status_code == 404, (method, suffix, response.text)
        assert response.json()["detail"] == HIDDEN
    listed = officer.get("/api/officer/applications", params={"program": f"posting_{posting['id']}"}).json()
    assert listed["total"] == 0
    assert officer.get(f"/api/officer/postings/{posting['id']}").json()["application_count"] == 0
    assert officer.get(f"/api/files/{document['document_id']}").status_code == 404
    assert officer.get(f"/api/applications/{identifier}/forms/files/written.pdf").status_code == 404
    # 같은 브라우저의 신청자 본인(담당자 쿠키도 있음)은 자기 원본을 계속 본다.
    assert client.get(f"/api/files/{document['document_id']}").status_code == 200
    with models.get_session() as session:
        stored_review = session.exec(select(models.Review).where(models.Review.application_id == identifier)).one()
    assert stored_review.officer_decision is None


# ---------------------------------------------------------------- 가구 중복 대조 (integrity 시험과 같은 가상 행)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'FAKE-cancel-household.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(models, "engine", engine)
    models.init_db()
    yield
    engine.dispose()


def household_member(aid, *, status, reviewed=False):
    with models.get_session() as session:
        row = models.Application(id=aid, application_no=f"FAKE-CANCEL-HH-{aid}", program_code="double_savings",
                                 status=status, created_at=datetime(2026, 6, 1))
        session.add(row)
        session.add(models.Document(application_id=aid, slot_key="nhis_qualification", doc_type="건강보험자격확인서",
                                    file_path=f"FAKE-{aid}.pdf", file_format="pdf",
                                    ocr_json={"tier": "fixture", "confidence": .99, "fields": {
                                        "가구원목록": json.dumps([{"성명": "가상공통", "생년월일": "2001-01-01"}])}}))
        if reviewed:
            session.add(models.Review(application_id=aid, final_status="PASS", stage2_status="PASS",
                                      review_payload_json={"reasons": []}))
        session.commit()
        session.refresh(row)
        return row


def test_household_overlap_ignores_cancelled_applications(isolated):
    household_member(1, status=models.STATUS_CANCELLED, reviewed=True)
    current = household_member(2, status=models.STATUS_DRAFT)
    candidate = models.Review(application_id=2, final_status="PASS", stage2_status="PASS")
    _link_overlapping_households(current, candidate)
    assert candidate.final_status == "PASS"
    assert not (candidate.review_payload_json or {}).get("related_applications")


def test_incoming_household_warning_disappears_when_the_source_is_cancelled(isolated):
    previous = household_member(1, status=models.STATUS_SUBMITTED, reviewed=True)
    current = household_member(2, status=models.STATUS_DRAFT)
    linked = models.Review(application_id=2, final_status="PASS", stage2_status="PASS")
    _link_overlapping_households(current, linked)
    with models.session_transaction():
        with models.get_session() as session:
            row = session.get(models.Application, 2)
            row.status = models.STATUS_SUBMITTED
            session.add(row)
            session.add(linked)
            session.commit()
    assert len(_incoming_household_warnings(previous)) == 1
    with models.session_transaction():
        with models.get_session() as session:
            row = session.get(models.Application, 2)
            row.status = models.STATUS_CANCELLED
            session.add(row)
            session.commit()
    assert _incoming_household_warnings(previous) == []


def test_old_database_gets_the_cancelled_at_column(isolated):
    with models.engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE application DROP COLUMN cancelled_at")
    with models.engine.connect() as connection:
        assert "cancelled_at" not in {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(application)")}
    models.init_db()
    with models.engine.connect() as connection:
        assert "cancelled_at" in {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(application)")}
