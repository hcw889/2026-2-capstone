"""Synthetic-only: 신청자가 마이페이지에서 자기 신청을 취소한다 (12-17).

- 작성 중·제출·보류(reviewing) 신청은 취소할 수 있고, 담당자가 승인·반려를 저장한 신청(decided)은 409다.
- 취소는 지우지 않는다. 상태를 cancelled로 바꾸고 취소한 때를 남기며, 심사 기록(Review)·서류·동의·보호 트리거는 그대로다.
- 취소한 신청은 담당자 목록·상세·판단·일괄 판단·보완 요청·판독값 수정·AI 종합의견·엑셀에서 숨긴다(404·제외).
- 같은 사람이 다시 본인인증하면 취소한 신청으로 잇지 않고 새 신청을 만든다(묶음 A3). 가구 중복 대조도 취소한 신청을 보지 않는다.
"""
import io
import json
import zipfile

import pytest
from sqlmodel import select

from demo.backend import models, officer_summary
from demo.backend.api import review
from demo.backend.tests.test_access_control import new_application, security  # noqa: F401  (pytest fixture)
from demo.backend.tests.test_officer_forms_access import officer_client, submitted
from demo.backend.tests.test_portal_uploads import client  # noqa: F401  (fixture)

SIG = "data:image/png;base64,iVBORw0KGgo="
PERSON = {"name": "가상 취소신청", "birth": "1998-02-03", "phone": "010-4444-5555"}
HIDDEN = "신청자가 취소한 신청입니다"


def identify(owner, aid):
    return owner.post(f"/api/applications/{aid}/identity", json={**PERSON, "pledge": True, "signature_data_url": SIG})


def cancel(owner, aid):
    return owner.post(f"/api/applications/{aid}/cancel")


def status_of(owner, aid):
    response = owner.get(f"/api/applications/{aid}/status")
    assert response.status_code == 200, response.text
    return response.json()


def app_row(aid):
    with models.get_session() as session:
        return session.get(models.Application, aid)


def review_row(aid):
    with models.get_session() as session:
        return session.exec(select(models.Review).where(models.Review.application_id == aid)).first()


def child_counts(aid):
    with models.get_session() as session:
        return {table.__name__: len(session.exec(select(table).where(table.application_id == aid)).all())
                for table in (models.Document, models.Consent)}


def triggers():
    with models.engine.connect() as connection:
        return dict(connection.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type='trigger'").all())


def revision_of(officer, aid):
    response = officer.get(f"/api/officer/applications/{aid}?role=province")
    assert response.status_code == 200, response.text
    return response.json()["revision"]


def decide(officer, aid, decision, revision=None):
    return officer.post(f"/api/officer/applications/{aid}/decision", json={
        "role": "province", "decision": decision, "memo": "",
        "expected_revision": revision if revision is not None else revision_of(officer, aid)})


def listed(officer):
    response = officer.get("/api/officer/applications", params={"role": "province"})
    assert response.status_code == 200, response.text
    return {row["application_id"] for row in response.json()["rows"]}


def sheet_text(officer):
    response = officer.get("/api/officer/application-sheet.xlsx", params={"role": "province"})
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as book:
        return "".join(book.read(name).decode("utf-8") for name in book.namelist() if name.endswith(".xml"))


def assert_hidden(response):
    assert response.status_code == 404, response.text
    assert HIDDEN in response.json()["detail"]


def test_draft_cancel_keeps_its_records_and_closes_applicant_writes(security):
    aid = new_application(security)
    assert identify(security, aid).status_code == 200
    assert security.patch(f"/api/applications/{aid}", json={"form1": {"email": "fake@example.invalid"}}).status_code == 200
    before = status_of(security, aid)
    assert before["can_cancel"] is True and before["cancelled_at"] is None

    response = cancel(security, aid)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"application_no", "status", "cancelled_at", "message"}
    assert body["status"] == "cancelled" and body["cancelled_at"] and body["message"] == "신청을 취소했습니다."
    row = app_row(aid)
    assert row.status == models.STATUS_CANCELLED and row.cancelled_at is not None and row.submitted_at is None
    assert row.form1_json["email"] == "fake@example.invalid" and row.identity_json  # 지우지 않는다

    after = status_of(security, aid)
    assert after["status"] == "cancelled" and after["can_cancel"] is False
    assert after["cancelled_at"] == body["cancelled_at"]
    assert all(step["state"] == "todo" for step in after["progress"])
    assert after["supplement"] is None and after["resubmission"]["open"] is False
    assert after["result_notice"] == review.CANCELLED_NOTICE

    again = cancel(security, aid)  # 응답을 놓쳐 다시 눌러도 같은 결과
    assert again.status_code == 200 and again.json()["cancelled_at"] == body["cancelled_at"]

    edit = security.patch(f"/api/applications/{aid}", json={"form1": {"email": "late@example.invalid"}})
    assert edit.status_code == 409 and "취소한 신청" in edit.json()["detail"]
    submit = security.post(f"/api/applications/{aid}/submit")
    assert submit.status_code == 409 and submit.json()["detail"] == review.CANCELLED_MESSAGE
    assert app_row(aid).form1_json["email"] == "fake@example.invalid" and app_row(aid).status == models.STATUS_CANCELLED


def test_cancel_needs_the_owner_cookie(security):
    aid = new_application(security)
    owner_cookies = list(security.cookies.jar)
    security.cookies.clear()
    assert cancel(security, aid).status_code == 403
    assert app_row(aid).status == models.STATUS_DRAFT
    for cookie in owner_cookies:
        security.cookies.set(cookie.name, cookie.value, domain=cookie.domain, path=cookie.path)
    assert cancel(security, aid).status_code == 200


