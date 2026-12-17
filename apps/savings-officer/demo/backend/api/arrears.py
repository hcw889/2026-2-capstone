"""담당자 '적립금 납입 확인' API (묶음 B4, 2026-12-17).

시군·도 담당자가 참여자 명부 파일과 은행 입금 내역 파일(xlsx·CSV)을 올리면 대상 월 기준일까지의 미납·금액 차이·확인 필요·
납입을 가려 돌려준다. 규칙은 `rules/arrears.py`, 파일 읽기는 `arrears_files.py`(작업 프로세스)에 있다.
입금 파일이 적립금 내역 확인서(사람마다 한 줄, '최종납입일' 열)면 명부 없이도 대조한다(12-17 사용자 결정). 거래 내역은
지금처럼 명부가 있어야 한다.

- 로그인: `/api/officer/` 아래라 담당자 세션 미들웨어가 막는다(없으면 401).
- 역할: 시군·도만(`ARREARS_ROLES`). 시군 역할은 고른 시군의 참여자만 남긴다. 역할은 화면 범위일 뿐 계정 권한이 아니다.
- 저장하지 않는다: 올린 바이트는 메모리에서 작업 프로세스로 바로 넘기고(임시 파일 없음), DB·storage에 쓰지 않는다.
  응답은 `private, no-store`이고 기록(log)에는 개수만 남긴다.
- 결과 표(xlsx)는 같은 응답에 base64로 싣는다. 화면의 저장 버튼(`ArrearsSheetButton.tsx`, P4 `OFFICER_ARREARS_ALLOWLIST`)이
  그 바이트를 이 PC에 저장한다. 열은 `rules/arrears.sheet_header`(거래 내역·확인서별)이며 연락처·계좌번호는 없다
  (기관 결정 D19 전 기본값).
- 사진·PDF는 읽지 않는다(판독은 개발 중, 12-17 사용자 결정). 판독 차례(ocr_gate.reserve)를 쓰지 않는다.
"""
from __future__ import annotations

import base64
import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse

from .. import ocr_gate
from ..arrears_files import read_table
from ..rules.arrears import (
    DEFAULT_DUE_DAY,
    DEPOSIT_ALIASES,
    DUE_DAYS,
    KIND_CONFIRMATION,
    KIND_LABELS,
    MONTHLY_DEPOSIT,
    REGIONS,
    ROSTER_ALIASES,
    STATUS_LABELS,
    STATUS_ORDER,
    ArrearsInputError,
    check,
    find_table,
    month_ok,
    sheet_header,
    sheet_rows,
)
from ..rules.roles import ROLE_CITY, ROLE_PROVINCE, get_role
from ..xlsx_sheet import build_xlsx

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/officer/arrears", tags=["officer arrears"])

#: 납입 확인을 쓸 수 있는 역할(시군 = 미납 안내, 도 = 전체 확인). 화면 `arrears-model.ts`의 ARREARS_ROLES와 같다.
ARREARS_ROLES = frozenset({ROLE_CITY, ROLE_PROVINCE})
#: 파일 하나의 크기 상한. 한 달 입금 내역·명부는 수백 KB 안팎이다.
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
#: 작업 프로세스의 파일 읽기 시한(초). 넘기면 그 프로세스를 종료하고 503.
READ_SECONDS = 20

#: arrears_files.read_table의 거절 코드 → 안내 문구.
FILE_ERRORS = {
    "empty": "빈 파일입니다.",
    "pdf": "PDF 입금 내역 판독은 개발 중입니다. 엑셀(.xlsx)이나 CSV로 올려 주세요.",
    "image": "사진 입금 내역 판독은 개발 중입니다. 엑셀(.xlsx)이나 CSV로 올려 주세요.",
    "xls": "엑셀 97-2003 형식(.xls)이나 암호가 걸린 엑셀은 읽지 못합니다. 엑셀에서 '다른 이름으로 저장 → Excel 통합 문서(.xlsx)'나 CSV로 저장해 올려 주세요.",
    "html": "은행 화면에서 저장한 '엑셀' 가운데 실제로는 웹 문서(HTML)인 파일이 있습니다. 엑셀에서 연 뒤 .xlsx나 CSV로 다시 저장해 올려 주세요.",
    "zip_not_xlsx": "압축 파일은 받지 않습니다. 엑셀(.xlsx)이나 CSV로 올려 주세요.",
    "encrypted": "암호가 걸린 파일은 읽지 못합니다. 암호를 풀고 다시 저장해 올려 주세요.",
    "too_large": "파일이 너무 큽니다. 대상 월 자료만 남겨 다시 저장해 올려 주세요.",
    "too_many_rows": "행이 20,000개를 넘습니다. 대상 월 자료만 남겨 다시 저장해 올려 주세요.",
    "doctype": "엑셀 파일 구조가 올바르지 않습니다. 엑셀에서 다시 저장해 올려 주세요.",
    "unreadable": "파일을 읽지 못했습니다. 엑셀(.xlsx)이나 CSV(쉼표로 나눈 글자 파일)인지 확인해 주세요.",
}
FILE_LABELS = {"roster": "참여자 명부", "deposits": "입금 내역"}
BUSY_MESSAGE = "지금 파일을 읽는 다른 작업이 있습니다. 잠시 후 다시 대조해 주세요."


