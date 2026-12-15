"""담당자 신청 목록 표 저장 (묶음 B3, 2026-12-15).

이 파일은 P4 허용 목록(`tests/run_p4_scenarios.py` `OFFICER_SHEET_ALLOWLIST`)에 올라 있다.
'담당자는 원본 서류를 화면에서만 본다' 원칙을 신청 목록 표에 한해서만 넓힌다.
- 원본 서류와 파일 주소는 담지 않는다. 아래 SHEET_COLUMNS에 적은 열만 xlsx로 준다.
- 범위(역할·시군·읍면동)와 정렬은 담당자 목록 API(`api/officer.py` `list_applications`)를 그대로 쓴다.
- 열과 역할은 도청 결정 전 기본값이다. 성명·계좌번호·연락처 같은 신청서 입력값은 넣지 않는다.
  도청이 정하면 SHEET_COLUMNS와 SHEET_ROLES만 바꾼다.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from ..rules.programs import DOUBLE_SAVINGS
from ..rules.roles import ROLE_CITY, ROLE_PROVINCE, get_role
from ..rules.supplement import STATE_EXPIRED, STATE_OPEN, STATE_SUBMITTED
from ..xlsx_sheet import build_xlsx
from .officer import list_applications

router = APIRouter(prefix="/api/officer", tags=["officer sheet"])

#: 표를 저장할 수 있는 역할(도청 결정 전 기본값). 역할은 화면 범위일 뿐 계정별 권한이 아니다.
SHEET_ROLES = frozenset({ROLE_CITY, ROLE_PROVINCE})

SUPPLEMENT_LABELS = {STATE_OPEN: "보완 요청 중", STATE_EXPIRED: "보완 기한 지남", STATE_SUBMITTED: "보완 제출"}

SHEET_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _minute(value: str | None) -> str:
    return value.replace("T", " ")[:16] if value else ""


#: (머리글, 목록 행 → 값). 목록 API 행(`api/officer.py` `_row`)에 있는 값만 쓴다.
SHEET_COLUMNS: tuple[tuple[str, Callable[[dict[str, Any]], Any]], ...] = (
    ("신청번호", lambda row: row.get("application_no") or ""),
    ("시군", lambda row: row.get("region") or ""),
    ("읍면동", lambda row: row.get("town") or ""),
    ("접수일시", lambda row: _minute(row.get("submitted_at"))),
    ("AI 판정", lambda row: row.get("ai_status_label") or ""),
    ("점수", lambda row: row.get("total_score")),
    ("미비 서류 수", lambda row: row.get("missing_count")),
    ("처리 상태", lambda row: row.get("decision_label") or "미처리"),
    ("보완 상태", lambda row: SUPPLEMENT_LABELS.get(row.get("supplement_state") or "", "")),
)


def sheet_rows(role: str, region: str | None, town: str | None) -> list[dict[str, Any]]:
    """담당자 목록과 같은 범위·정렬의 두배적금 행 전부(목록 API는 한 번에 200행까지라 쪽을 넘긴다)."""
    rows: list[dict[str, Any]] = []
    page = 1
    while True:
        data = list_applications(
            role=role, region=region, town=town, program=DOUBLE_SAVINGS, status=None, ai_status=None,
            submitted_from=None, submitted_to=None, sort=None, page=page, page_size=200,
        )
        rows.extend(data["rows"])
        if page >= data["page_count"]:
            return rows
        page += 1


@router.get("/application-sheet.xlsx")
def application_sheet(
    role: str = Query(ROLE_PROVINCE, description="city | province"),
    region: str | None = None,
    town: str | None = None,
) -> Response:
    """담당자 신청 목록 표(xlsx). 담당자 로그인이 필요하다(`/api/officer` 아래라 미들웨어가 보호)."""
    try:
        role_config = get_role(role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if role_config.key not in SHEET_ROLES:
        raise HTTPException(403, f"'{role_config.name}' 역할에서는 신청 목록 표를 저장할 수 없습니다.")
    rows = sheet_rows(role_config.key, region, town)
    content = build_xlsx(
        "두배적금 신청 목록",
        [title for title, _ in SHEET_COLUMNS],
        [[value(row) for _, value in SHEET_COLUMNS] for row in rows],
    )
    name = f"두배적금_신청목록_{datetime.now():%Y%m%d}.xlsx"
    return Response(
        content,
        media_type=SHEET_MEDIA_TYPE,
        headers={
            "Content-Disposition": f"attachment; filename=\"application-sheet.xlsx\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "private, no-store",
        },
    )
