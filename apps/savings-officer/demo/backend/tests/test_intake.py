"""Savings intake is a live center policy, including on drafts created before a change."""
from datetime import datetime

import pytest

from demo.backend import models
from demo.backend.api import forms, intake
from demo.backend.tests.security_support import authenticate_officer, claim_synthetic_application
from demo.backend.tests.test_eligibility_blockers import ready
from demo.backend.tests.test_income_review import make_application
from demo.backend.tests.test_portal_uploads import client

PATH = intake.ADMIN_PATH
PUBLIC = "/api/programs/double_savings/intake"
NEW = "/api/applications"
SAVINGS = {"program_code": "double_savings"}
CENTER = "test-center-credential"
WINDOW = {"version": 0, "enabled": True, "starts_at": "2027-01-03T09:00", "ends_at": "2027-01-05T18:00"}


def admin(client, monkeypatch):
    authenticate_officer(client, monkeypatch)
    monkeypatch.setenv("CENTER_ADMIN_PASSWORD", CENTER)
    assert client.post("/api/officer/login", json={"password": CENTER}).status_code == 200


def test_center_only_and_password_rotation(client, monkeypatch):
    authenticate_officer(client, monkeypatch)
    client.cookies.clear()
    assert client.put(PATH, json=WINDOW).status_code == 401
    monkeypatch.setenv("CENTER_ADMIN_PASSWORD", "synthetic-officer-password")
    authenticate_officer(client, monkeypatch)
    assert not client.get(PATH).json()["can_edit"]
    monkeypatch.setenv("CENTER_ADMIN_PASSWORD", CENTER)
    assert client.put(PATH + "?role=province", json=WINDOW).status_code == 403
    admin(client, monkeypatch)
    assert client.get(PATH).json()["can_edit"]
    assert client.put(PATH, json=WINDOW).status_code == 200
    monkeypatch.setenv("CENTER_ADMIN_PASSWORD", "rotated")
    assert client.get(PATH).status_code == 401
    authenticate_officer(client, monkeypatch)
    assert client.get(PATH).json()["history"] == []
    assert client.put(PATH, json={**WINDOW, "version": 1}).status_code == 403
    assert set(client.get(PUBLIC).json()) == {"enabled", "starts_at", "ends_at", "phase", "refresh_ms"}


def test_invalid_and_concurrent_updates(client, monkeypatch):
    admin(client, monkeypatch)
    for end in ("", WINDOW["starts_at"], "2027-01-01T18:00", "2027-02-30T12:00", "2027-01-04T09:00Z"):
        assert client.put(PATH, json={**WINDOW, "ends_at": end}).status_code == 400
    assert client.put(PATH, json={**WINDOW, "enabled": "false"}).status_code == 422
    assert client.put(PATH, json=WINDOW).json()["version"] == 1
    assert client.put(PATH, json={**WINDOW, "enabled": False}).status_code == 409
    saved = client.put(PATH, json={**WINDOW, "enabled": False, "version": 1}).json()
    assert [entry["enabled"] for entry in saved["history"]] == [False, True]
    assert saved["history"][0]["changed_by"] == "센터 관리자"
    models.init_db()
    assert client.get(PATH).json()["version"] == 2


def test_live_period_across_draft_submit_and_receipt(client, monkeypatch, tmp_path):
    monkeypatch.setattr(forms, "STORAGE", tmp_path / "storage")
    admin(client, monkeypatch)
    now = datetime(2027, 1, 3, 8, 59, 59)
    monkeypatch.setattr(intake, "now_kst", lambda: now)
    assert client.get(PUBLIC).json()["enabled"] is False
    assert client.post(NEW, json=SAVINGS).status_code == 200
    draft = ready(make_application(premium=1))
    claim_synthetic_application(client, draft.id)
    path = f"{NEW}/{draft.id}"
    assert client.get(path + "/final-check").json()["can_submit"]
    assert client.put(PATH, json=WINDOW).json()["phase"] == "upcoming"
    assert client.post(NEW, json=SAVINGS).status_code == 409
    assert client.post(NEW, json={"program_code": "job_package"}).status_code == 200
    assert client.post(path + "/submit").status_code == 409
    assert client.get(path).status_code == 200
    now = datetime(2027, 1, 3, 9)
    assert client.get(PUBLIC).json()["phase"] == "open"
    assert client.post(NEW, json=SAVINGS).status_code == 200
    program = client.get("/api/programs/double_savings").json()
    assert program["apply_period"] == ["2027-01-03", "2027-01-05"]
    assert program["intake"] == client.get(PUBLIC).json()
    criteria = client.get("/api/programs/double_savings/criteria").json()
    checklist = client.get(path + "/required-documents").json()["program"]
    assert criteria["application_period"] == checklist["application_period"] == program["apply_period"]
    assert criteria["intake"] == checklist["intake"] == program["intake"]
    now = datetime(2027, 1, 5, 17, 59, 59)
    assert client.get(path + "/final-check").json()["can_submit"]
    now = datetime(2027, 1, 5, 18)
    assert client.get(PUBLIC).json()["phase"] == "closed"
    assert client.post(NEW, json=SAVINGS).status_code == 409
    check = client.get(path + "/final-check").json()
    assert not check["can_submit"] and "마감" in check["intake_message"]
    assert client.post(path + "/submit").status_code == 409
    assert client.get(path + "/status").json()["status"] == "draft"
    assert client.put(PATH, json={**WINDOW, "enabled": False, "version": 1}).json()["phase"] == "open"
    assert client.post(path + "/submit").status_code == 200
    assert client.put(PATH, json={**WINDOW, "version": 2}).json()["phase"] == "closed"
    assert client.get(path + "/status").json()["status"] == "submitted"
    assert client.get(path + "/final-check").json()["already_submitted"]
