"""11-28: 서버 저장 경로는 신청자·담당자 응답, 오류 응답, DB 오류 문장으로 나가지 않는다 (가상 자료만).

지금 저장하는 값에는 경로가 없다(test_unreadable_reason_privacy.py). 여기서는 **이미 저장된 과거 행**을 흉내 낸다:
예외 문장이 섞여 저장된 값이 어느 키에 있든, 어느 응답으로 나가든 경로는 가려지고 저장된 행은 그대로다.
"""
from __future__ import annotations

import pymupdf
import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from demo.backend import models
from demo.backend.api import applications, common, documents, officer
from demo.backend.models import Document
from demo.backend.ocr.base import STORAGE_PATH_MARK, without_storage_paths
from demo.backend.tests.test_portal_uploads import client, new_app  # noqa: F401 - fixture

SLOT = "resident_abstract"
POSIX = "/srv/SECRET-HOME/app/demo/storage/documents/DS-2026-999999/resident_abstract/0a1b/가상인_초본.pdf"
WINDOWS = r"C:\SECRET-HOME\app\demo\storage\documents\DS-2026-999999\resident_abstract\0a1b\FAKE.pdf"
TEMPORARY = "/var/folders/SECRET-HOME/T/jeonbuk-upload-0123abcd"
SECRETS = ("SECRET-HOME", "DS-2026-999999", "0a1b", "가상인_초본", "/srv/", "C:\\")


def _legacy_row(**changes):
    """경로가 든 예외 문장이 여러 키에 저장된 과거 행(실제로는 `판독실패` 한 곳뿐이었다: 다른 키는 방어 확인용)."""
    values = dict(
        id=7, application_id=1, slot_key=SLOT, file_path="storage/documents/DS-2026-000001/resident_abstract/ff/FAKE.pdf",
        file_format="pdf", stage1_status="FAIL",
        ocr_json={
            "fields": {"판독실패": f"파일을 열 수 없습니다: Failed to open file '{POSIX}'.", "성명": "가상인",
                       "발급일": "2026-03-03", "판독경고": f"cannot read {WINDOWS}"},
            "fallback_reason": f"LOCALOCR_EXCEPTION: no such file: '{POSIX}'",
            "quality_note": f"staged at {TEMPORARY}",
            "classification_evidence": f"read from {POSIX}",
            "tier": "pdftext",
        },
        findings_json=[{"code": "UNREADABLE_FILE", "severity": "FAIL", "message": f"열 수 없음: {POSIX}",
                        "detail": f"open failed {WINDOWS}", "how_to_fix": "다시 올려 주세요."}])
    values.update(changes)
    return Document(**values)


def _leaks(value) -> list[str]:
    text = repr(value)
    return [secret for secret in SECRETS if secret in text]


def test_officer_document_view_never_carries_a_storage_path_from_any_stored_key():
    row = _legacy_row()
    before = repr((row.ocr_json, row.findings_json))
    view = officer._document_view(row, {})
    assert _leaks(view) == []
    assert view["extracted"]["판독실패"] == "파일을 열 수 없습니다." and view["extracted"]["성명"] == "가상인"
    assert STORAGE_PATH_MARK in view["ocr_fallback_reason"] and view["ocr_fallback_reason"].startswith("LOCALOCR_EXCEPTION")
    assert view["file_name"] == "FAKE.pdf" and view["file_url"] == f"/api/files/7?version={view['document_version']}"
    assert repr((row.ocr_json, row.findings_json)) == before          # 저장된 행은 고치지 않는다


def test_applicant_document_view_never_carries_a_storage_path():
    row = _legacy_row()
    row.ocr_json["fields"]["성명"] = f"가상인 {POSIX}"                 # 판독값에 섞여 있어도
    row.uploaded_at = models.datetime(2026, 3, 3, 9, 0, 0)
    view = common.document_dict(row)
    assert _leaks(view) == [] and view["file_name"] == "FAKE.pdf"
    assert "extracted" not in view and "판독실패" not in repr(view) and "fallback_reason" not in repr(view)


def test_windows_style_stored_file_path_shows_only_the_file_name():
    row = _legacy_row(file_path=WINDOWS)
    row.uploaded_at = models.datetime(2026, 3, 3, 9, 0, 0)
    assert common.document_dict(row)["file_name"] == "FAKE.pdf"
    assert officer._document_view(row, {})["file_name"] == "FAKE.pdf"


