"""가상 취업지원 신청만 사용해 담당자 탭과 보완 왕복을 검증한다."""
import json

from sqlmodel import select

from demo.backend import models
from demo.backend.tests.test_applicant_cancel import seeded
from demo.backend.tests.test_generic_programs import client, pdf  # noqa: F401
from demo.backend.tests.test_officer_sheet_export import listing, sheet_cells, PATH


def test_hub_lists_job_totals_but_generic_review_cannot_decide(client):
    aid = seeded(client, 1, final="PASS")
    job = next(item for item in client.get("/api/officer/postings").json()["items"] if item["builtin"])
    assert job["application_count"] == job["pending_count"] == 1
    desk = f"/api/officer/applications/{aid}"
    revision = client.get(desk).json()["revision"]
    path = f'/api/officer/programs/{job["id"]}/applications/{aid}'
    assert client.get(path).status_code == 404
    assert client.put(path + "/checks", json={"fingerprint": "0" * 64}).status_code == 404
    for decision in ("approve", "reject"):
        response = client.post(path + "/decision", json={
            "role": "province", "decision": decision, "memo": "가상 검증", "expected_revision": revision,
        })
        assert response.status_code == 404
    assert client.get(desk).json()["revision"] == revision


def test_job_queue_and_message_round_trip(client):
    aid = seeded(client, 1, final="PASS")
    seeded(client, 2, decision="reject", status=models.STATUS_DECIDED)
    seeded(client, 3, decision="approve", status=models.STATUS_DECIDED)
    with models.get_session() as db:
        app = db.get(models.Application, aid)
        app.form1_json = {**app.form1_json, "birth": {"y": "2000", "m": "1", "d": "2"},
                          "accountHolder": "합성예금주", "bankName": "최초은행", "accountNo": "000-12"}
        db.add(app)
        db.add(models.SubsidyItem(application_id=aid, item_type="photo", count_index=1,
                                  receipt_amount=18000, granted_amount=18000))
        db.commit()
    officer = f"/api/officer/applications/{aid}"
    applicant = f"/api/applications/{aid}"

    def queue(kind):
        response = client.get("/api/officer/applications", params={"program": "job_package", "queue": kind})
        assert response.status_code == 200, response.text
        return response.json()

    def detail():
        response = client.get(officer)
        assert response.status_code == 200, response.text
        return response.json()

    def request():
        response = client.post(officer + "/supplement-request", json={
            "message": "금액 또는 첨부를 확인해 주세요.", "expected_revision": detail()["revision"]})
        assert response.status_code == 200, response.text
        return client.get(applicant + "/status").json()["supplement"]

    original = detail()
    assert next(f["value"] for f in original["job_fields"] if f["key"] == "birth") == "2000-01-02"
    assert queue("applied")["queues"] == {"applied": 1, "rejected": 1, "selected": 1, "supplement": 0}
    assert queue("selected")["rows"][0]["decision"] == "approve"
    assert queue("rejected")["rows"][0]["decision"] == "reject"
    first = request()
    assert first["message"] and first["state"] == "open"
    assert queue("applied")["total"] == 0
    assert client.get("/api/officer/postings").json()["items"][0]["pending_count"] == 0
    assert queue("supplement")["rows"][0]["application_id"] == aid
    assert not any(f["key"] in {"name", "birth", "job.signature"} for f in first["fields"])
    data = {"requested_at": first["requested_at"]}
    for bad in ({"name": "다른사람"}, {"job.photo.cost": "-2"}, {"job.photo.paymentDate": "2026.02.31"}, {}):
        assert client.post(applicant + "/supplement", data={**data, "changes": json.dumps(bad)}).status_code == 400
    data["changes"] = json.dumps({"job.photo.cost": "12,000원", "address": "전주시 가상동 1",
                                  "bankName": "가상은행", "accountNo": "0012-003-04"})
    submit = client.post(applicant + "/supplement", data=data)
    assert submit.status_code == 200, submit.text
    assert client.post(applicant + "/supplement", data=data).status_code == 409
    assert queue("supplement")["total"] == 0
    row = queue("applied")["rows"][0]
    assert row["application_id"] == aid and row["supplement_state"] == "submitted"
    assert client.get("/api/officer/postings").json()["items"][0]["pending_count"] == 1
    updated = detail()
    assert updated["submitted_at"] == original["submitted_at"]
    assert updated["subsidy"]["total_granted"] == 12000
    assert len(updated["supplement"]["changes"]) == 4
    assert next(f["value"] for f in updated["job_fields"] if f["key"] == "address") == "전주시 가상동 1"
    cells, _ = sheet_cells(client.post(PATH, json=listing(client, queue="applied")).content)
    assert cells[1][4:8] == ["가상신청", "가상은행", "0012-003-04", "12000"]
    second = request()
    assert client.post(applicant + "/supplement", data=data).status_code == 409
    files = {"files": ("fake.pdf", pdf(), "application/pdf")}
    data = {"requested_at": second["requested_at"], "slot_keys": "unexpected"}
    assert client.post(applicant + "/supplement", data=data, files=files).status_code == 400
    data["slot_keys"] = "bank_account"
    result = client.post(applicant + "/supplement", data=data, files=files)
    assert result.status_code == 200, result.text
    result = detail()["supplement"]
    assert len(result["targets"]) == 1
    assert client.get(result["targets"][0]["file_url"]).content == files["files"][1]
    assert len(result["history"][0]["changes"]) == 4
    assert queue("supplement")["total"] == 0
    response = client.post(PATH, json=listing(client, queue="applied"))
    assert response.status_code == 200, response.text
    cells, raw = sheet_cells(response.content)
    assert cells[1][3:8] == ["면접사진비 1회차", "가상신청", "가상은행", "0012-003-04", "12000"]
    assert "최초은행" not in raw and "000-12" not in raw
    assert "AI 판정" not in raw and cells[1][-2:] == ["신청", "보완 제출"]
    with models.get_session() as db:
        original_form = db.get(models.Application, aid).form1_json
        assert original_form["address"].endswith("0") and original_form["accountNo"] == "000-12"
        assert len(db.exec(select(models.Application)).all()) == 3


def test_only_abstract_requires_ocr(client, monkeypatch):
    from demo.backend.api import common, documents
    from demo.backend.upload_assessment import reads_document

    aid = client.post("/api/applications", json={"program_code": "job_package"}).json()["id"]
    path = f"/api/applications/{aid}"
    items = [{"item_type": kind, "count": 1} for kind in ("interview", "certificate", "photo")]
    assert client.post(path + "/subsidy-items", json={"items": items}).status_code == 200
    with models.get_session() as session:
        checklist = common.checklist_for(session.get(models.Application, aid))
        assert [req.slot_key for req in checklist if req.upload and reads_document(req)] == ["resident_abstract"]

    def unexpected(*args, **kwargs):
        raise AssertionError("manual evidence must not enter OCR")

    monkeypatch.setattr(documents, "read_document", unexpected)
    for slot in ["interview_1_confirmation", "photo_1_photo", "certificate_1_exam"]:
        def upload(body):
            return client.post(path + "/documents", data={"slot_key": slot},
                               files={"file": ("fake.pdf", body, "application/pdf")})
        assert upload(b"invalid").status_code == 400
        response = upload(pdf())
        assert response.status_code == 200, response.text
        with models.get_session() as session:
            doc = session.get(models.Document, response.json()["document_id"])
            assert doc.ocr_json["tier"] == "manual_evidence"
            assert not doc.ocr_json.get("fields")