def test_submitted_cancel_hides_it_from_officers_and_keeps_the_review(security):
    aid = submitted(security)
    officer = officer_client()
    number = app_row(aid).application_no
    assert aid in listed(officer) and number in sheet_text(officer)
    assert aid in officer_summary._queue()
    first_document = next(iter(review.list_documents(aid))).id
    assert officer.get(f"/api/files/{first_document}").status_code == 200
    stored = review_row(aid).model_dump()
    counts = child_counts(aid)
    guards = triggers()
    assert len(guards) == 7

    response = cancel(security, aid)
    assert response.status_code == 200, response.text
    row = app_row(aid)
    assert row.status == models.STATUS_CANCELLED and row.submitted_at is not None

    assert aid not in listed(officer) and number not in sheet_text(officer)
    assert aid not in officer_summary._queue()
    revision = stored["revision"]
    document_id = next(iter(review.list_documents(aid))).id
    assert_hidden(officer.get(f"/api/officer/applications/{aid}?role=province"))
    assert_hidden(officer.get(f"/api/officer/applications/{aid}/summary?role=province"))
    assert_hidden(decide(officer, aid, "approve", revision))
    assert_hidden(officer.post("/api/officer/applications/decisions", json={
        "role": "province", "decision": "approve", "memo": "", "application_ids": [aid],
        "expected_revisions": {str(aid): revision}}))
    assert_hidden(officer.post(f"/api/officer/applications/{aid}/supplement-request", json={
        "role": "city", "expected_revision": revision, "targets": [{"slot_key": "resident_abstract", "reason": "합성"}]}))
    assert_hidden(officer.post(f"/api/officer/applications/{aid}/field-correction", json={
        "role": "province", "expected_revision": revision, "document_id": document_id, "field": "발급일", "value": "합성"}))

    original = f"/api/files/{document_id}"
    assert officer.get(original).status_code == 404  # 담당자는 원본도 열 수 없다
    assert security.get(original).status_code == 200  # 신청자 본인은 마이페이지에서 계속 본다

    assert review_row(aid).model_dump() == stored  # 판단·revision·판독값 수정 모두 그대로
    assert child_counts(aid) == counts and triggers() == guards
    assert status_of(security, aid)["status"] == "cancelled"


@pytest.mark.parametrize("decision,cancellable", [("hold", True), ("approve", False), ("reject", False)])
def test_hold_can_be_cancelled_but_approved_or_rejected_cannot(security, decision, cancellable):
    officer = officer_client()
    aid = submitted(security)  # 합성 신청 번호가 고정이라 한 시험에 한 건만 제출한다
    assert decide(officer, aid, decision).status_code == 200
    assert app_row(aid).status == (models.STATUS_REVIEWING if cancellable else models.STATUS_DECIDED)
    assert status_of(security, aid)["can_cancel"] is cancellable
    response = cancel(security, aid)
    if cancellable:
        assert response.status_code == 200, response.text
        assert review_row(aid).officer_decision == "hold"  # 담당자 기록은 남는다
        assert aid not in listed(officer)
        return
    assert response.status_code == 409
    assert response.json()["detail"] == review.DECIDED_CANCEL_MESSAGE
    row = app_row(aid)
    assert row.status == models.STATUS_DECIDED and row.cancelled_at is None
    assert aid in listed(officer)


def test_a_decision_prepared_before_the_cancel_never_overwrites_it(security):
    aid = submitted(security)
    officer = officer_client()
    revision = revision_of(officer, aid)  # 담당자가 상세를 열어 둔 채
    assert cancel(security, aid).status_code == 200  # 신청자가 먼저 취소
    assert_hidden(decide(officer, aid, "approve", revision))
    assert app_row(aid).status == models.STATUS_CANCELLED
    stored = review_row(aid)
    assert stored.officer_decision is None and stored.revision == revision


def test_same_person_starts_a_new_application_after_cancelling(security):
    first = new_application(security)
    assert identify(security, first).status_code == 200
    assert cancel(security, first).status_code == 200

    security.cookies.clear()  # 다른 기기(또는 '새로 신청하기')
    second = new_application(security)
    response = identify(security, second)
    assert response.status_code == 200, response.text
    assert response.json()["resumed"] is None
    assert second != first and app_row(second).identity_json and app_row(second).status == models.STATUS_DRAFT
    assert app_row(first).status == models.STATUS_CANCELLED


def test_household_overlap_ignores_a_cancelled_application(client):
    from demo.backend.rules.doc_types import DocType
    from demo.backend.tests.test_income_review import make_application
    from demo.backend.tests.test_review_status_priority import alter_document, store_submitted

    members = [{"성명": "가상공통가구원", "생년월일": "2001-01-01"}]

    def put_members(document):
        raw = document.ocr_json
        document.ocr_json = {**raw, "fields": {**raw["fields"], "가구원목록": json.dumps(members)}}

    previous = make_application(premium=0)
    alter_document(previous, DocType.NHIS_QUALIFICATION, put_members)
    store_submitted(previous, review._run_review(previous), "FAKE-CANCELLED-000")
    current = make_application(premium=0)
    alter_document(current, DocType.NHIS_QUALIFICATION, put_members)

    linked = review._run_review(current)
    review._link_overlapping_households(current, linked)
    assert [link["application_no"] for link in linked.review_payload_json["related_applications"]] == ["FAKE-CANCELLED-000"]

    with models.get_session() as session:
        row = session.get(models.Application, previous.id)
        row.status = models.STATUS_CANCELLED
        session.add(row)
        session.commit()
    unlinked = review._run_review(current)
    review._link_overlapping_households(current, unlinked)
    assert not (unlinked.review_payload_json or {}).get("related_applications")
