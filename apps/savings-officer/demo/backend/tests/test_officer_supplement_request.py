"""Synthetic officer supplement requests for 두배적금 (bundle B1, contract 보완_계약.md).

- Default criteria keep 두배적금 without supplements; only a newer criteria version enables it.
- A request stores targets, time, role and deadline through the Review CAS (428/409) and never
  changes the application status or the officer decision.
- Applicant responses never carry the officer-side request columns.
"""
from datetime import datetime, timedelta

import pytest

from demo.backend import models
from demo.backend.rules.criteria import latest, read_criteria
from demo.backend.rules.supplement import STATE_EXPIRED, STATE_OPEN, STATE_SUBMITTED, supplement_state
from demo.backend.tests.test_access_control import security  # noqa: F401  (pytest fixture)
from demo.backend.tests.test_officer_forms_access import officer_client, submitted

PATH = "/api/officer/applications/{aid}/supplement-request"


def enable_supplement(aid: int, days: int = 7) -> None:
    current = latest("double_savings")
    row = models.ProgramCriteriaVersion(
        program_code="double_savings", version=current.version + 1, changed_role="province",
        criteria_json={**read_criteria(current), "supplement": {"allowed": True, "days": days}})
    with models.get_session() as session:
        session.add(row)
        app = session.get(models.Application, aid)
        app.criteria_version = row.version
        session.add(app)
        session.commit()


def detail(officer, aid, role="city"):
    response = officer.get(f"/api/officer/applications/{aid}?role={role}")
    assert response.status_code == 200, response.text
    return response.json()


def two_targets(data):
    slots = [doc["slot_key"] for doc in data["documents"]][:2]
    assert len(slots) == 2
    return [{"slot_key": slot, "reason": f"합성 보완 사유 {index}"} for index, slot in enumerate(slots, 1)]


def request(officer, aid, body):
    return officer.post(PATH.format(aid=aid), json=body)


def review_row(aid):
    with models.get_session() as session:
        from sqlmodel import select
        return session.exec(select(models.Review).where(models.Review.application_id == aid)).first()


def test_default_double_savings_criteria_refuse_and_keep_the_no_supplement_view(security):
    aid = submitted(security)
    officer = officer_client()
    data = detail(officer, aid)
    assert data["supplement"] is None
    assert data["supplement_policy"]["allowed"] is False
    assert data["supplement_policy"]["trigger"] == "officer"
    assert data["supplement_policy"]["can_request"] is False
    response = request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "SUPPLEMENT_NOT_ALLOWED"
    assert review_row(aid).supplement_requested_at is None


def test_province_supplement_settings_preserve_existing_cases_and_block_stale_save(security):
    aid = submitted(security)
    officer = officer_client()
    url = "/api/officer/programs/double_savings/criteria?role="
    before = officer.get(url + "province").json()["current"]
    body = {**before, "supplement": {"allowed": True, "days": 7}}
    assert officer.put(url + "city", json=body).status_code == 403
    saved = officer.put(url + "province", json=body)
    assert saved.status_code == 200, saved.text
    after = saved.json()
    assert after["version"] == before["version"] + 1
    assert after["supplement"]["allowed"] and after["supplement"]["days"] == 7
    for key in before.keys() - {"version", "changed_at", "changed_role", "supplement"}:
        assert after[key] == before[key]
    assert officer.put(url + "province", json=before).status_code == 409
    assert not detail(officer, aid)["supplement_policy"]["allowed"]


def test_enabled_request_stores_targets_deadline_and_advances_revision_only(security):
    aid = submitted(security)
    enable_supplement(aid, days=7)
    officer = officer_client()
    data = detail(officer, aid)
    assert data["supplement_policy"] == {**data["supplement_policy"], "allowed": True, "days": 7, "can_request": True}
    before = review_row(aid)
    with models.get_session() as session:
        status_before = session.get(models.Application, aid).status
    started = datetime.now()
    response = request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["revision"] == data["revision"] + 1
    after = review_row(aid)
    assert after.revision == before.revision + 1
    assert after.supplement_requested_role == "city"
    assert started <= after.supplement_requested_at <= datetime.now()
    assert timedelta(days=7) - timedelta(seconds=5) <= after.supplement_deadline - after.supplement_requested_at <= timedelta(days=7)
    assert [t["reason"] for t in after.supplement_targets_json] == ["합성 보완 사유 1", "합성 보완 사유 2"]
    assert after.officer_decision == before.officer_decision and after.officer_memo == before.officer_memo
    assert after.final_status == before.final_status
    with models.get_session() as session:
        assert session.get(models.Application, aid).status == status_before
    assert supplement_state(after) == STATE_OPEN
    view = detail(officer, aid)["supplement"]
    assert view["state"] == STATE_OPEN and view["days"] == 7 and view["days_note"] == "데모 추정치"
    assert [t["label"] for t in view["targets"]] and all(t["reason"] for t in view["targets"])
    rows = officer.get("/api/officer/applications?program=double_savings&role=province&page_size=200").json()["rows"]
    row = next(r for r in rows if r["application_id"] == aid)
    assert row["supplement_state"] == STATE_OPEN and row["supplement_deadline"]


