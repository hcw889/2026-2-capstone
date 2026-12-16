"""Synthetic-only: 신청 기간 안에 제출한 서류를 다시 올리기 (묶음 A4, 12-17).

켠 신청 기간이 진행 중·제출 상태·담당자 판단 전·보완 요청 없음일 때만 단일 칸 업로드를 받는다. 새 서류가 그 칸의 유일한 서류가
되고 같은 Review 행에서 신청 단위 판정을 다시 계산한다. 기간을 켜지 않은 신청은 test_submitted_document_immutability 그대로 409다.
"""
from datetime import datetime, timedelta

import pytest
from sqlmodel import select

from demo.backend import models
from demo.backend.api import intake, review
from demo.backend.rules.resubmission import resubmission_window
from demo.backend.tests.security_support import authenticate_officer, document_delete_headers
from demo.backend.tests.test_portal_uploads import client  # noqa: F401  (fixture)
from demo.backend.tests.test_submitted_document_immutability import mutate, pdf, seed

SLOT = "resident_abstract"


def open_intake(*, enabled=True, starts=-1, ends=1):
    now = intake.now_kst()
    with models.get_session() as session:
        latest = session.exec(select(models.SavingsIntakeVersion)
                              .order_by(models.SavingsIntakeVersion.version.desc())).first()
        session.add(models.SavingsIntakeVersion(
            version=(latest.version + 1) if latest else 1, enabled=enabled,
            starts_at=(now + timedelta(days=starts)).replace(second=0, microsecond=0),
            ends_at=(now + timedelta(days=ends)).replace(second=0, microsecond=0),
            changed_at=now, changed_by="FAKE"))
        session.commit()


def review_row(aid):
    with models.get_session() as session:
        return session.exec(select(models.Review).where(models.Review.application_id == aid)).one()


def slot_rows(aid):
    with models.get_session() as session:
        return session.exec(select(models.Document).where(models.Document.application_id == aid,
                                                          models.Document.slot_key == SLOT)).all()


def set_review(aid, **values):
    with models.get_session() as session:
        row = session.exec(select(models.Review).where(models.Review.application_id == aid)).one()
        for key, value in values.items():
            setattr(row, key, value)
        row.revision += 1
        session.add(row)
        session.commit()


def set_status(aid, status):
    with models.get_session() as session:
        app = session.get(models.Application, aid)
        app.status = status
        session.add(app)
        session.commit()


