"""담당자 목록의 현재 검색 결과를 정해진 열만 담은 엑셀로 제공한다."""
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import select

from .. import generic_programs as generic
from ..models import ProgramApplicationSnapshot, ProgramPosting, SubsidyItem, get_session
from ..rules.programs import JOB_PACKAGE
from ..rules.subsidy import ITEM_ORDER, get_limit
from ..rules.roles import ROLE_CITY, ROLE_PROVINCE
from ..xlsx_sheet import build_xlsx
from .officer import JOB_QUEUES, application_list_data

router = APIRouter(prefix="/api/officer", tags=["officer"])
SHEET_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_COLUMNS = ("신청번호", "시군", "읍면동", "접수일시", "AI 판정", "확인 항목 수", "미비 서류 수", "처리 상태", "보완 상태")
SUPPLEMENT = {"open": "보완 요청 중", "expired": "보완 기한 지남", "submitted": "보완 제출"}
STALE = "목록이 변경되었습니다. 새로고침한 뒤 다시 저장해 주세요."


class VisibleRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    application_id: int = Field(gt=0)
    revision: int | None


class SheetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: str
    program: str
    region: str | None = None
    town: str | None = None
    status: str | None = None
    ai_status: str | None = None
    submitted_from: str | None = None
    submitted_to: str | None = None
    sort: str | None = None
    queue: str | None = None
    q: str | None = None
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=200)
    total: int = Field(gt=0)
    visible: list[VisibleRow] = Field(min_length=1, max_length=200)


def _sheet_row(row: dict) -> list:
    status = row["ai_status"]
    return [
        row["application_no"], row["region"], row["town"],
        (row["submitted_at"] or "").replace("T", " ")[:16],
        "미심사" if not status else "적합" if status == "PASS" else "확인 필요",
        row["check_count"], row["missing_count"], row["decision_label"] or "미처리",
        SUPPLEMENT.get(row["supplement_state"], ""),
    ]


@router.post("/application-sheet.xlsx")
def application_sheet(body: SheetRequest) -> Response:
    if body.role not in (ROLE_CITY, ROLE_PROVINCE):
        raise HTTPException(403, "이 역할에서는 신청 목록을 저장할 수 없습니다.")
    name = "청년취업지원패키지"
    posting_id = None
    if body.program != JOB_PACKAGE:
        if not generic.is_generic(body.program):
            raise HTTPException(404, "사업을 찾을 수 없습니다.")
        posting_id = int(body.program.removeprefix("posting_"))
        with get_session() as session:
            posting = session.get(ProgramPosting, posting_id)
            if not posting or posting.rule_code is not None:
                raise HTTPException(404, "사업을 찾을 수 없습니다.")
        name = f"범용AI_공고{posting_id}"

    # 화면의 페이지와 버전을 먼저 대조한다. 표에 넣는 값은 모두 서버에서 다시 읽는다.
    filters = body.model_dump(exclude={"page", "page_size", "total", "visible"})
    rows = application_list_data(**filters, page=1, page_size=None)["rows"]
    start = (body.page - 1) * body.page_size
    current = rows[start:start + body.page_size]
    if len(rows) != body.total or [(r["application_id"], r["revision"]) for r in current] != [
        (r.application_id, r.revision) for r in body.visible
    ]:
        raise HTTPException(409, STALE)

    if posting_id is not None:
        with get_session() as session:
            ids = set(session.exec(select(ProgramApplicationSnapshot.application_id).where(
                ProgramApplicationSnapshot.posting_id == posting_id
            )))
        if any(r["application_id"] not in ids for r in rows):
            raise HTTPException(409, STALE)

    if body.program == JOB_PACKAGE and body.queue in JOB_QUEUES:
        columns = (*SHEET_COLUMNS[:4], "지원 항목", "처리 상태", "보완 상태")
        items = {row["application_id"]: [] for row in rows}
        ids_to_read = list(items)
        order = {str(kind): index for index, kind in enumerate(ITEM_ORDER)}
        with get_session() as session:
            for start in range(0, len(ids_to_read), 500):
                query = select(SubsidyItem.application_id, SubsidyItem.item_type, SubsidyItem.count_index).where(
                    SubsidyItem.application_id.in_(ids_to_read[start:start + 500]))
                for identifier, kind, index in session.exec(query):
                    items[identifier].append((order[kind], index, f"{get_limit(kind).label} {index}회차"))
        values = [[*_sheet_row(row)[:4], ", ".join(label for _, _, label in sorted(items[row["application_id"]])),
                   JOB_QUEUES[row["job_queue"]],
                   SUPPLEMENT.get(row["supplement_state"], "")] for row in rows]
    else:
        columns, values = SHEET_COLUMNS, [_sheet_row(row) for row in rows]
    content = build_xlsx(f"{name} 신청 목록", columns, values)
    filename = f"{name}_신청목록_{datetime.now():%Y%m%d}.xlsx"
    return Response(content, media_type=SHEET_MEDIA_TYPE, headers={
        "Content-Disposition": f"attachment; filename=\"application-sheet.xlsx\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "private, no-store",
    })
