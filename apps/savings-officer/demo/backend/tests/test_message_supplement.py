"""Message requests, synthetic submitted data, real owner/officer boundary and review engine."""
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from demo.backend import models
from demo.backend.api import common, documents, review
from demo.backend.main import app
from demo.backend.tests.test_access_control import security  # noqa: F401
from demo.backend.tests.test_officer_forms_access import submitted, officer_client
from demo.backend.tests.test_officer_supplement_request import enable_supplement, detail, request, review_row
from demo.backend.tests.test_submitted_document_immutability import pdf

MESSAGE = "가구원 수를 확인해 주세요."
SLOT = "resident_abstract"


def send(officer, aid, **kwargs):
    return request(officer, aid, {"expected_revision": review_row(aid).revision, "role": "city",
                                 "message": MESSAGE, **kwargs})


@pytest.fixture
def opened(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    assert send(officer, aid).status_code == 200
    url = f"/api/applications/{aid}"
    info = security.get(url + "/status").json()["supplement"]
    assert info["message"] == MESSAGE and info["targets"] == [] and info["state"] == "open"
    return aid, officer, url, info["requested_at"]


def submit(client, url, at, patch=None, slots=()):
    data = {"requested_at": at, "form_changes": json.dumps(patch or {})}
    if slots:
        data.update(slot_keys=list(slots), issue_dates=["2026-03-03"] * len(slots))
    return client.post(url + "/supplement", data=data,
                       files=[("files", ("test.pdf", pdf("SYNTHETIC"), "application/pdf")) for _ in slots])


def test_message_contract(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    for message in ("   ", "가" * 301):
        assert send(officer, aid, message=message).status_code == 400
    assert send(officer, aid, targets=[{"slot_key": SLOT, "reason": "혼합"}]).status_code == 400
    assert send(officer, aid, role="province").status_code == 403
    assert send(officer, aid).status_code == 200
    assert send(officer, aid).status_code == 409


def test_form_only_rejudges_once_and_keeps_history(security, opened, monkeypatch):
    aid, officer, url, at = opened
    before = review_row(aid)
    original = common.load_application(aid)
    docs = [d.model_dump() for d in common.list_documents(aid)]
    monkeypatch.setattr(documents, "assess_upload", lambda *a, **kw: pytest.fail("unexpected OCR"))
    response = submit(security, url, at, {"householdSize": "2인"})
    assert response.json() == {"state": "submitted"}, response.text
    after = review_row(aid)
    assert after.id == before.id and after.revision == before.revision + 1
    assert any(r["code"] == "APPLICATION_HOUSEHOLD_SIZE_DIFFERS" for r in after.review_payload_json["reasons"])
    assert after.supplement_targets_json[0]["prior_review"]["score_json"] == before.score_json
    updated = common.load_application(aid)
    assert updated.form1_json["householdSize"] == "2인"
    assert updated.submitted_at == original.submitted_at
    assert updated.written_forms_archive_path == original.written_forms_archive_path
    assert [d.model_dump() for d in common.list_documents(aid)] == docs
    assert submit(security, url, at, {"householdSize": "1인"}).status_code == 409
    public = security.get(url + "/status").json()["supplement"]
    assert public["state"] == "submitted"
    assert not {"prior_review", "changes", "score", "history", "previous", "rejudged"} & public.keys()
    visible = detail(officer, aid)["supplement"]
    assert visible["changes"][0]["after"] == "2인" and "prior_review" not in visible
    assert send(officer, aid).status_code == 200
    assert detail(officer, aid)["supplement"]["history"][0]["changes"] == visible["changes"]
    assert submit(security, url, at, {"householdSize": "1인"}).status_code == 409
    new_at = security.get(url + "/status").json()["supplement"]["requested_at"]
    assert submit(security, url, new_at, {"householdSize": "1인"}).status_code == 200
    assert not any(r["code"] == "APPLICATION_HOUSEHOLD_SIZE_DIFFERS"
                   for r in review_row(aid).review_payload_json["reasons"])


def test_invalid_edits_do_not_consume_request(security, opened):
    aid, _, url, at = opened
    before = review_row(aid)
    assert submit(TestClient(app), url, at, {"address": "test"}).status_code in (401, 403, 404)
    for patch in ({}, {"name": "변경"}, {"birth": "2000-01-01"}, {"mobile": "01000000000"},
                  {"email": "bad"}, {"address": ""}, {"transferIn": "1900-01-01"}, {"employedAt": "2026-02-30"},
                  {"householdSize": "50"}, {"householdSize": "10인 이상"}, {"signature": "bad"}):
        assert submit(security, url, at, patch).status_code == 400, patch
    for slots in (("auto",), (SLOT, SLOT)):
        assert submit(security, url, at, slots=slots).status_code == 400
    assert before.revision == review_row(aid).revision
    with models.get_session() as s:
        row = s.exec(select(models.Review).where(models.Review.application_id == aid)).one()
        row.supplement_deadline = datetime.now() - timedelta(seconds=1)
        s.add(row)
        s.commit()
    assert submit(security, url, at, {"householdSize": "2인"}).status_code == 409


@pytest.mark.parametrize("mixed", [False, True])
def test_optional_file_and_atomic_rollback(security, opened, monkeypatch, mixed):
    aid, officer, url, at = opened
    previous = review_row(aid)
    original = common.load_application(aid)
    old = {d.slot_key: d.id for d in common.list_documents(aid)}
    patch = {"householdSize": "2인"} if mixed else {}
    with monkeypatch.context() as m:
        def fail(_):
            raise RuntimeError("test rollback")
        m.setattr(review, "rejudged_values", fail)
        with pytest.raises(RuntimeError, match="test rollback"):
            submit(security, url, at, patch, [SLOT])
    assert common.load_application(aid).form1_json == original.form1_json
    assert review_row(aid).revision == previous.revision
    assert {d.slot_key: d.id for d in common.list_documents(aid)} == old
    assert not list(documents.DOCUMENTS.rglob("test.pdf"))
    response = submit(security, url, at, patch, [SLOT])
    assert response.status_code == 200, response.text
    current = {d.slot_key: d.id for d in common.list_documents(aid)}
    assert current.pop(SLOT) != old.pop(SLOT) and current == old
    assert review_row(aid).revision == previous.revision + 1
    changes = detail(officer, aid)["supplement"]["changes"]
    assert len(changes) == 1 + int(mixed)
    before, after = changes[-1]["before_urls"][0], changes[-1]["after_url"]
    assert officer.get(before).content != officer.get(after).content
    for path in (before, after):
        assert officer.get(path).content.startswith(b"%PDF")
        assert security.get(path).status_code == 401
        assert officer.get(path.replace(f"/{aid}/", "/9999/")).status_code == 404
    assert "supplement-files" not in security.get(url + "/status").text
    assert "prior_documents" not in security.get(url + "/status").text