@pytest.mark.parametrize("text, hidden", [
    ("Failed to open file '/Users/SECRET HOME/My Folder/app/demo/storage/documents/DS-2026-999999/x/가상인.pdf'.", ("SECRET", "My Folder", "DS-2026")),
    (r"cannot open C:\Program Files\SECRET-HOME\demo\storage\documents\DS-2026-999999\a.pdf now", ("Program", "SECRET", "DS-2026")),
    (r"\\SECRET-HOST\share\app\storage\documents\DS-2026-999999\a.pdf", ("SECRET", "share", "DS-2026")),
    ("row file storage/documents/DS-2026-999999/resident_abstract/0a1b/가상인.pdf missing", ("DS-2026", "0a1b", "가상인")),
    ("see demo/storage/signatures/DS-2026-999999_identity_pledge.png", ("DS-2026", "signatures")),
    ("staged /var/folders/SECRET-HOME/T/jeonbuk-upload-0123abcd-xyz", ("SECRET", "jeonbuk-upload")),
])
def test_realistic_path_shapes_are_hidden_from_their_start(text, hidden):
    """공백이 든 절대 경로, 윈도우·네트워크 경로, 저장소 기준 상대 경로(DB에 저장하는 모양), 임시 파일 이름."""
    cleaned = without_storage_paths(text)
    assert STORAGE_PATH_MARK in cleaned and not [part for part in hidden if part in cleaned], cleaned


@pytest.mark.parametrize("value", [
    "2026/11/28", "1/3", "3/3 쪽", "https://www.gov.kr/portal/main", "https://files.example.kr/storage/guide.pdf",
    "RENDER_RETRY:TEXT_RASTER_CONTENT", "전북특별자치도 전주시 완산구 효자로 225", "storage", "RESOURCE_LIMIT:PAGES", "",
])
def test_values_without_a_storage_path_are_returned_unchanged(value):
    assert without_storage_paths(value) is value
    assert without_storage_paths({"a": [value, 3, None]}) == {"a": [value, 3, None]}


def test_original_view_errors_do_not_echo_the_stored_path(client):
    aid = new_app(client)
    with models.get_session() as session:
        row = Document(application_id=aid, slot_key=SLOT, file_path=POSIX, file_format="pdf", stage1_status="FAIL")
        missing = Document(application_id=aid, slot_key="work_proof", file_format="pdf", stage1_status="FAIL",
                           file_path="storage/documents/FAKE-GONE/slot/aa/가상인_초본.pdf")
        session.add(row); session.add(missing); session.commit()
        outside, gone = row.id, missing.id
    for document, status in ((outside, 400), (gone, 404)):
        response = client.get(f"/api/files/{document}")
        assert response.status_code == status and _leaks(response.text) == [] and "FAKE-GONE" not in response.text


def test_database_errors_do_not_print_statement_parameters(tmp_path):
    """DB 오류 문장(서버 로그·추적 기록에 남는다)에 SQL 인자(저장 경로·판독값)가 실리지 않는다.

    서버 엔진(models.engine)은 hide_parameters로 만든다. 같은 설정의 엔진과 기본 설정의 엔진(수정 전)을 나란히 확인한다.
    """
    from sqlmodel import Session, SQLModel, create_engine

    assert models.engine.hide_parameters is True                       # 서버가 실제로 쓰는 엔진

    def duplicate_error(index, **options):
        engine = create_engine(f"sqlite:///{tmp_path / f'fake-{index}.db'}", **options)
        SQLModel.metadata.create_all(engine)
        try:
            with Session(engine) as session:
                for _ in range(2):
                    session.add(models.Application(application_no="FAKE-0001", program_code="FAKE", form1_json={"path": POSIX}))
                with pytest.raises(IntegrityError) as error:
                    session.commit()
            return str(error.value)
        finally:
            engine.dispose()
    assert _leaks(duplicate_error(1)) != []                            # 대조: 기본 설정은 인자를 그대로 싣는다
    assert _leaks(duplicate_error(2, hide_parameters=True)) == []


def _pdf(text):
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 50), text, fontname="korea")
        return document.tobytes()