def _scope(role: str, region: str | None) -> tuple[Any, str | None]:
    try:
        role_config = get_role(role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if role_config.key not in ARREARS_ROLES:
        raise HTTPException(403, f"'{role_config.name}' 역할에서는 적립금 납입 확인을 쓸 수 없습니다. 시군·도 역할로 바꿔 주세요.")
    if role_config.key != ROLE_CITY:
        return role_config, None
    if region not in REGIONS:
        raise HTTPException(400, "시군 역할은 14개 시군 가운데 하나를 골라야 합니다.")
    return role_config, region


@router.get("/rules")
def arrears_rules(role: str = Query(ROLE_PROVINCE, description="city | province")) -> dict[str, Any]:
    """화면 안내용 기준값(가정값 포함). 판정은 하지 않는다."""
    _scope(role, REGIONS[0])
    return {
        "monthly_amount": MONTHLY_DEPOSIT,
        "due_days": [{"day": day, "label": label} for day, label in DUE_DAYS.items()],
        "default_due_day": DEFAULT_DUE_DAY,
        "regions": list(REGIONS),
        "accepted": ["xlsx", "csv"],
        "in_development": ["pdf", "jpg", "png"],
        "max_bytes": MAX_UPLOAD_BYTES,
        "statuses": [{"key": key, "label": STATUS_LABELS[key]} for key in STATUS_ORDER],
        "roster_columns": {key: list(names) for key, names in ROSTER_ALIASES.items()},
        "deposit_columns": {key: list(names) for key, names in DEPOSIT_ALIASES.items()},
        "deposit_kinds": [{"key": key, "label": label, "roster_required": key != KIND_CONFIRMATION}
                          for key, label in KIND_LABELS.items()],
    }


def _bytes_of(upload: UploadFile, kind: str) -> bytes:
    data = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"{FILE_LABELS[kind]}: 파일이 5MB를 넘습니다. 대상 월 자료만 남겨 올려 주세요.")
    if not data:
        raise HTTPException(400, f"{FILE_LABELS[kind]}: {FILE_ERRORS['empty']}")
    return data


def _grid(data: bytes, kind: str) -> dict[str, Any]:
    """파일 바이트 → 칸 격자. 작업 프로세스에서 읽는다(격리가 꺼진 시험·도구는 이 자리에서)."""
    try:
        raw = ocr_gate.run_isolated_aside(read_table, data, seconds=READ_SECONDS)
    except ocr_gate.ReadStopped as stopped:
        if stopped.code == "READ_BUSY":  # 앞선 파일 작업이 아직 끝나지 않았다
            raise HTTPException(503, BUSY_MESSAGE, headers={"Retry-After": "10"}) from None
        # 시한 초과·작업 프로세스 종료: 이 파일을 읽다가 멈췄다. 일부만 읽은 결과는 쓰지 않는다.
        raise HTTPException(400, f"{FILE_LABELS[kind]}: {FILE_ERRORS['unreadable']}") from None
    except ocr_gate.ReadError:
        raise HTTPException(400, f"{FILE_LABELS[kind]}: {FILE_ERRORS['unreadable']}") from None
    error = raw.get("error") if isinstance(raw, dict) else "unreadable"
    if error:
        raise HTTPException(400, f"{FILE_LABELS[kind]}: {FILE_ERRORS.get(error, FILE_ERRORS['unreadable'])}")
    return raw


@router.post("/check")
def check_arrears(
    month: str = Form(..., description="YYYY-MM"),
    due_day: int = Form(DEFAULT_DUE_DAY),
    roster: UploadFile | None = File(None),
    deposits: UploadFile = File(...),
    role: str = Query(ROLE_PROVINCE, description="city | province"),
    region: str | None = Query(None),
) -> JSONResponse:
    """명부와 입금 파일을 맞춘 결과와 결과 표(xlsx, base64). 아무것도 저장하지 않는다.

    명부(``roster``)는 입금 파일이 적립금 내역 확인서일 때 고르지 않아도 된다. 거래 내역인데 명부가 없으면 400.
    """
    role_config, scope_region = _scope(role, region)
    if not month_ok(month):
        raise HTTPException(400, "대상 월은 2026-12처럼 YYYY-MM으로 주세요.")
    if due_day not in DUE_DAYS:
        raise HTTPException(400, "기준일은 15일 또는 20일입니다.")
    roster_raw = _grid(_bytes_of(roster, "roster"), "roster") if roster is not None else None
    deposit_raw = _grid(_bytes_of(deposits, "deposits"), "deposits")
    try:
        roster_table = find_table(roster_raw, "roster") if roster_raw is not None else None
        result = check(roster_table, find_table(deposit_raw, "deposits"), month=month, due_day=due_day, region=scope_region)
    except ArrearsInputError as exc:
        raise HTTPException(400, str(exc)) from None
    result["scope"] = {"role": role_config.key, "role_name": role_config.name, "region": scope_region}
    place = scope_region or "전체"
    name = f"적립금_납입확인_{month}_{place}_{datetime.now():%Y%m%d}.xlsx"
    content = build_xlsx(f"적립금 납입 확인 {month}", list(sheet_header(result)), sheet_rows(result))
    result["sheet"] = {"filename": name, "xlsx_base64": base64.b64encode(content).decode("ascii")}
    summary = result["summary"]
    _log.info("적립금 납입 확인: 역할=%s 입금파일=%s 명부=%d명 범위=%d명 미납=%d 금액차이=%d 확인필요=%d 납입=%d 맞지않은줄=%d",
              role_config.key, result["kind"], (result["roster"] or {}).get("rows", 0), summary["total"], summary["unpaid"],
              summary["amount_mismatch"], summary["needs_review"], summary["paid"], summary["unmatched_deposits"])
    return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
