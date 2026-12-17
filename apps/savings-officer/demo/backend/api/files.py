"""권한 검사된 원본 파일의 인라인 스트리밍 (R4.1).

이 API는 저장용 주소나 자동 저장 응답을 따로 만들지 않는다. 12-17부터 담당자 원본 뷰어의
'내려받기' 링크가 이 inline 주소를 그대로 받아 저장한다(R4.1의 예외, 기관 결정 D20 전 기본값).
`Content-Disposition`은 항상 `inline`, `Cache-Control`은 `no-store`로 응답한다.
뷰어(pdf.js / img)는 응답 바이트를 받아 렌더링하므로 기기로 전송되지 않는다는
보장은 아니다. 브라우저 바깥의 보관·접근·파기 정책은 기관이 정해야 한다.

`tests/run_p4_scenarios.py`는 별도 저장을 유발하는 구현 토큰도 확인한다.
"""

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ..document_version import document_version
from ..models import STATUS_CANCELLED, Application, Document, get_session
from .common import STORAGE

router = APIRouter(prefix="/api/files", tags=["files"])

#: 확장자 → MIME. 브라우저가 인라인으로 렌더할 수 있는 형식만 둔다.
#: 알 수 없는 형식을 application/octet-stream으로 내보내면 브라우저가 곧바로
#: 파일 저장을 시작한다 — 그래서 목록에 없는 형식은 아예 거절한다.
INLINE_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}

#: 반드시 이 값이어야 한다. 검증 스크립트가 응답 헤더로 직접 확인한다.
DISPOSITION = "inline"

#: 신청자 접근 검사(applicant_access / generic_access)가 이 요청에 허락한 신청 번호를 남기는 요청 상태 이름.
#: 담당자 열람은 남기지 않는다(담당자는 모든 원본을 볼 수 있다).
#: 이 값이 없으면 처리기의 재확인은 하지 않는다. 신청자 경로를 여는 접근 검사를 새로 만들면 반드시 남긴다
#: (11-29 문서 번호 재사용, tests/test_file_owner_recheck.py, CI 필수).
AUTHORIZED_APPLICATION = "applicant_authorized_application"


def _resolve(file_path: str) -> Path:
    """DB의 상대 경로 → 실제 파일. 저장소 밖으로 나가는 경로는 막는다."""
    root = STORAGE.resolve()
    target = (STORAGE.parent / file_path).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(400, "허용되지 않은 파일 경로입니다.")
    if not target.is_file():
        raise HTTPException(404, "원본 파일을 찾을 수 없습니다.")
    return target


@router.get("/{document_id}")
def stream_document(document_id: int, request: Request = None, version: str | None = None) -> FileResponse:
    """업로드 원본을 브라우저 안에서 그대로 연다.

    `review_payload.documents[].file_ref`가 가리키는 주소가 이것이다
    (`engine_adapter.inject_file_refs`).

    11-29: 신청자 요청이면, 여기서 찾은 서류가 접근 검사가 허락한 **그 신청의 것**인지 다시 확인한다. 접근 검사와 이
    조회는 같은 문서 번호로 따로 찾는데, SQLite는 가장 큰 번호의 행을 지우면 그 번호를 다음 행에 다시 준다 — 그 사이에
    신청자가 자기 서류를 지우고 다른 신청자의 업로드가 그 번호를 받으면 다른 사람의 원본이 나갔다(실제 서버 재현).
    ``request``는 서버가 넣는다(요청 없이 직접 부르는 내부 도구는 검사 대상이 아니다).
    """
    authorized = getattr(request.state, AUTHORIZED_APPLICATION, None) if request is not None else None
    with get_session() as s:
        row = s.get(Document, document_id)
        if row is None:
            raise HTTPException(404, "서류를 찾을 수 없습니다.")
        if authorized is not None and row.application_id != authorized:
            # 접근 검사의 거절과 같은 응답(없는 서류·남의 서류를 구별해 드러내지 않는다).
            raise HTTPException(403, "신청자 본인만 접근할 수 있습니다.", headers={"Cache-Control": "private, no-store"})
        if authorized is None:
            # 담당자 열람: 신청자가 취소한 신청은 담당자 화면에서 숨긴다(api/officer.py의 _require_visible).
            # 신청자 본인(authorized가 있음)은 마이페이지에서 자기 원본을 계속 본다.
            application = s.get(Application, row.application_id)
            if application is not None and application.status == STATUS_CANCELLED:
                raise HTTPException(404, "신청자가 취소한 신청입니다.", headers={"Cache-Control": "private, no-store"})
        if version is not None and version != document_version(row):
            raise HTTPException(404, "원본 서류가 변경되었습니다. 목록을 다시 확인해 주세요.",
                                headers={"Cache-Control": "private, no-store"})
        file_path = row.file_path
        file_format = (row.file_format or "").lower()

    media_type = INLINE_MEDIA_TYPES.get(file_format)
    if media_type is None:
        raise HTTPException(
            415, f"브라우저에서 바로 볼 수 없는 형식입니다: {file_format or '알 수 없음'}"
        )

    target = _resolve(file_path)
    # 한글 파일명이 그대로 들어간다. RFC 5987 표기를 함께 실어 브라우저가 깨진
    # 이름으로 저장 대화상자를 띄우는 일을 막는다.
    name = quote(target.name)
    return FileResponse(
        target,
        media_type=media_type,
        headers={
            "Content-Disposition": f"{DISPOSITION}; filename*=UTF-8''{name}",
            # 시연 중 캐시된 예전 파일이 보이면 판독 결과와 원본이 어긋나 보인다.
            "Cache-Control": "no-store",
        },
    )