def test_overlong_file_name_is_stored_under_a_bounded_name_instead_of_failing_with_the_path(client):
    """수정 전: 파일 시스템 한도를 넘는 이름은 저장 단계의 OS 오류(저장 경로 전체가 든 문장)로 500이 됐다."""
    aid = new_app(client)
    name = "가상인주민등록초본" * 40 + ".pdf"                           # 1,080바이트 + 확장자
    response = client.post(f"/api/applications/{aid}/documents", data={"slot_key": SLOT},
                           files={"file": (name, _pdf("SYNTHETIC"), "application/pdf")})
    assert response.status_code == 200
    with models.get_session() as session:
        (row,) = session.exec(select(Document).where(Document.application_id == aid)).all()
    stored = common.STORAGE.parent / row.file_path
    assert stored.is_file() and len(stored.name.encode("utf-8")) <= documents._MAX_NAME_BYTES and stored.suffix == ".pdf"
    assert response.json()["file_name"] == stored.name


@pytest.mark.skipif(not hasattr(applications, "applicant_identity"), reason="savings-officer applicant projection")
def test_applicant_never_receives_the_signature_storage_location(client):
    stored = {"name": "가상인", "birth": "1999-01-01", "pledge_signature_path": "storage/signatures/DS-2026-000001_identity_pledge.PDF",
              "pledge_signature_kind": "uploaded"}
    shown = applications.applicant_identity(stored)
    assert shown == {**stored, "pledge_signature_path": "identity-pledge.pdf"}
    assert stored["pledge_signature_path"].startswith("storage/")       # 저장된 값은 그대로다
    assert applications.applicant_identity({}) == {} and applications.applicant_identity(None) == {}
    aid = new_app(client)
    with models.get_session() as session:
        application = session.get(models.Application, aid)
        application.identity_json = stored
        session.add(application); session.commit()
    body = client.get(f"/api/applications/{aid}").json()
    assert body["identity_json"]["pledge_signature_path"] == "identity-pledge.pdf"
    assert "storage/" not in repr(body) and "signatures" not in repr(body)


def test_access_log_drops_the_query_string():
    """youth: 담당자 목록 검색어(신청자 이름)가 접근 로그에 남지 않는다. 필터가 없는 저장소(검색어 없음)는 건너뛴다."""
    import logging

    from demo.backend import main

    if not hasattr(main, "AccessLogWithoutQuery"):
        pytest.skip("no query-string search in this backend")
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1:1", "GET", "/api/officer/applications?q=%EA%B0%80%EC%83%81%EC%9D%B8&page=1", "1.1", 200), None)
    assert main.AccessLogWithoutQuery().filter(record) is True
    line = record.getMessage()
    assert "/api/officer/applications?(생략)" in line and "%EA%B0%80" not in line and "200" in line
    plain = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                              ("127.0.0.1:1", "GET", "/api/health", "1.1", 200), None)
    main.AccessLogWithoutQuery().filter(plain)
    assert plain.getMessage().endswith('"GET /api/health HTTP/1.1" 200')
    assert any(isinstance(item, main.AccessLogWithoutQuery) for item in logging.getLogger("uvicorn.access").filters)


def test_officer_form_layout_does_not_carry_the_template_storage_location(tmp_path):
    """youth: 담당자 서식 편집 응답의 layout에 서식 파일 저장 위치가 없다(파일은 file_url로 연다)."""
    try:
        from demo.backend.api import posting_workspace
    except ImportError:
        pytest.skip("no posting workspace in this backend")
    from datetime import datetime
    from types import SimpleNamespace

    stored = {"template": "postings/7/form-0a1b2c.pdf", "fields": {}, "page_sizes": [{"width": 595, "height": 842}]}
    row = SimpleNamespace(id=3, posting_id=7, file_name="FAKE-서식.pdf", layout_json=stored, confirmed_hash=None,
                          updated_at=datetime(2026, 3, 3, 9, 0, 0))
    view = posting_workspace._form_dict(row)
    assert "template" not in view["layout"] and "form-0a1b2c" not in repr(view)
    assert view["file_url"] == "/api/officer/postings/7/workspace/forms/3.pdf"
    assert stored["template"] == "postings/7/form-0a1b2c.pdf"          # 저장된 값은 그대로다
