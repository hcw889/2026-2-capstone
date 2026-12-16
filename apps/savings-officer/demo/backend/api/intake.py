"""Live savings intake policy. Eligibility rules remain pinned to each application."""
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlmodel import select

from ..models import SavingsIntakeVersion, get_session, session_transaction
from ..officer_auth import session_expiry
from ..rules.programs import DOUBLE_SAVINGS, get_program

router = APIRouter(tags=["savings intake"])
KST = timezone(timedelta(hours=9))
ADMIN_PATH = "/api/officer/programs/double_savings/intake"


def now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


class IntakeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0, strict=True)
    enabled: StrictBool
    starts_at: str
    ends_at: str


def _minute(value: str) -> datetime:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise HTTPException(400, "한국 시간으로 날짜와 시각을 분 단위까지 입력해 주세요.")


def _recent(limit: int = 1) -> list[SavingsIntakeVersion]:
    with get_session() as session:
        return list(session.exec(select(SavingsIntakeVersion).order_by(
            SavingsIntakeVersion.version.desc()).limit(limit)).all())


def _times(row: SavingsIntakeVersion) -> dict:
    return {"enabled": row.enabled, "starts_at": row.starts_at.isoformat(timespec="minutes"),
            "ends_at": row.ends_at.isoformat(timespec="minutes")}


def _status(row: SavingsIntakeVersion | None) -> dict:
    if row is None:
        program = get_program(DOUBLE_SAVINGS)
        start, end = program.apply_period
        return {"enabled": False, "phase": "open", "refresh_ms": 30000,
                "starts_at": f"{start}T{program.detail.apply_open_time}",
                "ends_at": f"{end}T{program.detail.apply_close_time}"}
    now = now_kst()
    phase, boundary = "open", None
    if row.enabled:
        if now < row.starts_at:
            phase, boundary = "upcoming", row.starts_at
        elif now >= row.ends_at:
            phase = "closed"
        else:
            boundary = row.ends_at
    refresh = min(30000, int((boundary - now).total_seconds() * 1000) + 100) if boundary else 30000
    return {**_times(row), "phase": phase, "refresh_ms": refresh}


def current_intake() -> dict:
    rows = _recent()
    return _status(rows[0] if rows else None)


def public_period(code: str, criteria: dict) -> dict:
    """Expose the live intake alongside the original document eligibility rules."""
    if code != DOUBLE_SAVINGS:
        return {"application_period": criteria["application_period"],
                "application_period_2": criteria.get("application_period_2")}
    window = current_intake()
    return {"intake": window, "application_period": [window["starts_at"][:10], window["ends_at"][:10]],
            "application_period_2": None}


def unavailable_message(intake: dict) -> str | None:
    if intake["phase"] == "upcoming":
        return f"아직 접수 전입니다. {intake['starts_at'].replace('T', ' ')}(한국 시간)부터 신청할 수 있습니다."
    if intake["phase"] == "closed":
        return "신청 접수가 마감되었습니다."
    return None


def require_open(code: str) -> None:
    if code == DOUBLE_SAVINGS:
        message = unavailable_message(current_intake())
        if message:
            raise HTTPException(409, message)


@router.get("/api/programs/double_savings/intake")
def get_intake(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return current_intake()


@router.get(ADMIN_PATH)
def officer_intake(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "private, no-store"
    admin = session_expiry(request, require_center=True) is not None
    rows = _recent(10 if admin else 1)
    latest = rows[0] if rows else None
    return {**_status(latest), "can_edit": admin, "version": latest.version if latest else 0,
            "history": [{**_times(row), "version": row.version,
                         "changed_at": row.changed_at.isoformat(timespec="seconds"),
                         "changed_by": row.changed_by} for row in rows] if admin else []}


@router.put(ADMIN_PATH)
def update_intake(body: IntakeUpdate, request: Request, response: Response) -> dict:
    if session_expiry(request, require_center=True) is None:
        raise HTTPException(403, "센터 관리자만 신청 기간을 변경할 수 있습니다.")
    start, end = _minute(body.starts_at), _minute(body.ends_at)
    if start >= end:
        raise HTTPException(400, "종료일시는 시작일시보다 늦어야 합니다.")
    # Hold the same SQLite writer reservation as draft creation and final submission.
    with session_transaction():
        rows = _recent()
        if body.version != (rows[0].version if rows else 0):
            raise HTTPException(409, "신청 기간이 변경되었습니다. 최신 설정을 확인해 주세요.")
        with get_session() as session:
            session.add(SavingsIntakeVersion(
                version=body.version + 1, enabled=body.enabled, starts_at=start, ends_at=end,
                changed_at=now_kst(), changed_by="센터 관리자",
            ))
            session.commit()
        return officer_intake(request, response)
