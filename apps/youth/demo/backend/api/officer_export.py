"""담당자 목록의 현재 검색 결과를 정해진 열만 담은 엑셀로 제공한다."""
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlmodel import select

from .. import generic_programs as generic
from ..job_fields import current_values
from ..models import (Application, ProgramApplicationSnapshot, ProgramPosting, Review,
                      SUBMITTED_STATUSES, SubsidyItem, get_session)
from ..rules.programs import JOB_PACKAGE
from ..rules.subsidy import ITEM_ORDER, get_limit
from ..rules.roles import ROLE_CITY, ROLE_PROVINCE
from ..xlsx_sheet import build_xlsx
from .officer import JOB_QUEUES, application_list_data

router = APIRouter(prefix="/api/officer", tags=["officer"])
SHEET_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_COLUMNS = ("신청번호", "시군", "읍면동", "접수일시", "AI 판정", "확인 항목 수", "미비 서류 수", "처리 상태", "보완 상태")
JOB_SHEET_COLUMNS = ("신청번호", "시군", "접수일시", "구분", "신청인", "은행", "계좌번호", "지급액", "처리 상태", "보완 상태")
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
    supplement_status: str | None = None
    q: str | None = None
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=200)
    total: int = Field(ge=0)
    visible: list[VisibleRow] = Field(max_length=200)
    all_statuses: bool = False
    job_sheet_version: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_page(self):
        # 현재 탭이 비어 있어도 다른 탭에 신청이 있으면 전체 저장이 가능하다.
        if self.total == 0:
            if not self.all_statuses or self.page != 1 or self.visible:
                raise ValueError("빈 탭에서는 전체 상태만 저장할 수 있습니다.")
        elif not self.visible:
            raise ValueError("화면에 표시된 신청 내역이 필요합니다.")
        return self


def _submitted_at(row: dict) -> str:
    return (row["submitted_at"] or "").replace("T", " ")[:16]


def _sheet_row(row: dict) -> list:
    status = row["ai_status"]
    return [
        row["application_no"], row["region"], row["town"], _submitted_at(row),
        "미심사" if not status else "적합" if status == "PASS" else "확인 필요",
        row["check_count"], row["missing_count"], row["decision_label"] or "미처리",
        SUPPLEMENT.get(row["supplement_state"], ""),
    ]


def _job_sheet_rows(rows: list[dict]) -> list[list]:
    """목록에서 확인한 신청만 다시 조회한다. 한 신청의 모든 회차를 한 줄로 합산한다."""
    result = []
    order = {str(kind): index for index, kind in enumerate(ITEM_ORDER)}
    with get_session() as session:
        for start in range(0, len(rows), 500):
            batch = rows[start:start + 500]
            ids = [r["application_id"] for r in batch]
            versions = {r["application_id"]: (r["application_no"], r["revision"]) for r in batch}
            # 금액을 먼저 읽고, 계좌를 조회할 때 보완 제출·취소 등 버전 변경을 마지막으로 확인한다.
            items = {identifier: [] for identifier in ids}
            for identifier, kind, index, amount in session.exec(
                select(SubsidyItem.application_id, SubsidyItem.item_type, SubsidyItem.count_index,
                       SubsidyItem.granted_amount).where(SubsidyItem.application_id.in_(ids))
            ):
                items[identifier].append((order[kind], index, f"{get_limit(kind).label} {index}회차", amount))

            accounts = {}
            query = (select(Application.id, Application.application_no, Application.form1_json,
                            Review.revision, Review.supplement_history_json, Review.supplement_targets_json)
                     .select_from(Application).outerjoin(Review, Review.application_id == Application.id)
                     .where(Application.id.in_(ids), Application.program_code == JOB_PACKAGE,
                            Application.status.in_(SUBMITTED_STATUSES)))
            for identifier, number, form, revision, history, targets in session.exec(query):
                if versions[identifier] != (number, revision):
                    raise HTTPException(409, STALE)
                values = current_values(form, history, targets)
                # 계좌번호는 문자열로 보존한다. 서명, 첨부, 기타 개인정보는 내보내지 않는다.
                accounts[identifier] = [
                    values[key].strip() if isinstance(values.get(key), str) else ""
                    for key in ("name", "bankName", "accountNo")
                ]
            if len(accounts) != len(batch):
                raise HTTPException(409, STALE)

            for row in batch:
                identifier = row["application_id"]
                lines = sorted(items[identifier])
                result.append([
                    row["application_no"], row["region"], _submitted_at(row),
                    ", ".join(line[2] for line in lines), *accounts[identifier],
                    sum(line[3] for line in lines), JOB_QUEUES[row["job_queue"]],
                    SUPPLEMENT.get(row["supplement_state"], ""),
                ])
    return result


@router.post("/application-sheet.xlsx")
def application_sheet(body: SheetRequest) -> Response:
    if body.role not in (ROLE_CITY, ROLE_PROVINCE):
        raise HTTPException(403, "이 역할에서는 신청 목록을 저장할 수 없습니다.")
    job_view = body.program == JOB_PACKAGE and body.queue in JOB_QUEUES
    if body.all_statuses and (not job_view or body.status or body.ai_status):
        raise HTTPException(400, "취업패키지 목록에서만 전체 상태를 저장할 수 있습니다.")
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
    filters = body.model_dump(exclude={"page", "page_size", "total", "visible", "all_statuses", "job_sheet_version"})
    listing = application_list_data(**filters, page=1, page_size=None, all_job_statuses=body.all_statuses)
    rows = listing["rows"]
    tab_rows = rows
    if body.all_statuses:
        if not rows or body.job_sheet_version != listing["job_sheet_version"]:
            raise HTTPException(409, STALE)
        # 전체 저장에서도 화면 버전은 현재 보완 필터로 좁힌 행과 비교한다.
        tab_rows = [row for row in rows if row["job_queue"] == body.queue
                    and (not body.supplement_status or row["supplement_state"] == body.supplement_status)]
    start = (body.page - 1) * body.page_size
    current = tab_rows[start:start + body.page_size]
    if len(tab_rows) != body.total or [(r["application_id"], r["revision"]) for r in current] != [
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

    if job_view:
        columns, values = JOB_SHEET_COLUMNS, _job_sheet_rows(rows)
        name += "_전체상태" if body.all_statuses else f"_{JOB_QUEUES[body.queue]}"
    else:
        columns, values = SHEET_COLUMNS, [_sheet_row(row) for row in rows]
    content = build_xlsx(f"{name} 신청 목록", columns, values, auto_filter=job_view)
    filename = f"{name}_신청목록_{datetime.now():%Y%m%d}.xlsx"
    return Response(content, media_type=SHEET_MEDIA_TYPE, headers={
        "Content-Disposition": f"attachment; filename=\"application-sheet.xlsx\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "private, no-store",
    })
