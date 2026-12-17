"""Synthetic officer corrections of OCR-read values (12-17, 도청 회의 요청).

- A correction is appended to Review.field_corrections_json through the Review CAS (428/409).
- The original reading (Document.ocr_json), document verdicts, scores, the officer decision and the
  application status never change; the detail response shows the corrected value next to `extracted`.
- Only one-line values can be corrected; structured readings (tables, lists) are refused.
- Applicant responses never carry the officer-side corrections.
"""
import json

from sqlmodel import select

from demo.backend import models
from demo.backend.tests.test_access_control import new_application, security  # noqa: F401  (pytest fixture)
from demo.backend.tests.test_officer_forms_access import officer_client, submitted

PATH = "/api/officer/applications/{aid}/field-correction"
SYNTHETIC_FIELDS = {
    "성명": "가상인물",
    "주소": "전북특별자치도 전주시 합성로 1, 101동 1001호",
    "발급일": "",
    "가입이력": json.dumps([{"구분": "직장", "취득일": "2026-01-02"}], ensure_ascii=False),
    "본인여부": "true",
}


def seed_fields(aid: int) -> int:
    """Put synthetic one-line and structured readings on the first document of the application."""
    with models.get_session() as session:
        document = session.exec(
            select(models.Document).where(models.Document.application_id == aid).order_by(models.Document.id)
        ).first()
        document.ocr_json = {**(document.ocr_json or {}), "fields": dict(SYNTHETIC_FIELDS)}
        session.add(document)
        session.commit()
        return document.id


def detail(officer, aid, role="city"):
    response = officer.get(f"/api/officer/applications/{aid}?role={role}")
    assert response.status_code == 200, response.text
    return response.json()


def doc_view(data, document_id):
    return next(doc for doc in data["documents"] if doc["document_id"] == document_id)


def correct(officer, aid, body):
    return officer.post(PATH.format(aid=aid), json=body)


def snapshot(aid):
    with models.get_session() as session:
        review = session.exec(select(models.Review).where(models.Review.application_id == aid)).first()
        app = session.get(models.Application, aid)
        documents = session.exec(select(models.Document).where(models.Document.application_id == aid)).all()
        return {
            "status": app.status,
            "review": {k: v for k, v in review.model_dump(mode="json").items()
                       if k not in {"revision", "field_corrections_json"}},
            "documents": [d.model_dump(mode="json") for d in documents],
            "revision": review.revision,
            "entries": list(review.field_corrections_json or []),
        }