def test_open_window_replaces_document_and_rejudges_same_review(client, monkeypatch):
    open_intake()
    aid, did, original = seed(client, monkeypatch)
    set_review(aid, officer_memo="SYNTHETIC MEMO", final_status="PASS", review_payload_json={"marker": "OLD"})
    before = review_row(aid)

    status = client.get(f"/api/applications/{aid}/status").json()
    assert status["resubmission"]["open"] is True
    assert status["resubmission"]["ends_at"]
    assert "score" not in str(status["resubmission"])

    response = mutate(client, aid, did, "upload", content=pdf("SYNTHETIC RESUBMITTED"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_id"] != did
    assert "total_score" not in body and "score_json" not in body

    rows = slot_rows(aid)
    assert [row.id for row in rows] == [body["document_id"]]

    after = review_row(aid)
    assert after.id == before.id
    assert after.revision == before.revision + 1
    assert after.review_payload_json != {"marker": "OLD"}
    assert after.officer_memo == "SYNTHETIC MEMO"
    assert after.officer_decision is None
    assert after.supplement_requested_at is None and after.supplement_deadline == before.supplement_deadline
    with models.get_session() as session:
        app = session.get(models.Application, aid)
        assert app.status == models.STATUS_SUBMITTED
    # 담당자는 새 서류만 본다.
    authenticate_officer(client, monkeypatch)
    detail = client.get(f"/api/officer/applications/{aid}").json()
    ids = {doc["document_id"] for doc in detail["documents"] if doc.get("slot_key") == SLOT}
    assert ids == {body["document_id"]}


@pytest.mark.parametrize("case", ["disabled", "upcoming", "closed"])
def test_window_not_running_stays_409(client, monkeypatch, case):
    aid, did, _ = seed(client, monkeypatch)
    if case == "disabled":
        open_intake(enabled=False)
    elif case == "upcoming":
        open_intake(starts=1, ends=2)
    else:
        open_intake(starts=-2, ends=-1)
    before = review_row(aid).revision
    assert client.get(f"/api/applications/{aid}/status").json()["resubmission"] == {"open": False, "ends_at": None}
    assert mutate(client, aid, did, "upload").status_code == 409
    assert [row.id for row in slot_rows(aid)] == [did]
    assert review_row(aid).revision == before


@pytest.mark.parametrize("case", ["reviewing", "decided", "hold_decision", "supplement_open", "supplement_submitted"])
def test_after_officer_action_or_supplement_stays_409(client, monkeypatch, case):
    open_intake()
    aid, did, _ = seed(client, monkeypatch)
    now = datetime.now()
    targets = [{"slot_key": SLOT, "label": "FAKE", "reason": "FAKE"}]
    if case in ("reviewing", "decided"):
        set_status(aid, case)
    elif case == "hold_decision":
        set_review(aid, officer_decision="hold")
    elif case == "supplement_open":
        set_review(aid, supplement_requested_at=now, supplement_deadline=now + timedelta(days=7),
                   supplement_targets_json=targets)
    else:
        set_review(aid, supplement_requested_at=now, supplement_deadline=now + timedelta(days=7),
                   supplement_targets_json=targets, supplement_submitted_at=now)
    assert client.get(f"/api/applications/{aid}/status").json()["resubmission"]["open"] is False
    assert mutate(client, aid, did, "upload").status_code == 409
    assert [row.id for row in slot_rows(aid)] == [did]


def test_other_writes_stay_locked_during_open_window(client, monkeypatch):
    open_intake()
    aid, did, _ = seed(client, monkeypatch)
    assert client.delete(f"/api/applications/{aid}/documents/{did}",
                         headers=document_delete_headers(did)).status_code == 409
    assert client.put(f"/api/applications/{aid}/doc-context",
                      json={"work_category": "직장가입자", "workplace_count": 1}).status_code == 409
    assert [row.id for row in slot_rows(aid)] == [did]


def test_window_closing_during_read_saves_nothing(client, monkeypatch):
    open_intake()
    aid, did, _ = seed(client, monkeypatch)
    real = review.resubmission_for
    calls = []

    def closes_after_first_check(app, current=None):
        calls.append(app.id)
        result = real(app, current)
        return result if len(calls) < 3 else {"open": False, "ends_at": None}

    monkeypatch.setattr("demo.backend.api.documents.resubmission_for", closes_after_first_check)
    before = review_row(aid).revision
    assert mutate(client, aid, did, "upload").status_code == 409
    assert [row.id for row in slot_rows(aid)] == [did]
    assert review_row(aid).revision == before


def test_window_rule_is_pure_and_hides_deadline_when_closed():
    class FakeReview:
        officer_decision = None
        supplement_requested_at = None
        supplement_deadline = None
        supplement_submitted_at = None
        supplement_targets_json = []

    running = {"enabled": True, "phase": "open", "ends_at": "2027-01-05T18:00"}
    assert resubmission_window("double_savings", "submitted", FakeReview(), running) == {
        "open": True, "ends_at": "2027-01-05T18:00"}
    closed = {"open": False, "ends_at": None}
    assert resubmission_window("job_package", "submitted", FakeReview(), running) == closed
    assert resubmission_window("double_savings", "draft", FakeReview(), running) == closed
    assert resubmission_window("double_savings", "submitted", None, running) == closed
    assert resubmission_window("double_savings", "submitted", FakeReview(), {**running, "enabled": False}) == closed
    assert resubmission_window("double_savings", "submitted", FakeReview(), {**running, "phase": "closed"}) == closed


def test_rejudge_keeps_household_links_and_leaves_other_reviews_alone(client, monkeypatch):
    import json
    from demo.backend.rules.doc_types import DocType
    from demo.backend.tests.test_income_review import make_application
    from demo.backend.tests.test_review_status_priority import alter_document, store_submitted

    members = [{"성명": "가상공통가구원", "생년월일": "2001-01-01"}]

    def put_members(document):
        raw = document.ocr_json
        document.ocr_json = {**raw, "fields": {**raw["fields"], "가구원목록": json.dumps(members)}}

    previous = make_application(premium=0)
    alter_document(previous, DocType.NHIS_QUALIFICATION, put_members)
    old_review = review._run_review(previous)
    old_review.officer_memo = "가상 담당자 메모"
    store_submitted(previous, old_review, "FAKE-PREVIOUS-000")
    current = make_application(premium=0)
    alter_document(current, DocType.NHIS_QUALIFICATION, put_members)
    current_review = review._run_review(current)
    review._link_overlapping_households(current, current_review)
    store_submitted(current, current_review, "FAKE-CURRENT-000")
    with models.get_session() as session:
        before_other = session.get(models.Review, old_review.id).model_dump()

    review.rejudge_submitted(current.id)

    after = review_row(current.id)
    assert after.revision == current_review.revision + 1
    assert [link["application_no"] for link in after.review_payload_json["related_applications"]] == ["FAKE-PREVIOUS-000"]
    assert after.final_status == "NEEDS_REVIEW"
    with models.get_session() as session:
        assert session.get(models.Review, old_review.id).model_dump() == before_other