def test_revision_role_and_target_validation(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    data = detail(officer, aid)
    targets = two_targets(data)
    assert request(officer, aid, {"role": "city", "targets": targets}).status_code == 428
    assert request(officer, aid, {"expected_revision": data["revision"] + 5, "role": "city", "targets": targets}).status_code == 409
    for role, status in (("province", 403), ("town", 403), ("mayor", 400)):
        assert request(officer, aid, {"expected_revision": data["revision"], "role": role, "targets": targets}).status_code == status
    bad_targets = (
        [],
        [targets[0], targets[0]],
        [{"slot_key": "FAKE_unknown_slot", "reason": "합성"}],
        [{"slot_key": targets[0]["slot_key"], "reason": "   "}],
        [{"slot_key": targets[0]["slot_key"], "reason": "가" * 301}],
        [{"slot_key": f"{targets[0]['slot_key']}", "reason": "합성"}] * 11,
    )
    for bad in bad_targets:
        response = request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": bad})
        assert response.status_code == 400, (bad, response.text)
    assert request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": targets, "extra": 1}).status_code == 422
    assert review_row(aid).supplement_requested_at is None
    assert review_row(aid).revision == data["revision"]


def test_open_request_blocks_a_second_request(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    data = detail(officer, aid)
    first = request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)})
    assert first.status_code == 200
    assert detail(officer, aid)["supplement_policy"]["can_request"] is False
    again = request(officer, aid, {"expected_revision": first.json()["revision"], "role": "city", "targets": two_targets(data)})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "SUPPLEMENT_ALREADY_OPEN"


def test_hold_keeps_requests_possible_and_final_decision_blocks_them(security):
    # One synthetic application per test: the review parent guard forbids reusing its number.
    other = submitted(security)
    enable_supplement(other)
    officer = officer_client()
    data = detail(officer, other)
    hold = officer.post(f"/api/officer/applications/{other}/decision",
                        json={"expected_revision": data["revision"], "role": "city", "decision": "hold", "memo": ""})
    assert hold.status_code == 200
    data = detail(officer, other)
    assert data["supplement_policy"]["can_request"] is True
    approve = officer.post(f"/api/officer/applications/{other}/decision",
                           json={"expected_revision": data["revision"], "role": "city", "decision": "approve", "memo": ""})
    assert approve.status_code == 200
    data = detail(officer, other)
    assert data["supplement_policy"]["can_request"] is False
    blocked = request(officer, other, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)})
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "SUPPLEMENT_AFTER_DECISION"


@pytest.mark.parametrize("finished", [STATE_SUBMITTED, STATE_EXPIRED])
def test_new_request_after_submission_or_expiry_keeps_history(security, finished):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    data = detail(officer, aid)
    assert request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)}).status_code == 200
    with models.get_session() as session:
        from sqlmodel import select
        row = session.exec(select(models.Review).where(models.Review.application_id == aid)).first()
        if finished == STATE_SUBMITTED:
            row.supplement_submitted_at = datetime.now()
        else:
            row.supplement_deadline = datetime.now() - timedelta(minutes=1)
        session.add(row)
        session.commit()
    assert supplement_state(review_row(aid)) == finished
    data = detail(officer, aid)
    assert data["supplement"]["state"] == finished
    response = request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)[:1]})
    assert response.status_code == 200, response.text
    after = review_row(aid)
    assert supplement_state(after) == STATE_OPEN and after.supplement_submitted_at is None
    assert len(after.supplement_history_json) == 1
    assert len(after.supplement_history_json[0]["targets"]) == 2


