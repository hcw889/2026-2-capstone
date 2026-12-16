"""Synthetic-only: 같은 사람의 두배적금 신청으로 잇기 (묶음 A3, 12-17).

같은 성명(공백 무시)·생년월일·휴대폰 번호로 본인인증하면 새 신청을 만들지 않고 이미 있는 신청을 이 기기에서 잇는다.
앞 기기의 소유자 쿠키는 그때부터 403이다. 같은 사람 찾기용 해시(match_key)는 어떤 응답에도 나오지 않는다.
"""
from sqlmodel import select

from demo.backend import models
from demo.backend.identity_match import match_key
from demo.backend.owner_cookie import PREFIX
from demo.backend.tests.security_support import authenticate_officer
from demo.backend.tests.test_portal_uploads import client  # noqa: F401  (fixture)

SIG = "data:image/png;base64,iVBORw0KGgo="
PERSON = {"name": "가상 이어쓰기", "birth": "1999-01-01", "phone": "010-2222-3333"}


def new_app(client, program="double_savings"):
    response = client.post("/api/applications", json={"program_code": program})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def identify(client, app_id, **over):
    body = {**PERSON, "pledge": True, "signature_data_url": SIG, **over}
    return client.post(f"/api/applications/{app_id}/identity", json=body)


def application_ids():
    with models.get_session() as session:
        return sorted(row.id for row in session.exec(select(models.Application)).all())


def owner_cookie(client, app_id):
    return client.cookies.get(f"{PREFIX}{app_id}", path="/api")


def switch_device(client):
    """다른 기기: 쿠키가 하나도 없는 상태."""
    client.cookies.clear()


def test_same_person_on_another_device_resumes_draft_and_old_device_loses_write(client):
    first = new_app(client)
    created = identify(client, first)
    assert created.status_code == 200, created.text
    assert created.json()["resumed"] is None
    assert client.patch(f"/api/applications/{first}", json={"form1": {"email": "fake@example.invalid"}}).status_code == 200
    old_token = owner_cookie(client, first)
    assert old_token

    switch_device(client)
    second = new_app(client)
    resumed = identify(client, second, name="가상  이어 쓰기")  # 공백만 다른 이름은 같은 사람
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()
    assert body["resumed"]["id"] == first and body["resumed"]["status"] == "draft"
    assert set(body["resumed"]) == {"id", "application_no", "status"}
    assert body["form1"]["email"] == "fake@example.invalid"
    assert application_ids() == [first]  # 방금 만든 빈 신청은 지웠다
    assert client.get(f"/api/applications/{first}").status_code == 200
    new_token = owner_cookie(client, first)
    assert new_token and new_token != old_token

    switch_device(client)
    client.cookies.set(f"{PREFIX}{first}", old_token, path="/api")
    assert client.patch(f"/api/applications/{first}", json={"form1": {"email": "late@example.invalid"}}).status_code == 403
    switch_device(client)
    client.cookies.set(f"{PREFIX}{first}", new_token, path="/api")
    assert client.get(f"/api/applications/{first}").json()["form1_json"]["email"] == "fake@example.invalid"


def test_submitted_application_is_returned_with_its_status(client):
    first = new_app(client)
    assert identify(client, first).status_code == 200
    with models.get_session() as session:
        row = session.get(models.Application, first)
        row.status = models.STATUS_SUBMITTED
        session.add(row)
        session.commit()
    switch_device(client)
    second = new_app(client)
    body = identify(client, second).json()
    assert body["resumed"]["id"] == first and body["resumed"]["status"] == "submitted"
    assert application_ids() == [first]
    assert client.get(f"/api/applications/{first}/status").status_code == 200


def test_different_person_or_program_gets_a_new_application(client):
    first = new_app(client)
    assert identify(client, first).status_code == 200
    for over in ({"phone": "010-2222-4444"}, {"birth": "1999-01-02"}, {"name": "가상다른사람"}):
        switch_device(client)
        other = new_app(client)
        response = identify(client, other, **over)
        assert response.status_code == 200 and response.json()["resumed"] is None
    assert len(application_ids()) == 4


def test_legacy_application_without_key_matches_on_masked_phone(client):
    first = new_app(client)
    assert identify(client, first).status_code == 200
    with models.get_session() as session:
        row = session.get(models.Application, first)
        row.identity_json = {key: value for key, value in row.identity_json.items() if key != "match_key"}
        session.add(row)
        session.commit()
    switch_device(client)
    second = new_app(client)
    assert identify(client, second).json()["resumed"]["id"] == first


def test_non_blank_current_application_is_not_deleted(client):
    first = new_app(client)
    assert identify(client, first).status_code == 200
    switch_device(client)
    second = new_app(client)
    with models.get_session() as session:
        row = session.get(models.Application, second)
        row.form1_json = {"email": "fake@example.invalid"}
        session.add(row)
        session.commit()
    response = identify(client, second)
    assert response.status_code == 200 and response.json()["resumed"] is None
    assert application_ids() == [first, second]


def test_match_key_never_leaves_the_server(client, monkeypatch):
    first = new_app(client)
    verified = identify(client, first)
    key = match_key("가상이어쓰기", PERSON["birth"], "01022223333")
    with models.get_session() as session:
        assert session.get(models.Application, first).identity_json["match_key"] == key
    assert key not in verified.text and "match_key" not in verified.text
    assert key not in client.get(f"/api/applications/{first}").text
    authenticate_officer(client, monkeypatch)
    assert key not in client.get(f"/api/officer/applications/{first}").text
