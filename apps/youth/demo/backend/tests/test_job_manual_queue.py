"""가상 취업지원 신청만 사용해 담당자 탭과 보완 왕복을 검증한다."""
import json
from datetime import datetime, timedelta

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
    assert next(f["value"] for f in original["job_fields"] if f["key"] == "job.photo.cost") == "18,000원"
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
    for bad in ({"name": "다른사람"}, {"job.photo.cost": "-2"}, {"job.photo.cost": "18000"},
                {"job.photo.paymentDate": "2026.02.31"}, {}):
        assert client.post(applicant + "/supplement", data={**data, "changes": json.dumps(bad)}).status_code == 400
    data["changes"] = json.dumps({"job.photo.cost": "12,000원", "address": "전주시 가상동 1",
                                  "bankName": "가상은행", "accountNo": "0012-003-04"})
    submit = client.post(applicant + "/supplement", data=data)
    assert submit.status_code == 200, submit.text
    assert client.post(applicant + "/supplement", data=data).status_code == 409
    assert queue("applied")["total"] == 0
    row = queue("supplement")["rows"][0]
    assert row["application_id"] == aid and row["supplement_state"] == "submitted"
    for tab in ("applied", "selected", "supplement", "rejected"):
        assert queue(tab)["supplement_counts"] == {"open": 0, "submitted": 1, "expired": 0}
    filtered = client.get("/api/officer/applications", params={
        "program": "job_package", "queue": "applied", "q": "없는신청인"})
    assert sum(filtered.json()["supplement_counts"].values()) == 0
    assert client.get("/api/officer/postings").json()["items"][0]["pending_count"] == 1
    updated = detail()
    assert updated["job_queue"] == "supplement"
    assert updated["submitted_at"] == original["submitted_at"]
    assert updated["subsidy"]["total_granted"] == 12000
    assert len(updated["supplement"]["changes"]) == 4
    cost = next(c for c in updated["supplement"]["changes"] if c["key"] == "job.photo.cost")
    assert (cost["before"], cost["after"]) == ("18,000원", "12,000원")
    assert {c["key"] for c in updated["supplement"]["changes"]} == {"address", "accountNo", "bankName", "job.photo.cost"}
    assert next(f["value"] for f in updated["job_fields"] if f["key"] == "address") == "전주시 가상동 1"
    cells, _ = sheet_cells(client.post(PATH, json=listing(client, queue="supplement")).content)
    assert cells[1][4:8] == ["가상신청", "가상은행", "0012-003-04", "12000"]
    second = request()
    assert next(f["value"] for f in second["fields"] if f["key"] == "job.photo.cost") == "12,000원"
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
    assert queue("supplement")["total"] == 1
    response = client.post(PATH, json=listing(client, queue="supplement", supplement_status="submitted"))
    assert response.status_code == 200, response.text
    cells, raw = sheet_cells(response.content)
    assert cells[1][3:8] == ["면접사진비 1회차", "가상신청", "가상은행", "0012-003-04", "12000"]
    assert "최초은행" not in raw and "000-12" not in raw
    assert "AI 판정" not in raw and cells[1][-2:] == ["보완요청", "보완 제출"]
    with models.get_session() as db:
        original_form = db.get(models.Application, aid).form1_json
        assert original_form["address"].endswith("0") and original_form["accountNo"] == "000-12"
        assert len(db.exec(select(models.Application)).all()) == 3

    assert client.post(officer + "/decision", json={
        "role": "province", "decision": "approve", "memo": "검토 완료",
        "expected_revision": detail()["revision"]}).status_code == 200
    assert detail()["job_queue"] == "selected" and queue("supplement")["total"] == 0
    assert queue("selected")["supplement_counts"]["submitted"] == 0
    assert client.post(officer + "/reopen", json={
        "role": "province", "reason": "재검토", "expected_revision": detail()["revision"]}).status_code == 200
    reopened = detail()
    assert reopened["job_queue"] == "applied" and reopened["supplement"] is None
    assert reopened["closed_supplement_history"][0]["targets"][0]["file_url"] == result["targets"][0]["file_url"]
    assert next(f["value"] for f in reopened["job_fields"] if f["key"] == "bankName") == "가상은행"


def test_supplement_filter_before_paging_and_sheet_scope(client):
    ids = [seeded(client, i, final="PASS") for i in range(1, 6)]
    path = "/api/officer/applications"
    for aid in ids[:4]:
        assert client.post(f"{path}/{aid}/supplement-request", json={
            "message": "주소 확인", "expected_revision": 1}).status_code == 200
    with models.get_session() as db:
        row = db.exec(select(models.Review).where(models.Review.application_id == ids[1])).one()
        row.supplement_deadline = datetime.now() - timedelta(minutes=1)
        db.add(row)
        db.commit()
    applicant = f"/api/applications/{ids[2]}"
    status = client.get(applicant + "/status").json()
    assert client.post(applicant + "/supplement", data={
        "requested_at": status["supplement"]["requested_at"],
        "changes": json.dumps({"address": "전주시 가상동 2"})}).status_code == 200
    assert client.get(applicant + "/status").json()["first_come"]["position"] == status["first_come"]["position"]
    base = dict(program="job_package", queue="supplement", role="city", region="전주시",
                q="가상신청", submitted_from="2026-11-01", submitted_to="2026-11-01")
    for state, expected in [("open", [ids[0], ids[3]]), ("expired", [ids[1]]), ("submitted", [ids[2]])]:
        data = client.get(path, params={**base, "supplement_status": state}).json()
        assert data["queues"]["supplement"] == 4
        assert data["supplement_counts"] == {"open": 2, "expired": 1, "submitted": 1}
        assert [r["application_id"] for r in data["rows"]] == expected
        assert data["filters"]["applied"]["supplement_status"] == state
    for invalid in ({"supplement_status": "unknown"}, {"queue": "applied", "supplement_status": "open"}):
        assert client.get(path, params={**base, **invalid}).status_code == 400
    filters = dict(**base, supplement_status="open", page=2, page_size=1)
    for all_statuses, count in [(False, 2), (True, 5)]:
        body = listing(client, **filters, all_statuses=all_statuses)
        assert body["visible"][0]["application_id"] == ids[3] and body["total"] == 2
        cells, _ = sheet_cells(client.post(PATH, json=body).content)
        assert len(cells) == count + 1
        assert client.post(PATH, json={**body, "supplement_status": "expired"}).status_code == 409
    assert client.post(f"{path}/{ids[2]}/decision", json={
        "role": "province", "decision": "reject", "memo": "가상 검토", "notice": "반려 예시",
        "expected_revision": client.get(f"{path}/{ids[2]}").json()["revision"]}).status_code == 200
    assert client.get(f"{path}/{ids[2]}").json()["job_queue"] == "rejected"
    assert client.get(path, params=base).json()["supplement_counts"]["submitted"] == 0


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
