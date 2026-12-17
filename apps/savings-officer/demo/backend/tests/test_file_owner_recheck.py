"""11-29: 원본 주소(`/api/files/{문서 번호}`)는 접근 검사가 허락한 그 신청의 서류만 내보낸다 (가상 자료만).

접근 검사(미들웨어)는 문서 번호로 서류를 찾아 그 신청의 소유자 쿠키를 확인하고, 처리기는 같은 번호로 서류를 **다시**
찾는다. SQLite는 가장 큰 번호의 행을 지우면 그 번호를 다음 행에 다시 준다. 그래서 두 조회 사이에 신청자 A가 자기 서류를
지우고 다른 신청자 B의 업로드가 그 번호를 받으면, A의 요청이 B의 원본을 받았다(실제 서버 재현: 처리기 조회를 3초 늦춘
검증용 shim, 11-29 RC PHASE A R3). 처리기는 이제 자기가 찾은 서류가 접근 검사가 허락한 신청의 것인지 다시 확인한다.
"""
import pymupdf
from sqlmodel import select

from demo.backend import models
from demo.backend.api import files
from demo.backend.officer_auth import COOKIE_NAME as OFFICER_COOKIE
from demo.backend.tests.security_support import authenticate_officer
from demo.backend.tests.test_portal_uploads import client, new_app  # noqa: F401 - fixture

SLOT = "resident_abstract"


def _pdf(text: str) -> bytes:
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 50), text, fontname="korea")
        return document.tobytes()


def _applicant_only(client):
    """youth의 공용 픽스처는 담당자로도 로그인해 둔다. 담당자는 모든 원본을 볼 수 있으므로 신청자 경로를 보려면 지운다."""
    client.cookies.delete(OFFICER_COOKIE)


def _post(client, aid, content, name):
    response = client.post(f"/api/applications/{aid}/documents", data={"slot_key": SLOT},
                           files={"file": (name, content, "application/pdf")})
    assert response.status_code == 200
    return response.json()["document_id"]


def test_reused_document_id_between_access_check_and_lookup_does_not_serve_another_applicants_file(client, monkeypatch):
    first = new_app(client)
    mine = _post(client, first, _pdf("SYNTHETIC APPLICANT A"), "FAKE-a.pdf")
    other = new_app(client)
    client.cookies.delete(f"savings_access_{other}")          # 이 브라우저는 A의 쿠키만 가진다
    _applicant_only(client)
    with models.get_session() as session:
        assert max(row.id for row in session.exec(select(models.Document)).all()) == mine  # 번호 재사용 조건
        mine_path = session.get(models.Document, mine).file_path
    secret = b"%PDF-1.4 SYNTHETIC APPLICANT B ORIGINAL"
    target = files.STORAGE / "documents" / "B-SYNTHETIC" / SLOT / ("b" * 32) / "FAKE-b.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(secret)
    original = files.get_session
    swapped = []

    def swap_then_lookup():
        # 접근 검사가 끝난 뒤, 처리기가 서류를 찾기 직전: A의 서류가 지워지고 B의 새 서류가 같은 번호를 받았다.
        if not swapped:
            swapped.append(True)
            with original() as session:
                session.delete(session.get(models.Document, mine))
                session.commit()
                session.add(models.Document(id=mine, application_id=other, slot_key=SLOT, file_format="pdf",
                                            file_path=str(target.relative_to(files.STORAGE.parent))))
                session.commit()
        return original()

    monkeypatch.setattr(files, "get_session", swap_then_lookup)
    response = client.get(f"/api/files/{mine}")
    assert swapped, "the handler did not look the document up again"
    assert response.status_code == 403
    assert response.headers["cache-control"] == "private, no-store"
    assert secret not in response.content
    assert mine_path != str(target.relative_to(files.STORAGE.parent))


def test_owner_still_opens_own_original(client):
    aid = new_app(client)
    content = _pdf("SYNTHETIC OWN ORIGINAL")
    document = _post(client, aid, content, "FAKE-own.pdf")
    _applicant_only(client)
    response = client.get(f"/api/files/{document}")
    assert response.status_code == 200 and response.content == content
    assert response.headers["content-disposition"].startswith("inline")


def test_direct_call_without_request_keeps_working(client):
    aid = new_app(client)
    content = _pdf("SYNTHETIC DIRECT CALL")
    document = _post(client, aid, content, "FAKE-direct.pdf")
    assert str(files.stream_document(document).path).endswith("FAKE-direct.pdf")   # 내부 도구(시드 검증)는 요청 없이 부른다


def test_officer_still_opens_any_original(client, monkeypatch):
    aid = new_app(client)
    content = _pdf("SYNTHETIC OFFICER VIEW")
    document = _post(client, aid, content, "FAKE-officer.pdf")
    client.cookies.delete(f"savings_access_{aid}")
    authenticate_officer(client, monkeypatch)
    response = client.get(f"/api/files/{document}")
    assert response.status_code == 200 and response.content == content


def test_officer_viewer_save_link_reuses_the_inline_original():
    """12-17: 담당자 원본 뷰어의 '내려받기'는 같은 권한 검사 inline 주소를 브라우저가 저장하게 할 뿐이다.

    새 서버 경로나 attachment 응답을 만들지 않고, P4 소스 검사는 이 뷰어 파일 하나만 더 허용한다(기관 결정 D20 전 기본값).
    """
    from demo.backend.tests.run_p4_scenarios import DEMO_ROOT, OFFICER_ORIGINAL_DOWNLOAD_ALLOWLIST, _scan

    assert set(OFFICER_ORIGINAL_DOWNLOAD_ALLOWLIST) == {"frontend/src/pages/officer/DocumentViewer.tsx"}
    viewer = (DEMO_ROOT / "frontend/src/pages/officer/DocumentViewer.tsx").read_text(encoding="utf-8")
    assert "href={doc.file_url}" in viewer and "download={doc.file_name}" in viewer
    assert "createObjectURL" not in viewer and "attachment" not in viewer.lower()
    assert files.DISPOSITION == "inline"
    assert _scan(DEMO_ROOT) == []
