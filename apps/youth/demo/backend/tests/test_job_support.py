"""Synthetic application and round counts, isolated from the local service."""
from demo.backend import models
from demo.backend.api import job_support
from demo.backend.rules.subsidy import granted_amount
from demo.backend.tests.test_applicant_cancel import seeded, cancel
from demo.backend.tests.test_generic_programs import client  # noqa: F401


def add_items(app_id, *items):
    with models.get_session() as session:
        indices = {}
        for kind, receipt in items:
            indices[kind] = indices.get(kind, 0) + 1
            session.add(models.SubsidyItem(
                application_id=app_id, item_type=kind, count_index=indices[kind],
                receipt_amount=receipt, granted_amount=granted_amount(kind, receipt),
            ))
        session.commit()


def summary(client, **filters):
    response = client.get("/api/officer/applications", params={"program": "job_package", **filters})
    assert response.status_code == 200, response.text
    return response.json()["first_come"]


def decide(client, app_id, role, decision, revision):
    response = client.post(f"/api/officer/applications/{app_id}/decision", json={
        "role": role, "decision": decision, "memo": "합성 검증", "expected_revision": revision,
    })
    assert response.status_code == 200, response.text
    return response.json()["revision"]


def test_support_counts_rounds_and_approved_cost_separately(client):
    empty = summary(client)
    assert empty["remaining"] == 900 and empty["rate_percent"] == 0
    assert empty["budget"] == dict(total=50_000_000, support=40_500_000, operations=9_500_000,
                                   balance=40_500_000, selected_amount=0)
    assert [item["target"] for item in empty["items"]] == [330, 20, 150, 400]
    assert sum(item["target"] for item in empty["items"]) == empty["quota"]

    first = seeded(client, 1, final="PASS")
    add_items(first, ("interview", None), ("interview", None), ("suit", 70_000),
              ("photo", 15_000), ("certificate", 43_000))
    second = seeded(client, 2)
    add_items(second, ("certificate", 50_000))
    draft = seeded(client, 3, status=models.STATUS_DRAFT)
    add_items(draft, ("interview", None))
    removed = seeded(client, 4)
    add_items(removed, ("suit", 40_000))
    assert cancel(client, removed).status_code == 200
    assert summary(client)["applied"] == 2
    assert summary(client)["requested_cases"] == 6
    assert summary(client)["selected_cases"] == 0
    revision = 1
    for role in ("town", "city", "province"):
        revision = decide(client, first, role, "approve", revision)
        if role != "province":
            preliminary = summary(client)
            assert preliminary["selected_cases"] == 0
            assert preliminary["budget"] == empty["budget"]
    result = summary(client)
    assert result == summary(client, q="검색결과없음", queue="pass", page_size=1)
    assert (result["selected"], result["selected_cases"], result["remaining"]) == (1, 5, 895)
    assert result["rate_percent"] == 0.6
    assert result["budget"]["selected_amount"] == 208_000
    assert result["budget"]["balance"] == 40_292_000
    assert [item["selected_amount"] for item in result["items"]] == [100_000, 50_000, 15_000, 43_000]
    assert [item["selected_cases"] for item in result["items"]] == [2, 1, 1, 1]
    status = client.get(f"/api/applications/{second}/status").json()["first_come"]
    assert status["position"] == 2 and status["remaining"] == 895
    assert "budget" not in status and "items" not in status
    reopened = client.post(f"/api/officer/applications/{first}/reopen", json={
        "role": "province", "reason": "합성 재심사", "expected_revision": revision})
    assert reopened.status_code == 200
    revision = reopened.json()["revision"]
    restored = summary(client)
    assert restored["selected"] == restored["selected_cases"] == 0
    assert restored["budget"] == empty["budget"] and restored["remaining"] == 900
    for decision in ("hold", "reject"):
        revision = decide(client, first, "province", decision, revision)
        changed = summary(client)
        assert changed["requested_cases"] == 6 and changed["remaining"] == 900
        assert changed["budget"] == empty["budget"]


def test_excess_budget_and_target_are_visible_without_changing_decisions(client, monkeypatch):
    identifier = seeded(client, 1, status=models.STATUS_DECIDED, decision="approve")
    add_items(identifier, ("interview", None), ("suit", 30_000))
    monkeypatch.setattr(job_support, "SUPPORT_BUDGET", 75_000)
    result = job_support.job_support_summary(1)
    assert result["remaining"] == job_support.remaining_cases(1) == 0
    assert result["rate_percent"] == 200.0
    assert result["budget"]["balance"] == -5_000


def test_job_guidance_and_roles(client):
    notes = client.get("/api/programs/job_package").json()["notes"]
    assert any("온라인으로 작성" in note for note in notes)
    assert not any("데모" in note for note in notes)
    listing = client.get("/api/officer/applications", params={"role": "city", "program": "job_package"}).json()
    assert listing["role"]["quota_ratio"] is None
    assert "120%" not in str(listing["role"])
