"""Synthetic Form 6 score overrides, access, audit trail and ranking."""
import json

import pytest
from sqlmodel import select

from demo.backend import models
from demo.backend.api import officer, review
from demo.backend.officer_summary import summary_payload
from demo.backend.tests.test_access_control import security  # noqa: F401
from demo.backend.tests.test_officer_field_correction import detail, snapshot
from demo.backend.tests.test_officer_forms_access import officer_client, submitted


def request(aid, data):
    original = {i["key"]: i["score"] for i in data["score_sheet"]["items"]}
    points = {**original, "income": 28 if original["income"] != 28 else 40}
    return f"/api/officer/applications/{aid}/score-correction", {
        "points": points, "reason": "합성배점정정", "role": "city", "expected_revision": data["revision"]}


@pytest.mark.parametrize("role", ["town", "city", "province"])
def test_roles_can_correct_and_revert_without_editing_evidence(security, role):
    aid, client = submitted(security), officer_client()
    initial = detail(client, aid)
    before = snapshot(aid)
    url, body = request(aid, initial)
    body["role"] = role
    saved = client.post(url, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == initial["revision"] + 1
    assert client.post(url, json=body).status_code == 409
    after = detail(client, aid)
    adjustment = after["score_adjustment"]
    assert adjustment["points"] == body["points"]
    assert adjustment["history"][0]["reason"] == body["reason"]
    assert after["score_sheet"] == initial["score_sheet"]
    assert after["decision"] == initial["decision"] and after["ai"] == initial["ai"]
    assert body["reason"] not in json.dumps(summary_payload(after), ensure_ascii=False)
    recorded = snapshot(aid)
    assert recorded["entries"][-1]["role"] == role
    for key in ("status", "review", "documents"):
        assert before[key] == recorded[key]
    with models.get_session() as s:
        row = s.exec(select(models.Review).where(models.Review.application_id == aid)).one()
        entry = officer.Entry(s.get(models.Application, aid), row)
        assert entry.total_score == sum(body["points"].values())
        if entry.rankable:
            assert entry.tiebreak == [-entry.total_score, *row.tiebreak_json[1:]]
            assert officer._cutoff([entry], 1) == entry.total_score
    assert client.post(url, json={**body, "points": None}).status_code == 409
    reset = client.post(url, json={**body, "expected_revision": after["revision"], "points": None})
    assert reset.status_code == 200
    restored = detail(client, aid)["score_adjustment"]
    assert restored["points"] is None and len(restored["history"]) == 2
    assert restored["history"][1]["after"] == adjustment["history"][0]["before"]


def test_private_validation_and_rejudgment(security):
    aid, client = submitted(security), officer_client()
    data = detail(client, aid)
    url, body = request(aid, data)
    assert client.__class__(client.app).post(url, json=body).status_code == 401
    for patch, status in [
        ({"role": "unknown"}, 400), ({"reason": " "}, 400), ({"total": 100}, 422),
        ({"expected_revision": None}, 428), ({"points": {"age": 10}}, 400),
        ({"points": {**body["points"], "work": 24}}, 400),
        ({"points": {**body["points"], "income": True}}, 422),
        ({"points": None}, 400),
    ]:
        assert client.post(url, json={**body, **patch}).status_code == status
    assert snapshot(aid)["entries"] == []
    assert client.post(url, json=body).status_code == 200
    for path in (f"/api/applications/{aid}", f"/api/applications/{aid}/status"):
        response = security.get(path)
        assert response.status_code == 200
        assert body["reason"] not in response.text and "score_adjustment" not in response.text
    review.rejudge_submitted(aid)
    after = detail(client, aid)["score_adjustment"]
    assert after["points"] is None and len(after["history"]) == 2
    assert after["history"][-1]["role"] == "자동 재심사"


def test_rank_and_cutoff_use_adjustment_while_ties_and_pending_are_preserved():
    from demo.backend import officer_scores
    from demo.backend.rules.programs import DOUBLE_SAVINGS

    def entry(aid, income, pending=False):
        values = {"income": income, "residence": 25, "work": 22, "age": 9}
        total = sum(values.values())
        record = models.Review(application_id=aid, final_status="NEEDS_REVIEW",
                               score_json={"max_total": 100, "total": total, "ranking_pending": pending,
                                           "items": [{"key": k, "score": v} for k, v in values.items()]},
                               total_score=total, tiebreak_json=[-total, 95, -500, -400, -300])
        if aid != 1:
            record.field_corrections_json = [
                officer_scores.correction(record, {**values, "income": 40}, "원본 대조", "town")]
        return officer.Entry(models.Application(id=aid, application_no=f"TEST-{aid}",
                                                program_code=DOUBLE_SAVINGS), record)

    first, second, pending = entry(1, 34), entry(2, 28), entry(3, 28, True)
    assert officer._rank_by_region([first, second, pending]) == {2: 1, 1: 2}
    assert officer._cutoff([second, first], 1) == 96
    assert second.tiebreak[1:] == second.review.tiebreak_json[1:]
    assert second.review.total_score == 84 and second.review.tiebreak_json[0] == -84
    assert not pending.rankable
