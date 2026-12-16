"""Synthetic ownership/authentication boundary checks, without runtime settings."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import create_engine

from demo.backend import models, officer_auth
from demo.backend.api import applications, common, documents, files, forms, postings
from demo.backend.main import app


@pytest.fixture
def security(tmp_path, monkeypatch):
    isolated = create_engine(f'sqlite:///{tmp_path / "synthetic-security.db"}', connect_args={'check_same_thread': False})
    monkeypatch.setattr(models, 'engine', isolated)
    storage = tmp_path / 'storage'
    for module in (applications, common, documents, files, forms, postings):
        monkeypatch.setattr(module, 'STORAGE', storage)
    monkeypatch.setattr(applications, 'SIGNATURES', storage / 'signatures')
    monkeypatch.setattr(documents, 'DOCUMENTS', storage / 'documents')
    monkeypatch.setenv('OFFICER_PASSWORD', 'synthetic-officer-password')
    monkeypatch.setenv('OFFICER_SESSION_SECRET', 'synthetic-session-key-for-security-tests')
    monkeypatch.setenv('ENGINE_V2_OCR', 'off')
    officer_auth._failures.clear()
    officer_auth._revoked.clear()
    with TestClient(app) as client:
        yield client
    isolated.dispose()


def new_application(client, version=0):
    response = client.post('/api/applications', json={'program_code': 'job_package', 'applicant_flow_version': version})
    assert response.status_code == 200, response.text
    return response


def login(client):
    return client.post('/api/officer/login', json={'password': 'synthetic-officer-password'})


PRIVATE_ROUTES = [
    ('GET', ''), ('PATCH', ''), ('GET', '/documents'), ('GET', '/required-documents'),
    ('GET', '/final-check'), ('GET', '/status'), ('GET', '/consents'), ('POST', '/consents'),
    ('GET', '/subsidy-items'), ('POST', '/subsidy-items'), ('GET', '/forms'),
    ('GET', '/forms/job_application.pdf'), ('GET', '/forms/files/written.pdf'),
    ('GET', '/forms/files/job_application/filled.pdf'),
    ('GET', '/forms/job_application/pages/1.png?preview=true'),
    ('GET', '/forms/interview-confirmation/filled.pdf'), ('GET', '/forms/signature-scan.png'),
    ('GET', '/identity-pledge.png'), ('POST', '/identity'), ('POST', '/self-check'), ('PUT', '/doc-context'), ('POST', '/submit'),
]


@pytest.mark.parametrize('version', [0, 1])
@pytest.mark.parametrize('method,tail', PRIVATE_ROUTES)
def test_every_builtin_private_route_rejects_missing_and_other_owner(security, version, method, tail):
    created = new_application(security, version).json()
    path = f'/api/applications/{created["id"]}{tail}'
    outsider = TestClient(app)
    other = new_application(outsider, version).json()
    assert other['id'] != created['id']
    for cookies in ({}, dict(outsider.cookies)):
        stranger = TestClient(app)
        stranger.cookies.update(cookies)
        result = stranger.request(method, path, json={})
        assert result.status_code == 403, (method, tail, result.text)
        assert result.json() == {'detail': '신청자 본인만 접근할 수 있습니다.'}
        assert result.headers['cache-control'] == 'private, no-store'
    assert security.get(f'/api/applications/{created["id"]}').status_code == 200


@pytest.mark.parametrize('version', [0, 1])
def test_owner_cookie_scopes_originals_and_patch_has_no_private_columns(security, version):
    created = new_application(security, version)
    assert 'Path=/api;' in created.headers['set-cookie']
    assert 'HttpOnly' in created.headers['set-cookie'] and 'SameSite=lax' in created.headers['set-cookie']
    identifier = created.json()['id']
    response = security.patch(f'/api/applications/{identifier}', json={'form1': {'name': '합성신청'}})
    assert response.status_code == 200
    assert not {'applicant_access_hash', 'written_forms_archive_path', 'written_forms_archive_count'} & response.json().keys()
    payload = b'%PDF-1.4\n% synthetic original\n'
    root = common.STORAGE
    root.mkdir(parents=True)
    target = root / 'synthetic.pdf'
    target.write_bytes(payload)
    with models.get_session() as session:
        document = models.Document(application_id=identifier, slot_key='synthetic', file_path=str(target.relative_to(root.parent)), file_format='pdf')
        session.add(document)
        session.commit()
        session.refresh(document)
        document_id = document.id
    original = security.get(f'/api/files/{document_id}')
    assert original.status_code == 200 and original.content == payload
    assert original.headers['content-disposition'].startswith('inline')
    outsider = TestClient(app)
    assert outsider.get(f'/api/files/{document_id}').status_code == 403
    assert outsider.get('/api/files/9999999').status_code == 403
    assert outsider.get('/api/applications/9999999').status_code == 403
    assert login(outsider).status_code == 200
    assert outsider.get(f'/api/files/{document_id}').status_code == 200
    assert outsider.patch(f'/api/applications/{identifier}', json={'form1': {}}).status_code == 403


@pytest.mark.parametrize('tail', [
    '/forms/layouts/job_application', '/forms/templates/job_application.pdf',
    '/forms/job_application/pages/1.png?preview=false', '/forms/job_application/pages/1.png',
    '/forms/files/job_application/blank.pdf', '/forms/files/job_application/source.hwp',
    '/forms/files/original-hwp/options', '/forms/files/original-hwp',
])
def test_builtin_public_assets_do_not_require_owner(security, tail, tmp_path, monkeypatch):
    # 2026-11-30 통합 저장소: 원본 HWP(R6, 권리 미확정)는 저장소에 없다. 이 시험은 접근 통제만 보므로 manifest 이름의 합성 HWP를 둔다.
    import json as _json
    synthetic_hwp = tmp_path / 'hwp'
    synthetic_hwp.mkdir()
    manifest = (forms.HWP_DIR / 'manifest.json').read_text(encoding='utf-8')
    (synthetic_hwp / 'manifest.json').write_text(manifest, encoding='utf-8')
    for program in _json.loads(manifest).values():
        for entry in program.get('files', {}).values():
            (synthetic_hwp / entry['filename']).write_bytes(b'SYNTHETIC HWP PLACEHOLDER')
    monkeypatch.setattr(forms, 'HWP_DIR', synthetic_hwp)
    created = new_application(security).json()
    outsider = TestClient(app)
    result = outsider.get(f'/api/applications/{created["id"]}{tail}')
    assert result.status_code == 200, (tail, result.text[:200])
    assert created['application_no'] not in result.headers.get('content-disposition', '')


def test_old_tokenless_application_and_integer_aliases_stay_closed(security):
    with models.get_session() as session:
        row = models.Application(application_no='SYNTHETIC-LEGACY', program_code='job_package')
        session.add(row)
        session.commit()
        session.refresh(row)
        identifier = row.id
    for alias in (str(identifier), f'+{identifier}', f'0{identifier}', f'{identifier}.0'):
        assert security.get(f'/api/applications/{alias}').status_code == 403
    # A cookie selected by the client cannot mint a credential for historical data.
    security.cookies.set(f'youth_access_{identifier}', 'synthetic-forged', path='/api')
    assert security.get(f'/api/applications/{identifier}').status_code == 403


@pytest.mark.parametrize('path', ['/api/officer/applications', '/api/officer/roles', '/api/officer/postings', '/api/officer/criteria/job_package', '/api/officer/unknown'])
def test_every_officer_namespace_requires_session(security, path):
    assert security.get(path).status_code == 401
    assert security.get(path + '?role=province', headers={'Authorization': 'Bearer province'}).status_code == 401


def test_login_expiry_forgery_logout_and_replay(security, monkeypatch):
    result = login(security)
    assert result.status_code == 200
    header = result.headers['set-cookie']
    assert 'HttpOnly' in header and 'SameSite=lax' in header and 'Path=/api' in header and 'Max-Age=28800' in header
    assert security.get('/api/officer/session').status_code == 200
    assert security.get('/api/officer/applications').status_code == 200
    token = security.cookies.get('youth_officer_session')
    stranger = TestClient(app)
    stranger.cookies.set('youth_officer_session', token[:-1] + ('a' if token[-1] != 'a' else 'b'), path='/api')
    assert stranger.get('/api/officer/session').status_code == 401
    real_time = officer_auth.time.time
    monkeypatch.setattr(officer_auth.time, 'time', lambda: real_time() + 28801)
    assert security.get('/api/officer/session').status_code == 401
    monkeypatch.setattr(officer_auth.time, 'time', real_time)
    assert security.post('/api/officer/logout').status_code == 200
    assert security.get('/api/officer/session').status_code == 401
    stranger.cookies.set('youth_officer_session', token, path='/api')
    assert stranger.get('/api/officer/session').status_code == 401


def test_five_login_failures_enforce_cooldown_and_success_resets_count(security, monkeypatch):
    for _ in range(4):
        assert security.post('/api/officer/login', json={'password': 'wrong'}).status_code == 401
    assert login(security).status_code == 200
    security.cookies.clear()
    for _ in range(5):
        assert security.post('/api/officer/login', json={'password': 'wrong'}).status_code == 401
    blocked = login(security)
    assert blocked.status_code == 429 and 1 <= int(blocked.headers['retry-after']) <= 60
    real_time = officer_auth.time.time
    monkeypatch.setattr(officer_auth.time, 'time', lambda: real_time() + 61)
    assert login(security).status_code == 200


@pytest.mark.parametrize('path,method', [('/api/officer/login', 'POST'), ('/api/officer/applications', 'GET'), ('/api/officer/postings', 'GET'), ('/api/officer/logout', 'POST')])
def test_unset_password_disables_whole_officer_namespace(security, monkeypatch, path, method):
    assert login(security).status_code == 200
    monkeypatch.setenv('OFFICER_PASSWORD', '')
    response = security.request(method, path, json={'password': 'anything'})
    assert response.status_code == 503
    assert response.json()['detail'] == officer_auth.UNCONFIGURED


def test_secret_unset_and_https_cookie(security, monkeypatch):
    secure = TestClient(app, base_url='https://testserver')
    assert 'Secure' in login(secure).headers['set-cookie']
    monkeypatch.setenv('OFFICER_SESSION_SECRET', '')
    assert login(security).status_code == 503


def test_public_program_guidance_does_not_require_session(security):
    stranger = TestClient(app)
    assert stranger.get('/api/programs').status_code == 200
    assert stranger.get('/api/programs/job_package').status_code == 200
    assert stranger.get('/api/postings').status_code == 200


def test_pledge_signature_projection_and_inline_owner_officer_access(security, tmp_path):
    identifier = new_application(security).json()['id']
    root = common.STORAGE
    root.mkdir(parents=True)
    target = root / 'synthetic-pledge.pdf'
    target.write_bytes(b'%PDF-1.4 synthetic pledge')
    with models.get_session() as session:
        row = session.get(models.Application, identifier)
        row.identity_json = {'name': '합성신청', 'pledge_signature_path': str(target.relative_to(root.parent))}
        session.add(row)
        session.commit()
    response = security.get(f'/api/applications/{identifier}')
    url = response.json()['identity_json']['pledge_signature_path']
    assert url == f'/api/applications/{identifier}/identity-pledge.pdf'
    assert 'synthetic-pledge' not in response.text
    assert security.patch(f'/api/applications/{identifier}', json={}).json()['identity_json']['pledge_signature_path'] == url
    owner = security.get(url)
    assert owner.status_code == 200 and owner.content == target.read_bytes()
    assert owner.headers['content-disposition'] == 'inline'
    stranger = TestClient(app)
    assert stranger.get(url).status_code == 403
    assert login(stranger).status_code == 200
    assert stranger.get(url).status_code == 200
    outside = root.parent / 'synthetic-outside.pdf'
    outside.write_bytes(b'%PDF synthetic outside')
    with models.get_session() as session:
        row = session.get(models.Application, identifier)
        row.identity_json = {'pledge_signature_path': outside.name}
        session.add(row)
        session.commit()
    assert security.get(url).status_code == 404


@pytest.mark.parametrize('version', [0, 1])
def test_builtin_free_text_is_masked_before_database_persistence(security, version):
    from demo.backend.tests.test_generic_programs import signature
    identifier = new_application(security, version).json()['id']
    base = f'/api/applications/{identifier}'
    number = '900101-1654321'
    suffix = '654321'
    image = signature()
    result = security.patch(base, json={
        'form1': {'name': '합성신청', 'address': number, 'nested': {number: [number]}, 'job.signature': image},
        'form5': {'name': number, 'signature': image}, 'self_check': {'1': number},
    })
    assert result.status_code == 200, result.text
    assert suffix not in result.text
    assert result.json()['form1_json']['job.signature'] == image
    assert result.json()['form5_json']['signature'] == image
    response = security.post(base + '/identity', json={'name': number, 'birth': '1990-01-01',
        'phone': '01012345678', 'pledge': True, 'signature_data_url': image})
    assert response.status_code == 200, response.text
    assert suffix not in response.text
    response = security.post(base + '/self-check', json={'answers': {'1': number, '2': '예'}})
    assert response.status_code == 200, response.text
    with models.get_session() as session:
        row = session.get(models.Application, identifier)
        snapshot = repr([row.form1_json, row.form5_json, row.self_check_json, row.identity_json, row.doc_context_json])
        assert suffix not in snapshot
        assert row.form1_json['job.signature'] == image
        assert row.form5_json['signature'] == image
    assert suffix not in security.get(base).text


def test_consent_text_and_request_metadata_are_masked_before_storage(security):
    from demo.backend.tests.test_generic_programs import signature
    from sqlmodel import select
    identifier = new_application(security).json()['id']
    number = '900101-1654321'
    response = security.post(f'/api/applications/{identifier}/consents', headers={'user-agent': number},
        json={'consents': [{'consent_type': number, 'agreed': True, 'signature_kind': number,
                            'signature_data_url': signature()}]})
    assert response.status_code == 200, response.text
    assert '654321' not in response.text
    with models.get_session() as session:
        row = session.exec(select(models.Consent).where(models.Consent.application_id == identifier)).one()
        assert '654321' not in repr(row.model_dump())
    assert '654321' not in security.get(f'/api/applications/{identifier}/consents').text



@pytest.mark.parametrize('base_url', ['http://testserver', 'https://testserver'])
def test_existing_narrow_cookie_migrates_same_token_via_existing_public_blank_options(security, base_url):
    from copy import copy
    owner = TestClient(app, base_url=base_url)
    identifier = new_application(owner).json()['id']
    name = f'youth_access_{identifier}'
    original = copy(next(cookie for cookie in owner.cookies.jar if cookie.name == name))
    original.name = f'applicant_access_{identifier}'
    original.path = f'/api/applications/{identifier}/forms/files'
    owner.cookies.clear()
    owner.cookies.jar.set_cookie(original)
    with models.get_session() as session:
        before = session.get(models.Application, identifier).applicant_access_hash
    base = f'/api/applications/{identifier}'
    assert owner.get(base).status_code == 403
    migrated = owner.get(base + '/forms/files/original-hwp/options')
    assert migrated.status_code == 200
    header = migrated.headers['set-cookie']
    assert 'HttpOnly' in header and 'SameSite=lax' in header and 'Path=/api;' in header
    assert ('Secure' in header) == base_url.startswith('https:')
    assert migrated.headers['cache-control'] == 'private, no-store'
    assert owner.cookies.get(name, path='/api') == original.value
    assert all(cookie.path != original.path for cookie in owner.cookies.jar if cookie.name == original.name)
    assert owner.get(base).status_code == 200
    with models.get_session() as session:
        assert session.get(models.Application, identifier).applicant_access_hash == before


@pytest.mark.parametrize('credential', ['missing', 'wrong', 'other-owner', 'tokenless'])
def test_public_blank_options_never_mints_credentials_without_matching_existing_token(security, credential):
    from copy import copy
    owner = TestClient(app)
    identifier = new_application(owner).json()['id']
    name = f'youth_access_{identifier}'
    original = copy(next(cookie for cookie in owner.cookies.jar if cookie.name == name))
    original.name = f'applicant_access_{identifier}'
    original.path = f'/api/applications/{identifier}/forms/files'
    stranger = TestClient(app)
    if credential == 'wrong':
        original.value = 'synthetic-wrong-token'
        stranger.cookies.jar.set_cookie(original)
    elif credential == 'other-owner':
        other = new_application(stranger).json()['id']
        other_cookie = next(cookie for cookie in stranger.cookies.jar if cookie.name == f'youth_access_{other}')
        original.value = other_cookie.value
        stranger.cookies.jar.set_cookie(original)
    elif credential == 'tokenless':
        with models.get_session() as session:
            row = session.get(models.Application, identifier)
            row.applicant_access_hash = None
            session.add(row)
            session.commit()
        stranger.cookies.jar.set_cookie(original)
    base = f'/api/applications/{identifier}'
    response = stranger.get(base + '/forms/files/original-hwp/options')
    assert response.status_code == 200
    assert 'set-cookie' not in response.headers
    assert stranger.get(base).status_code == 403


def test_resume_requires_same_owner_and_verified_identity_without_creating_drafts(security):
    from datetime import datetime
    from sqlmodel import select
    route = "/api/applicant/resume"
    info = {"name": "합성 신청", "birth": "20000101", "phone_end": "0987"}
    assert security.get(route).json()["available"] is False
    saved = []
    for number in range(2):
        created = security.post("/api/applications", json={"program_code": "job_package"})
        assert created.status_code == 200
        aid = created.json()["id"]
        assert len(security.post(route, json=info).json()) == number
        with models.get_session() as session:
            row = session.get(models.Application, aid)
            row.identity_json = {"name": "합성신청", "birth": "2000-01-01", "phone": "010-****-0987"}
            row.status = models.STATUS_SUBMITTED
            row.submitted_at = datetime(2026, 1, number + 1)
            session.add(row)
            session.commit()
        saved.append(aid)
    check = security.get(route)
    assert check.json() == {"available": True, "can_start": True}
    assert check.headers["cache-control"] == "private, no-store"
    for field, value in (("name", "다른사람"), ("birth", "20010101"), ("phone_end", "0000")):
        assert security.post(route, json={**info, field: value}).json() == []
    other = TestClient(app)
    assert other.post(route, json=info).json() == []
    other.cookies.set(f"youth_access_{saved[0]}", "not-the-owner", path="/api")
    assert other.get(route).json()["available"] is False
    assert other.post(route, json=info).json() == []
    result = security.post(route, json=info)
    assert result.headers["cache-control"] == "private, no-store"
    assert [x["id"] for x in result.json()] == saved[::-1]
    assert all(set(x) == {"id", "application_no", "submitted_at"} for x in result.json())
    with models.get_session() as session:
        assert len(session.exec(select(models.Application)).all()) == 2


def test_officer_session_is_scoped_to_one_service_and_logout_only_clears_that_service(security, monkeypatch):
    other_cookie = "savings_officer_session"
    own_cookie = "youth_officer_session"
    assert officer_auth.COOKIE_NAME == own_cookie
    security.cookies.set(other_cookie, "other-service", path="/api")
    security.cookies.set("officer_session", "previous-version", path="/api")
    assert security.get("/api/officer/session").status_code == 401
    signed = login(security)
    assert signed.status_code == 200 and signed.headers["set-cookie"].startswith(own_cookie + "=")
    assert security.get("/api/officer/session").status_code == 200
    # 두 앱이 같은 비밀키를 쓰더라도 서명은 각 사업에 귀속된다.
    with monkeypatch.context() as isolated:
        isolated.setattr(officer_auth, "COOKIE_NAME", other_cookie)
        foreign = TestClient(app)
        foreign.cookies.set(other_cookie, security.cookies.get(own_cookie), path="/api")
        assert foreign.get("/api/officer/session").status_code == 401
    logged_out = security.post("/api/officer/logout")
    assert logged_out.status_code == 200
    assert logged_out.headers["set-cookie"].startswith(own_cookie + "=")
    assert security.cookies.get(other_cookie) == "other-service"
    assert security.get("/api/officer/session").status_code == 401


def test_legacy_broad_owner_migrates_only_on_valid_ownership(security):
    aid = new_application(security).json()["id"]
    name, old = f"youth_access_{aid}", f"applicant_access_{aid}"
    value = security.cookies.get(name)
    assert value and not security.cookies.get(old)
    before = security.get(f"/api/applications/{aid}").json()
    legacy = TestClient(app, base_url="https://testserver")
    legacy.cookies.set(old, value, domain="testserver.local", path="/api")
    moved = legacy.get(f"/api/applications/{aid}")
    assert moved.status_code == 200 and moved.json() == before
    assert "Secure" in moved.headers["set-cookie"] and "HttpOnly" in moved.headers["set-cookie"]
    assert moved.headers["cache-control"] == "private, no-store"
    assert legacy.cookies.get(name) == value and not legacy.cookies.get(old)
    assert legacy.get(f"/api/applications/{aid}").status_code == 200
    stranger = TestClient(app)
    stranger.cookies.set(old, "unrelated", path="/api")
    denied = stranger.get(f"/api/applications/{aid}")
    assert denied.status_code == 403 and "set-cookie" not in denied.headers
    # 타 사업에서 쓰는 구형 쿠키가 함께 있어도 그 이름을 지우지 않는다.
    security.cookies.set(old, "unrelated", path="/api")
    assert "set-cookie" not in security.get(f"/api/applications/{aid}").headers
    assert security.cookies.get(old) == "unrelated"
