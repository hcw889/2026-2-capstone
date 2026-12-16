"""같은 브라우저에서 본인 확인 후 이미 제출한 신청을 다시 연다."""

import re

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import select

from ..owner_cookie import COOKIE_PATTERN, is_owner, migrate_owner
from ..models import Application, STATUS_DECIDED, STATUS_REVIEWING, STATUS_SUBMITTED, get_session
from ..rules.programs import DOUBLE_SAVINGS
from .intake import current_intake

router = APIRouter(prefix="/api/applicant", tags=["applications"])


class IdentityCheck(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    birth: str = Field(pattern=r"^[0-9]{8}$")
    phone_end: str = Field(pattern=r"^[0-9]{4}$")


def _submitted(request: Request, response: Response) -> list[Application]:
    response.headers["Cache-Control"] = "private, no-store"
    # 요청에 들어온 번호만 조회하고 저장된 소유자 해시와 대조한다. 이름으로 전체 신청을 검색하지 않는다.
    ids = {int(m[1]) for key in request.cookies if (m := COOKIE_PATTERN.fullmatch(key)) and int(m[1]) < 2**63}
    if not ids:
        return []
    with get_session() as session:
        rows = session.exec(select(Application).where(
            Application.id.in_(ids), Application.program_code == DOUBLE_SAVINGS,
            Application.status.in_([STATUS_SUBMITTED, STATUS_REVIEWING, STATUS_DECIDED]),
        ).order_by(Application.submitted_at.desc(), Application.id.desc()))
        return [row for row in rows if is_owner(row, request)]


@router.get("/resume")
def availability(request: Request, response: Response):
    return {"available": bool(_submitted(request, response)), "can_start": current_intake()["phase"] == "open"}


@router.post("/resume")
def resume(body: IdentityCheck, request: Request, response: Response):
    name = re.sub(r"\s+", "", body.name)
    results = []
    for row in _submitted(request, response):
        verified = row.identity_json or {}
        if (name and name == verified.get("name")
                and body.birth == str(verified.get("birth", "")).replace("-", "")
                and body.phone_end == str(verified.get("phone", ""))[-4:]):
            migrate_owner(response, request, row)
            results.append({"id": row.id, "application_no": row.application_no,
                            "submitted_at": row.submitted_at.isoformat(timespec="minutes") if row.submitted_at else None})
    return results