def test_correction_is_recorded_and_shown_without_changing_reading_or_verdicts(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    officer = officer_client()
    data = detail(officer, aid)
    assert all(doc["corrections"] == {} for doc in data["documents"])
    before = snapshot(aid)

    saved = correct(officer, aid, {"expected_revision": data["revision"], "role": "city",
                                   "document_id": document_id, "field": "성명", "value": "  가상 인물\n"})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["revision"] == data["revision"] + 1
    assert body["correction"]["value"] == "가상 인물"
    assert body["correction"]["original"] == "가상인물"
    assert body["correction"]["role"] == "city" and body["correction"]["role_name"]

    after = detail(officer, aid)
    view = doc_view(after, document_id)
    assert view["extracted"]["성명"] == "가상인물"
    assert view["corrections"]["성명"]["value"] == "가상 인물"
    assert view["status"] == doc_view(data, document_id)["status"]
    assert view["findings"] == doc_view(data, document_id)["findings"]
    assert after["score_sheet"] == data["score_sheet"]
    assert after["ai"]["final_status"] == data["ai"]["final_status"]
    assert after["decision"] == data["decision"]
    now = snapshot(aid)
    assert now["status"] == before["status"]
    assert now["review"] == before["review"]
    assert now["documents"] == before["documents"]
    assert now["revision"] == before["revision"] + 1
    assert [entry["field"] for entry in now["entries"]] == ["성명"]


def test_unread_value_can_be_filled_and_revert_keeps_history(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    officer = officer_client()
    revision = detail(officer, aid)["revision"]
    filled = correct(officer, aid, {"expected_revision": revision, "role": "town",
                                    "document_id": document_id, "field": "발급일", "value": "2026-12-15"})
    assert filled.status_code == 200, filled.text
    assert filled.json()["correction"]["original"] is None
    again = correct(officer, aid, {"expected_revision": filled.json()["revision"], "role": "province",
                                   "document_id": document_id, "field": "발급일", "value": "2026-12-16"})
    assert again.status_code == 200, again.text
    assert again.json()["correction"]["value"] == "2026-12-16"
    reverted = correct(officer, aid, {"expected_revision": again.json()["revision"], "role": "province",
                                      "document_id": document_id, "field": "발급일", "value": None})
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["correction"] is None
    assert doc_view(detail(officer, aid), document_id)["corrections"] == {}
    entries = snapshot(aid)["entries"]
    assert [(e["value"], e["role"]) for e in entries] == [("2026-12-15", "town"), ("2026-12-16", "province"), (None, "province")]
    nothing = correct(officer, aid, {"expected_revision": reverted.json()["revision"], "role": "province",
                                     "document_id": document_id, "field": "발급일", "value": None})
    assert nothing.status_code == 400


def test_revision_is_required_and_stale_saves_change_nothing(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    officer = officer_client()
    revision = detail(officer, aid)["revision"]
    body = {"role": "city", "document_id": document_id, "field": "주소", "value": "전북특별자치도 전주시 합성로 1"}
    before = snapshot(aid)
    assert correct(officer, aid, body).status_code == 428
    stale = correct(officer, aid, {**body, "expected_revision": revision + 3})
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "REVIEW_REVISION_CONFLICT"
    assert snapshot(aid) == before


def foreign_document(client) -> int:
    """A synthetic document row that belongs to another (draft) application."""
    other = new_application(client)
    with models.get_session() as session:
        row = models.Document(application_id=other, slot_key="synthetic", file_path="synthetic.pdf", file_format="pdf",
                              ocr_json={"fields": {"성명": "가상인물"}})
        session.add(row)
        session.commit()
        return row.id


def test_structured_unknown_foreign_and_unchanged_values_are_refused(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    other_document = foreign_document(security)
    officer = officer_client()
    revision = detail(officer, aid)["revision"]
    base = {"expected_revision": revision, "role": "city", "document_id": document_id}
    assert correct(officer, aid, {**base, "field": "가입이력", "value": "직장"}).status_code == 400
    assert correct(officer, aid, {**base, "field": "본인여부", "value": "아니오"}).status_code == 400
    assert correct(officer, aid, {**base, "field": "없는칸", "value": "값"}).status_code == 400
    assert correct(officer, aid, {**base, "field": "성명", "value": "가상인물"}).status_code == 400
    assert correct(officer, aid, {**base, "field": "성명", "value": "   "}).status_code == 400
    assert correct(officer, aid, {**base, "field": "성명", "value": "가" * 201}).status_code == 422
    assert correct(officer, aid, {**base, "field": "성명", "value": "값", "extra": 1}).status_code == 422
    assert correct(officer, aid, {**base, "role": "nobody", "field": "성명", "value": "값"}).status_code == 400
    assert correct(officer, aid, {**base, "document_id": other_document, "field": "성명", "value": "값"}).status_code == 404
    assert correct(officer, 999_999, {**base, "field": "성명", "value": "값"}).status_code == 404
    assert snapshot(aid)["entries"] == []


def test_resident_number_shapes_are_masked_when_stored_and_shown(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    officer = officer_client()
    revision = detail(officer, aid)["revision"]
    synthetic = "900101-1234567"
    saved = correct(officer, aid, {"expected_revision": revision, "role": "city",
                                   "document_id": document_id, "field": "성명", "value": f"가상 {synthetic}"})
    assert saved.status_code == 200, saved.text
    assert "1234567" not in saved.text
    assert "1234567" not in json.dumps(snapshot(aid)["entries"], ensure_ascii=False)
    assert "1234567" not in json.dumps(detail(officer, aid), ensure_ascii=False)


def test_login_is_required_and_applicant_responses_never_carry_corrections(security):
    aid = submitted(security)
    document_id = seed_fields(aid)
    officer = officer_client()
    revision = detail(officer, aid)["revision"]
    marker = "합성수정표시값"
    anonymous = officer.__class__(officer.app)
    assert correct(anonymous, aid, {"expected_revision": revision, "role": "city", "document_id": document_id,
                                    "field": "성명", "value": marker}).status_code == 401
    saved = correct(officer, aid, {"expected_revision": revision, "role": "city", "document_id": document_id,
                                   "field": "성명", "value": marker})
    assert saved.status_code == 200, saved.text
    for path in (f"/api/applications/{aid}", f"/api/applications/{aid}/status"):
        response = security.get(path)
        assert response.status_code == 200, response.text
        assert marker not in response.text
        assert "field_corrections" not in response.text