def test_legacy_review_table_gains_null_supplement_columns_and_keeps_values(tmp_path, monkeypatch):
    """The live demo DB gets these columns at startup (_add_missing_columns); existing rows stay as they were."""
    from sqlalchemy import create_engine
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    monkeypatch.setattr(models, "engine", engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE review (id INTEGER PRIMARY KEY, application_id INTEGER, final_status TEXT, "
                                   "supplement_deadline DATETIME, officer_decision TEXT, officer_memo TEXT)")
        connection.exec_driver_sql("INSERT INTO review VALUES (1, 10, 'NEEDS_REVIEW', NULL, 'hold', 'synthetic legacy memo')")
    for _ in range(2):
        models._add_missing_columns()
    with engine.connect() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(review)")}
        assert {"supplement_targets_json", "supplement_requested_at", "supplement_requested_role",
                "supplement_submitted_at", "supplement_history_json"} <= columns
        assert connection.exec_driver_sql(
            "SELECT final_status, officer_decision, officer_memo, revision, supplement_requested_at, supplement_targets_json, "
            "supplement_history_json FROM review").one() == ("NEEDS_REVIEW", "hold", "synthetic legacy memo", 1, None, None, None)
    engine.dispose()


def test_applicant_responses_never_carry_officer_request_columns(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    data = detail(officer, aid)
    assert request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)}).status_code == 200
    for path in (f"/api/applications/{aid}", f"/api/applications/{aid}/status"):
        response = security.get(path)
        assert response.status_code == 200, response.text
        if path.endswith("/status"):
            supplement = response.json()["supplement"]
            assert [t["reason"] for t in supplement["targets"]] == ["합성 보완 사유 1", "합성 보완 사유 2"]
            assert all(set(t) == {"label", "slot_key", "reason"} for t in supplement["targets"])
        for private in ("supplement_targets_json", "supplement_requested_role", "supplement_history_json"):
            assert private not in response.text, (path, private)


def test_only_requested_originals_can_be_submitted_after_intake_closes(security):
    import pymupdf
    from sqlmodel import select
    from demo.backend.api.intake import current_intake

    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    path = f"/api/applications/{aid}"
    data = detail(officer, aid)
    targets = two_targets(data)
    keys = [t["slot_key"] for t in targets]
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((20, 20), "TEST SUPPLEMENT")
        content = pdf.tobytes()

    def upload(at, slots=keys, payload=content, client=security):
        return client.post(path + "/supplement", data={"slot_keys": slots, "requested_at": at},
                           files=[("files", ("FAKE.pdf", payload, "application/pdf")) for _ in slots])

    assert security.get(path + "/status").json()["supplement"] is None
    assert upload("before").status_code == 409
    with models.get_session() as session:
        now = datetime.now()
        session.add(models.SavingsIntakeVersion(version=1, enabled=True, starts_at=now-timedelta(days=4),
                                                ends_at=now-timedelta(days=2), changed_at=now, changed_by="FAKE"))
        session.commit()
    assert current_intake()["phase"] == "closed"
    assert request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": targets}).status_code == 200
    status = security.get(path + "/status").json()["supplement"]
    stamp = status["requested_at"]
    assert status["state"] == "open" and status["days_left"] == 7
    assert upload(stamp, client=officer).status_code == 403
    assert upload(stamp, keys[:1]).status_code == 400
    assert upload(stamp, [keys[0], "other"]).status_code == 400
    assert upload(stamp, [keys[0], keys[0]]).status_code == 400
    assert upload(stamp, payload=b"bad file").status_code == 400
    assert upload("stale").status_code == 409
    assert security.post(path + "/documents", data={"slot_key": keys[0]},
                         files={"file": ("FAKE.pdf", content, "application/pdf")}).status_code == 409
    with models.get_session() as session:
        assert not session.exec(select(models.SupplementFile)).all()
    result = upload(stamp)
    assert result.status_code == 200, result.text
    assert upload(stamp).status_code == 409
    public = security.get(path + "/status").json()["supplement"]
    assert public["state"] == "submitted" and "file_url" not in str(public)
    done = detail(officer, aid)
    assert done["revision"] == data["revision"] + 2
    assert done["decision"] == data["decision"] and done["documents"] == data["documents"]
    for target in done["supplement"]["targets"]:
        url = target["file_url"]
        original = officer.get(url)
        assert original.content == content and original.headers["content-disposition"] == "inline"
        assert security.get(url).status_code == 401
        assert officer.get(url.replace(f"/{aid}/", "/9999/")).status_code == 404
    assert request(officer, aid, {"expected_revision": done["revision"], "role": "city", "targets": targets}).status_code == 200
    assert upload(stamp).status_code == 409
    latest = security.get(path + "/status").json()["supplement"]
    assert latest["state"] == "open" and latest["requested_at"] != stamp
    with models.get_session() as session:
        row = session.exec(select(models.Review).where(models.Review.application_id == aid)).one()
        assert row.supplement_history_json[0]["targets"][0]["file_id"]
        row.supplement_deadline = datetime.now() - timedelta(seconds=1)
        session.add(row)
        session.commit()
    assert upload(latest["requested_at"]).status_code == 409
    assert security.get(path + "/status").json()["supplement"]["state"] == "expired"
