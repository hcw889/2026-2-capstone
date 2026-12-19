"""담당자 심사 화면 API (P4).

시행지침의 선발 절차는 읍·면·동 → 시군 → 도·청년허브센터로 올라간다. 같은 심사
화면을 쓰되 **보이는 범위**와 **가능한 액션**만 달라진다(`rules/roles.py`).

이 모듈이 지키는 것 둘:

  1. **다운로드 0회** — 원본은 `/api/files/{id}`가 `inline`으로만 흘린다. 여기서
     내려주는 것은 그 URL과 판독 결과뿐이고, 파일 바이트를 JSON에 싣지 않는다.
  2. **근거 ↔ 원본 위치 연결** — 심사표 항목마다 `source_document_id` + `bbox`를
     그대로 얹어 보낸다. "소득분위 초과"라고만 쓰면 담당자는 결국 원본을 뒤진다.

목록·정렬·정원 계산은 파이썬 메모리에서 한다. 동점자 우선순위(시행지침 ①~④)가
SQL ORDER BY로 표현하기 어려운 복합 키인데다, 데모 규모에서는 전건을 읽어도
비용이 없다. 실서비스로 옮길 때 `tiebreak_json`을 정렬 컬럼으로 승격하면 된다.
"""

import hashlib
import math

from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import select
from engine_v2.pipeline.privacy import mask_data

from ..ocr.base import without_open_error_text, without_storage_paths
from ..models import transactional_write
from ..review_revision import update_review, require_revision, MAX_EXPECTED_REVISION
from ..review_reasons import annotate_findings, project_reasons
from pydantic import StrictInt
from .. import generic_programs as generic
from ..generic_review import validate_decision, validate_bulk_decisions
from ..models import (
    CANCELLED_OFFICER_MESSAGE,
    STATUS_CANCELLED,
    STATUS_DECIDED,
    STATUS_DRAFT,
    STATUS_REVIEWING,
    SUBMITTED_STATUSES,
    UNASSIGNED_SLOT,
    Application,
    Document,
    Review,
    get_session,
)
from ..rules.ocr_trust import project_score_uncertainty

from ..rules.facts import extract_region, extract_town, job_officer_location
from ..rules.age_eligibility import assess_age
from ..rules.doc_types import DocType
from ..rules.programs import (
    DOUBLE_SAVINGS,
    JOB_PACKAGE,
    PROGRAMS,
    ProgramConfig,
)
from ..rules.required_docs import upload_slots
from ..rules.criteria import supplement_for_application
from ..rules.supplement import (
    FINAL_DECISIONS, MAX_REASON_LENGTH, MAX_TARGETS, STATE_OPEN, SUPPLEMENT_REQUEST_ROLES,
    archive_request, history_entry, officer_supplement_history, supplement_summary, supplement_state, supplement_view,
)
from ..rules.roles import (
    DECISION_APPROVE,
    DECISION_HOLD,
    DECISION_REJECT,
    ROLE_CITY,
    ROLE_ORDER,
    ROLE_PROVINCE,
    ROLE_TOWN,
    OfficerRole,
    action_of,
    decision_label,
    get_role,
)
from ..rules.self_check import item_numbers
from .common import (
    checklist_for,
    list_documents,
    list_documents_bulk,
    load_application,
    subsidy_estimate,
    subsidy_rows,
)
from .forms import form_links
from .job_support import job_support_summary
from ..job_fields import job_fields
from ..rules.supplement import MESSAGE_SLOT

get_program = generic.program

router = APIRouter(prefix="/api/officer", tags=["officer"])

#: 처리상태 필터 값. 미처리는 담당자 판단이 아직 없는 건이다.
PENDING = "pending"
DECISIONS = [DECISION_APPROVE, DECISION_HOLD, DECISION_REJECT]

#: AI 판정 필터 값 → 화면 표기.
AI_STATUS_LABELS = {
    "PASS": "적합",
    "FAIL": "부적합",
    "NEEDS_REVIEW": "확인필요",
}

#: 목록 컬럼. 계획서 3.2절 [A]의 컬럼 정의를 그대로 옮긴다.
LIST_COLUMNS = [
    {"key": "application_no", "label": "신청번호"},
    {"key": "name", "label": "성명"},
    {"key": "region", "label": "시군"},
    {"key": "ai_status", "label": "AI판정"},
    {"key": "total_score", "label": "점수"},
    {"key": "missing_count", "label": "미비서류"},
    {"key": "submitted_at", "label": "접수일시"},
    {"key": "decision", "label": "처리상태"},
]

#: 서류 컬럼 키의 접두사. 기존 컬럼 키(`name`·`region`…)와 같은 이름공간을 쓰므로
#: 접두사로 갈라 두어야 화면의 셀 분기가 섞이지 않는다.
DOC_COLUMN_PREFIX = "doc:"

#: 고정 컬럼에 안 잡히는 서류가 모이는 칸.
#:
#: 이 칸이 없으면 체크리스트에 슬롯이 하나 늘 때 그 서류가 목록에서 **조용히
#: 사라진다**. 조건부로만 붙는 서류(행정기관 기간제의 근로계약서, 복수 사업장의
#: 2번째 근로확인서류, 자필 서식5)와 어느 슬롯에도 못 붙은 병합 페이지가 여기 온다.
OTHER_DOC_COLUMN = "__other__"

#: 두배적금 목록의 서류 컬럼. `rules/required_docs._double_savings_checklist`가
#: 만드는 슬롯 키 순서를 그대로 따른다.
#:
#: 앞 4종은 전원 공통이라 헤더가 서류명을 쥐고 칸에는 상태만 들어간다. 마지막
#: `work_proof`만 근로유형에 따라 서류가 갈리므로(5종 중 택1) 칸에 서류명이 같이 뜬다.
DOC_COLUMNS: list[tuple[str, str]] = [
    ("resident_abstract", "초본"),
    ("nhis_payment", "건보료"),
    ("nhis_qualification", "자격확인"),
    ("nhis_acquisition_loss", "자격득실"),
    ("work_proof", "근로확인서류"),
    (OTHER_DOC_COLUMN, "기타"),
]

DOC_COLUMN_KEYS = {slot for slot, _ in DOC_COLUMNS}

#: 헤더가 서류명을 쥐는 칸. 이 칸들은 상태 점만 찍는다.
FIXED_DOC_COLUMNS = {
    "resident_abstract",
    "nhis_payment",
    "nhis_qualification",
    "nhis_acquisition_loss",
}

#: 서류 칸에 들어갈 짧은 이름.
#:
#: 체크리스트 라벨("근로확인서류(4대보험 가입내역 확인서)")에서 괄호 안을 되파지
#: 않는다 — 문구가 한 글자 바뀌면 조용히 틀린다. 짧은 이름은 목록 화면의 사정이지
#: 서류 규칙이 아니므로 `LIST_COLUMNS` 표기와 같은 자리에 둔다.
DOC_SHORT_BY_TYPE: dict[str, str] = {
    DocType.INSURANCE_4: "4대보험 가입내역",
    DocType.DAILY_WORK_RECORD: "일용근로내역서",
    DocType.BIZ_REG_PROOF: "사업자등록증명",
    DocType.FARM_BIZ_CERT: "농업경영체 증명서",
    DocType.FISHERY_BIZ_CERT: "어업경영체 증명서",
    DocType.LABOR_CONTRACT: "근로계약서 사본",
    DocType.ADMIN_INFO_CONSENT: "서식5 (자필)",
}

#: 서류 칸의 상태 표기. `None`은 아직 안 낸 서류다.
DOC_STATE_LABELS = {
    "PASS": "적합",
    "FAIL": "부적합",
    "NEEDS_REVIEW": "확인필요",
    None: "미제출",
}

def _doc_column(slot_key: str) -> str:
    """서류 슬롯이 들어갈 컬럼.

    복수 사업장 근무자는 슬롯이 `work_proof_1`·`work_proof_2`로 갈린다
    (`_double_savings_checklist`). 그 경우에도 근로확인서류 칸에 나란히 들어가야
    한다 — 사업장이 둘이라는 사실 자체가 그 칸에서 읽혀야 할 정보다.
    """
    if slot_key in DOC_COLUMN_KEYS:
        return slot_key
    if slot_key.startswith("work_proof"):
        return "work_proof"
    return OTHER_DOC_COLUMN


DEFAULT_PAGE_SIZE = 20

#: 시군별 정원의 단일 소스. 취업패키지는 정원 배지를 쓰지 않는다(선착순).
QUOTA = PROGRAMS[DOUBLE_SAVINGS].quota_by_region or {}


# ---------------------------------------------------------------- 조회 단위


class Entry:
    """신청 1건 + 심사 결과 1건. 목록·정원 계산이 공통으로 쓰는 묶음."""

    def __init__(self, app: Application, review: Review | None) -> None:
        self.app = app
        self.review = review
        program = get_program(app.program_code)
        self.program = program
        form1 = generic.officer_form_values(app) if generic.is_generic(app.program_code) else app.form1_json or {}
        self.name = str((app.identity_json or {}).get("name") or "") if generic.is_generic(app.program_code) else str(form1.get("name") or "")
        address = str(form1.get("address") or "")
        if app.program_code == JOB_PACKAGE:
            self.region, self.town = job_officer_location(address, program.target_regions)
        else:
            self.region = extract_region(address, program.target_regions)
            self.town = extract_town(address, self.region)

    @property
    def ai_status(self) -> str | None:
        return self.review.final_status if self.review else None

    @property
    def total_score(self) -> int | None:
        return self.review.total_score if self.review else None

    @property
    def tiebreak(self) -> list[float]:
        # 심사 결과가 없거나 점수제가 아닌 사업(선착순)이면 맨 뒤로 보낸다.
        # 점수순 목록에서 점수 없는 건이 앞줄을 차지하면 커트라인이 뒤틀린다.
        if self.review is None:
            return [999.0]
        return list(self.review.tiebreak_json or []) or [999.0]

    @property
    def decision(self) -> str | None:
        return self.review.officer_decision if self.review else None


def require_officer_visible(app: Application) -> None:
    """신청별 담당자 경로의 공통 확인. 취소한 신청은 숨기고(404), 작성 중인 신청은 아직 없는 것으로 본다."""
    if app.status == STATUS_CANCELLED:
        raise HTTPException(404, CANCELLED_OFFICER_MESSAGE)
    if app.status == STATUS_DRAFT:
        raise HTTPException(404, "아직 제출되지 않은 신청 건입니다.")


def _load_entries() -> list[Entry]:
    """제출된 신청 건 전부. 임시저장(draft)과 신청자가 취소한 건(cancelled)은 담당자에게 보이지 않는다."""
    with get_session() as s:
        apps = list(
            s.exec(select(Application).where(Application.status.in_(SUBMITTED_STATUSES))).all()
        )
        reviews = {r.application_id: r for r in s.exec(select(Review)).all()}
    return [Entry(a, reviews.get(a.id or 0)) for a in apps]


# ---------------------------------------------------------------- 목록 구분


#: 목록의 세 구분. 담당자가 지금 봐야 할 건(확인 필요)이 기본이다.
QUEUE_NEEDS_CHECK = "needs_check"
QUEUE_PASS = "pass"
QUEUE_DONE = "done"
QUEUES = (QUEUE_NEEDS_CHECK, QUEUE_PASS, QUEUE_DONE)

#: 검색어 길이 상한.
SEARCH_MAX = 50

#: 목록 정렬. 중요도순은 확인 필요 항목이 많은 건부터, 등록순은 먼저 접수한 건부터다.
SORTS = {
    "importance": "중요도순",
    "latest": "최신순",
    "submitted": "등록순",
    "score": "점수순 (두배적금)",
}


JOB_QUEUES = {"applied": "신청", "selected": "선정", "supplement": "보완요청", "rejected": "반려"}
JOB_SUPPLEMENT_STATES = (STATE_OPEN, "submitted", "expired")


def _job_final(review: Review | None) -> bool:
    # 읍면동의 서류 확인과 시군의 1차 선발도 approve를 쓰지만 최종 선정은 아니다.
    return bool(review and (review.officer_decision == DECISION_REJECT or
                (review.officer_decision == DECISION_APPROVE and review.officer_role == ROLE_PROVINCE)))


def job_queue(entry: Entry, now: datetime) -> str:
    if _job_final(entry.review):
        return "rejected" if entry.decision == DECISION_REJECT else "selected"
    if supplement_state(entry.review, now) in JOB_SUPPLEMENT_STATES:
        return "supplement"
    return "applied"


def queue_of(entry: Entry) -> str:
    """신청 건이 속한 구분.

    담당자 판단이 있으면(보류 포함) 처리 완료다. 판단이 없으면 AI 판정이 적합인
    건만 적합이고, 확인필요·부적합·미심사는 모두 확인 필요다. 사업 카드의 확인 필요
    건수(`api/postings.py`)도 이 함수로 센다 — 두 곳에 따로 쓰면 카드의 숫자와
    목록의 탭 숫자가 어긋난다.
    """
    if entry.decision:
        return QUEUE_DONE
    return QUEUE_PASS if entry.ai_status == "PASS" else QUEUE_NEEDS_CHECK


def _search_text(q: str | None) -> str:
    """검색어를 다듬는다. 앞뒤 공백을 떼고, 비어 있으면 검색하지 않는다."""
    text = (q or "").strip()
    if len(text) > SEARCH_MAX:
        raise HTTPException(400, f"검색어는 {SEARCH_MAX}자 이하로 입력해 주세요.")
    return text


def _matches(entry: Entry, needle: str) -> bool:
    """신청번호나 성명에 검색어가 들어 있는가. 대소문자는 가리지 않는다."""
    return (
        needle in (entry.app.application_no or "").casefold()
        or needle in entry.name.casefold()
    )


def _doc_cells(
    app: Application, documents: list[Document]
) -> tuple[list[dict[str, Any]], int]:
    """서류 칸들과 미비서류 수. **한 번의 훑기에서 둘 다 나온다.**

    미비서류 수 = 안 올린 필수 서류 + 올렸지만 적합이 아닌 서류 + 미배정 페이지.
    담당자가 목록에서 "이 건은 몇 군데를 봐야 하나"를 한 눈에 재는 값이고, 서류 칸은
    그 "몇 군데"가 **어디인지**다. 둘을 따로 계산하면 언젠가 반드시 어긋난다 —
    미비 3건인데 빨간 칸이 2개인 표는 담당자가 더 이상 믿지 않는다.

    반환 `(cells, missing)`.
    """
    by_slot = {d.slot_key: d for d in documents}
    cells: list[dict[str, Any]] = []
    missing = 0

    for req in upload_slots(checklist_for(app)):
        doc = by_slot.get(req.slot_key)
        status = doc.stage1_status if doc else None
        if doc is None:
            if req.required:
                missing += 1
        elif status != "PASS":
            missing += 1
        cells.append(
            {
                "column": _doc_column(req.slot_key),
                "slot_key": req.slot_key,
                "label": req.label,
                # 고정 컬럼은 헤더가 서류명을 쥔다. 칸마다 이름을 또 찍으면
                # 컬럼이 6개 늘어난 표가 읽을 수 없게 된다.
                "short_label": (
                    ""
                    if req.slot_key in FIXED_DOC_COLUMNS
                    else DOC_SHORT_BY_TYPE.get(req.doc_type, req.label)
                ),
                "status": status,
                "status_label": DOC_STATE_LABELS.get(status, "미제출"),
                "document_id": doc.id if doc else None,
                "required": req.required,
            }
        )

    # 어느 슬롯에도 배정되지 않은 병합 페이지도 확인 대상이다. 슬롯이 없으니
    # 고정 컬럼에 자리가 없고, 그래서 `기타` 칸이 필요하다.
    for d in documents:
        if d.slot_key != UNASSIGNED_SLOT:
            continue
        missing += 1
        cells.append(
            {
                "column": OTHER_DOC_COLUMN,
                "slot_key": UNASSIGNED_SLOT,
                "label": "미배정 페이지",
                "short_label": "미배정",
                "status": d.stage1_status,
                "status_label": DOC_STATE_LABELS.get(d.stage1_status, "미제출"),
                "document_id": d.id,
                "required": False,
            }
        )

    return cells, missing


# ---------------------------------------------------------------- 역할 범위


def _scope(
    role: OfficerRole, entries: list[Entry], region: str | None, town: str | None
) -> tuple[str, str, list[Entry]]:
    """역할에 따라 보이는 범위를 좁힌다.

    읍면동은 관할 읍면동 건만, 시군은 관할 시군 전체, 도는 14개 시군 전체를 본다.
    데모는 로그인이 없으므로 관할을 셀렉트로 고르는데, 아무것도 고르지 않은 채
    빈 화면을 보여주면 시연이 끊긴다. 그래서 **접수 건이 있는 첫 관할**을 자동으로
    집어 들고, 무엇이 선택됐는지 응답에 그대로 실어 화면 상단에 노출한다.
    """
    scoped = entries
    picked_region = ""
    picked_town = ""

    if role.requires_region:
        candidates = list(QUOTA)
        available = [r for r in candidates if any(e.region == r for e in entries)]
        picked_region = region or (
            available[0] if available else (candidates[0] if candidates else "")
        )
        scoped = [e for e in scoped if e.region == picked_region]

    if role.requires_town:
        towns = sorted({e.town for e in scoped if e.town})
        picked_town = town or (towns[0] if towns else "")
        # 취업패키지에서 행정동이 없는 주소끼리 빈 관할로 묶이지 않게 한다.
        scoped = [e for e in scoped if e.town == picked_town and (picked_town or e.app.program_code != JOB_PACKAGE)]

    return picked_region, picked_town, scoped


# ---------------------------------------------------------------- 정원 배지


def _cutoff(ranked: list["Entry"], limit: int) -> int | None:
    if limit <= 0 or len(ranked) < limit:
        return None
    return ranked[limit - 1].total_score


def _quota_rows(
    role: OfficerRole, entries: list[Entry], regions: list[str]
) -> list[dict[str, Any]]:
    """시군별 정원 대비 진행률 (전주 550 … 진안 15).

    커트라인은 고득점순으로 배정인원의 120%(시군 1차) / 100%(도 최종)에 해당하는
    자리의 점수다. 신청자가 그 자리 수에 못 미치면 커트라인이 없다.
    """
    rows: list[dict[str, Any]] = []
    for region in regions:
        limit = QUOTA.get(region)
        if limit is None:
            continue
        mine = [e for e in entries if e.region == region]
        ranked = sorted(
            [e for e in mine if e.review is not None], key=lambda e: e.tiebreak
        )
        limit_120 = math.ceil(limit * 1.2)
        rows.append(
            {
                "region": region,
                "quota": limit,
                "applied": len(mine),
                "selected": sum(1 for e in mine if e.decision == DECISION_APPROVE),
                "limit_120": limit_120,
                "cutoff_120": _cutoff(ranked, limit_120),
                "cutoff_100": _cutoff(ranked, limit),
                "role_cutoff": _cutoff(
                    ranked, math.ceil(limit * (role.quota_ratio or 1.2))
                ),
                "rate_percent": round(len(mine) / limit * 100, 1) if limit else 0.0,
            }
        )
    return rows


def _first_come_summary(program_code: str | None) -> dict[str, Any] | None:
    if program_code != JOB_PACKAGE:
        return None
    program = get_program(program_code)
    quota = program.quota_total or 0
    return {
        "program_code": program.code,
        "program_name": program.name,
        "quota": quota,
        **job_support_summary(quota),
        "supplement_days": program.supplement_days,
        "notice": "선착순 접수이며 예산 소진 시 조기 마감됩니다.",
    }


# ---------------------------------------------------------------- 목록


def _columns(program: str | None) -> list[dict[str, str]]:
    """목록 컬럼. 사업에 따라 서류 컬럼이 붙는다.

    취업패키지(선착순)에는 붙이지 않는다 — 항목 회차마다 서류가 늘어(면접비 3회면
    면접확인서 3장) 컬럼으로 고정할 수 없다. 그 목록에서 담당자가 먼저 보는 것은
    "무엇을 신청했나"이고, 그 자리는 `신청 항목` 컬럼이 쥐고 있다.

    서류 컬럼은 `미비서류` 바로 뒤에 온다. 개수를 보고 "어디가 걸렸나"로 눈이
    이어지는 순서다.
    """
    if generic.is_generic(program):
        return [column for column in LIST_COLUMNS if column["key"] != "total_score"]
    if program == JOB_PACKAGE:
        return list(LIST_COLUMNS)

    doc_columns = [
        {"key": f"{DOC_COLUMN_PREFIX}{slot}", "label": label}
        for slot, label in DOC_COLUMNS
    ]
    columns: list[dict[str, str]] = []
    for column in LIST_COLUMNS:
        columns.append(column)
        if column["key"] == "missing_count":
            columns.extend(doc_columns)
    return columns


def _row(
    entry: Entry, rank: int | None, documents: list[Document], now: datetime
) -> dict[str, Any]:
    app = entry.app
    # 서류 컬럼은 두배적금 체크리스트를 기준으로 짜여 있다. 사업 필터가 `전체`일 때
    # 같은 표에 섞이는 취업패키지 행의 슬롯을 여기에 쏟으면 전부 `기타`로 떨어져
    # 컬럼이 무의미해진다. 그 행은 빈 배열로 두고 화면이 "해당 없음"으로 그린다.
    doc_cells, missing = _doc_cells(app, documents)
    if app.program_code != DOUBLE_SAVINGS:
        doc_cells = []
    return {
        "application_id": app.id,
        "application_no": app.application_no,
        "criteria_version": app.criteria_version,
        **supplement_summary(entry.review, now),
        "name": entry.name,
        "region": entry.region,
        "town": entry.town,
        "program_code": app.program_code,
        "program_name": entry.program.name,
        "ai_status": entry.ai_status,
        "ai_status_label": AI_STATUS_LABELS.get(entry.ai_status or "", "미심사"),
        "total_score": entry.total_score,
        "max_total": (
            (entry.review.score_json or {}).get("max_total") if entry.review else None
        ),
        "missing_count": missing,
        "submitted_at": (
            app.submitted_at.isoformat(timespec="seconds") if app.submitted_at else None
        ),
        "status": app.status,
        "decision": entry.decision,
        "decision_label": decision_label(
            entry.review.officer_role if entry.review else None, entry.decision
        ),
        "officer_role": entry.review.officer_role if entry.review else None,
        "revision": entry.review.revision if entry.review else None,
        #: 담당자가 판단한 시각. 반려 목록의 처리일이다.
        "decided_at": (
            entry.review.decided_at.isoformat(timespec="seconds")
            if entry.review and entry.review.decided_at else None
        ),
        #: 반려 페이지에서 신청자에게 보낸 안내. 반려가 아니거나 일괄 반려면 None이다.
        "reject_notice": (
            entry.review.reject_notice
            if entry.review and entry.decision == DECISION_REJECT else None
        ),
        #: 시군 내 고득점순 순위. 커트라인 판단의 근거다.
        "rank": None if generic.is_generic(app.program_code) else rank,
        #: 서류 칸. 두배적금이 아니면 빈 배열이다.
        "documents": doc_cells,
    }


def _parse_day(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f"{field}은(는) YYYY-MM-DD 형식으로 주세요.") from None


def _rank_by_region(entries: list[Entry]) -> dict[int, int]:
    """시군 내 고득점순 순위.

    필터를 걸었다고 1등이 바뀌면 커트라인과 어긋난다. 그래서 순위는 언제나
    **필터 이전 전체**를 기준으로 매긴다.
    """
    ranks: dict[int, int] = {}
    for region in {e.region for e in entries}:
        ranked = sorted(
            [e for e in entries if e.region == region and e.review is not None],
            key=lambda e: e.tiebreak,
        )
        for i, entry in enumerate(ranked, start=1):
            ranks[entry.app.id or 0] = i
    return ranks


@router.get("/applications")
def list_applications(
    role: str = Query(ROLE_PROVINCE, description="town | city | province"),
    region: str | None = None,
    town: str | None = None,
    program: str | None = None,
    status: str | None = Query(None, description="pending | approve | hold | reject"),
    ai_status: str | None = Query(None, description="PASS | FAIL | NEEDS_REVIEW"),
    submitted_from: str | None = None,
    submitted_to: str | None = None,
    sort: str | None = Query(None, description="importance | latest | submitted | score"),
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    # 아래 인자는 기본값을 `Query(...)`가 아니라 `None`으로 둔다. 이 함수를 파이썬에서
    # 직접 부르는 코드가 새 인자를 안 넘겨도 예전과 똑같이 동작해야 한다.
    queue: str | None = None,
    q: str | None = None,
    supplement_status: str | None = None,
) -> dict[str, Any]:
    """접수 목록 (R4.4).

    정렬 기본값은 사업에 따라 갈린다 — 두배적금은 **점수순**, 취업패키지는
    **접수순**이다. 선발 방식이 점수제와 선착순으로 다르기 때문이다.

    `queue`는 needs_check | pass | done 중 하나이고, `q`는 신청번호나 성명에서 찾을
    글자(50자 이하)다.

    `queues`는 구분별 건수다. 관할·사업·검색어·기간까지만 건 뒤에 센다 — 구분과
    처리상태·AI판정 필터는 세는 데 넣지 않는다. 그래야 탭을 옮겨도 세 숫자가
    그대로이고, 셋을 더하면 그 조건에 맞는 전체 건수가 된다.
    """
    return application_list_data(
        role=role, region=region, town=town, program=program, status=status, ai_status=ai_status,
        submitted_from=submitted_from, submitted_to=submitted_to, sort=sort, queue=queue, q=q,
        page=page, page_size=page_size, supplement_status=supplement_status,
    )


def application_list_data(
    *, role: str, region: str | None, town: str | None, program: str | None,
    status: str | None, ai_status: str | None, submitted_from: str | None,
    submitted_to: str | None, sort: str | None, queue: str | None, q: str | None,
    page: int, page_size: int | None, all_job_statuses: bool = False,
    supplement_status: str | None = None,
) -> dict[str, Any]:
    """목록과 엑셀의 필터·정렬을 공유한다. 전체 범위(None)는 내부 호출에서만 쓴다."""
    try:
        role_config = get_role(role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    entries = _load_entries()
    picked_region, picked_town, scoped = _scope(role_config, entries, region, town)

    # 정원 배지는 필터와 무관하게 역할의 관할 전체를 기준으로 낸다. 필터를 걸 때마다
    # 진행률이 바뀌면 "정원 대비 얼마나 찼는가"라는 값의 뜻이 사라진다.
    quota_regions = [picked_region] if role_config.requires_region else list(QUOTA)
    quota = _quota_rows(role_config, entries, quota_regions)

    if status and status != PENDING and status not in DECISIONS:
        raise HTTPException(400, f"알 수 없는 처리상태: {status}")
    job_view = program == JOB_PACKAGE and queue in JOB_QUEUES
    if supplement_status is not None and (
        not job_view or queue != "supplement" or supplement_status not in JOB_SUPPLEMENT_STATES
    ):
        raise HTTPException(400, "취업패키지 보완요청 탭의 보완 상태를 확인해 주세요.")
    if queue and not job_view and queue not in QUEUES:
        raise HTTPException(400, f"알 수 없는 목록 구분: {queue}")
    needle = _search_text(q)
    day_from = _parse_day(submitted_from, "신청일 시작")
    day_to = _parse_day(submitted_to, "신청일 종료")

    # 구분별 건수를 세는 바탕: 관할 · 사업 · 검색어 · 기간.
    rows = scoped
    if program:
        rows = [e for e in rows if e.app.program_code == program]
    if needle:
        folded = needle.casefold()
        rows = [e for e in rows if _matches(e, folded)]
    if day_from:
        rows = [
            e for e in rows if e.app.submitted_at and e.app.submitted_at.date() >= day_from
        ]
    if day_to:
        rows = [
            e for e in rows if e.app.submitted_at and e.app.submitted_at.date() <= day_to
        ]
    now = datetime.now()
    def group(entry: Entry) -> str:
        return job_queue(entry, now) if job_view else queue_of(entry)

    queue_counts = dict.fromkeys(JOB_QUEUES if job_view else QUEUES, 0)
    supplement_counts = dict.fromkeys(JOB_SUPPLEMENT_STATES, 0)
    for e in rows:
        bucket = group(e)
        queue_counts[bucket] += 1
        if job_view and bucket == "supplement":
            supplement_counts[supplement_state(e.review, now)] += 1
    # 처리 완료 가운데 반려한 건. 목록의 '반려' 탭 건수이며 처리 완료 건수에 이미 들어 있다.
    rejected_count = sum(1 for e in rows if e.decision == DECISION_REJECT)

    # 전체 저장 시 화면에 없는 다른 탭과 페이지의 변경도 확인한다.
    sheet_version = {}
    if job_view and role in (ROLE_CITY, ROLE_PROVINCE):
        digest = hashlib.sha256()
        digest.update(f"{role}|{picked_region}|{picked_town}|".encode())
        for entry in sorted(rows, key=lambda e: e.app.id):
            revision = entry.review.revision if entry.review else None
            state = supplement_state(entry.review, now)
            digest.update(f"{entry.app.id}:{revision}:{group(entry)}:{state};".encode())
        sheet_version["job_sheet_version"] = digest.hexdigest()

    if queue and not (job_view and all_job_statuses):
        rows = [e for e in rows if group(e) == queue]
        if supplement_status:
            rows = [e for e in rows if supplement_state(e.review, now) == supplement_status]
    if ai_status:
        rows = [e for e in rows if e.ai_status == ai_status]
    if status == PENDING:
        rows = [e for e in rows if not e.decision]
    elif status:
        rows = [e for e in rows if e.decision == status]

    default_sort = (
        "submitted"
        if program and (generic.is_generic(program) or get_program(program).selection == "first_come")
        else "score"
    )
    sort_key = sort or default_sort
    if sort_key not in SORTS:
        raise HTTPException(400, f"알 수 없는 정렬: {sort_key}")
    # 등록순이 모든 정렬의 바탕이다. 같은 값끼리는 먼저 접수한 건이 앞에 선다.
    rows = sorted(rows, key=lambda e: (e.app.submitted_at or datetime.max, e.app.id or 0))
    counts: dict[int, int] = {}
    if sort_key == "importance":
        # 확인 필요 항목이 많을수록 위로. 순서를 정하려면 이 쪽만이 아니라 전체 행을 세야 한다.
        counts = _check_counts(rows)
        rows = sorted(rows, key=lambda e: -counts[e.app.id or 0])
    elif sort_key == "latest":
        rows = sorted(rows, key=lambda e: (e.app.submitted_at is not None, e.app.submitted_at or datetime.min, e.app.id or 0), reverse=True)
    elif sort_key == "score":
        rows = sorted(rows, key=lambda e: e.tiebreak)

    ranks = _rank_by_region(entries)
    total = len(rows)
    page = max(1, page)
    page_size = max(1, total) if page_size is None else max(1, min(page_size, 200))
    start = (page - 1) * page_size
    window = rows[start : start + page_size]
    if sort_key != "importance" and not job_view:
        counts = _check_counts(window)

    # 서류 상태는 **이 페이지의 행만** 필요하다. 행마다 조회하면 한 페이지에
    # 쿼리가 행 수만큼 나간다 — `IN` 하나로 읽고 신청 건별로 나눠 준다.
    docs_by_app = list_documents_bulk([e.app.id or 0 for e in window])

    return {
        "role": _role_dict(role_config, program),
        "scope": {
            "region": picked_region,
            "town": picked_town,
            "region_locked": role_config.requires_region,
            "town_locked": role_config.requires_town,
            "regions": list(QUOTA),
            "towns": sorted(
                {
                    e.town
                    for e in entries
                    if e.town and (not picked_region or e.region == picked_region)
                }
            ),
        },
        "filters": {
            "programs": [{"code": c, "name": p.name} for c, p in PROGRAMS.items()],
            "ai_statuses": [{"value": k, "label": v} for k, v in AI_STATUS_LABELS.items()],
            "statuses": [
                {"value": PENDING, "label": "미처리"},
                *[{"value": a.key, "label": a.result_label} for a in role_config.actions],
            ],
            "sorts": [{"value": key, "label": label} for key, label in SORTS.items()],
            "applied": {
                "program": program,
                "status": status,
                "ai_status": ai_status,
                "submitted_from": submitted_from,
                "submitted_to": submitted_to,
                "sort": sort_key,
                "queue": queue or None,
                **({"supplement_status": supplement_status} if supplement_status else {}),
                "q": needle or None,
            },
        },
        "columns": _columns(program),
        "quota": quota,
        "first_come": _first_come_summary(program),
        "queues": queue_counts,
        **({"supplement_counts": supplement_counts} if job_view else {}),
        **sheet_version,
        "rejected": rejected_count,
        "total": total,
        "page": page,
        "page_size": page_size,
        "page_count": max(1, math.ceil(total / page_size)),
        "rows": [
            {**_row(e, ranks.get(e.app.id or 0), docs_by_app.get(e.app.id or 0, []), now),
             **({"job_queue": group(e)} if job_view else {}),
             "check_count": counts.get(e.app.id or 0, 0)}
            for e in window
        ],
    }


def _role_dict(role: OfficerRole, program: str | None = None) -> dict[str, Any]:
    # 취업패키지는 선착순이다. 점수제 사업의 단계·배정 비율은 적용하지 않는다.
    job = program == JOB_PACKAGE
    stage = {ROLE_TOWN: "서류 확인", ROLE_CITY: "1차 선발", ROLE_PROVINCE: "최종 선정"}
    return {
        "key": role.key,
        "name": role.name,
        "stage": stage[role.key] if job else role.stage,
        "scope": role.scope,
        "requires_region": role.requires_region,
        "requires_town": role.requires_town,
        "quota_ratio": None if job else role.quota_ratio,
        "can_bulk": role.can_bulk,
        "notes": ["접수 순서대로 심사합니다. 예산 소진 시 조기 마감됩니다."] if job else role.notes,
        "actions": [
            {
                "key": a.key,
                "label": a.result_label if job and a.key == DECISION_APPROVE else a.label,
                "result_label": a.result_label,
                "tone": a.tone,
            }
            for a in role.actions
        ],
    }


@router.get("/roles")
def list_roles() -> list[dict[str, Any]]:
    """역할 전환 셀렉트가 쓰는 목록 (R4.5)."""
    return [_role_dict(get_role(k)) for k in ROLE_ORDER]


# ---------------------------------------------------------------- 심사 상세


def _document_view(d: Document, labels: dict[str, str]) -> dict[str, Any]:
    """분할 뷰 좌측이 읽는 서류 한 건.

    `file_url`은 인라인 스트리밍 주소다. 다운로드 주소는 존재하지 않는다 (R4.1).
    """
    from engine_v2.pipeline.text_layer_trust import source_reason
    ocr = mask_data(d.ocr_json or {})
    # 11-28 이전에 저장된 '열 수 없는 파일' 사유에는 서버 저장 경로가 들어 있다: 응답에서는 뺀다.
    ocr["fields"] = without_open_error_text(ocr.get("fields") or {})
    # 그 밖의 저장 값(대체 사유·판독값·판정 사유)도 경로로 보이는 토막은 가려서 내보낸다(과거 행에 대한 두 번째 방어).
    ocr = without_storage_paths(ocr)
    stored_findings = without_storage_paths(mask_data(d.findings_json or []))
    file_name = d.file_path.replace("\\", "/").rsplit("/", 1)[-1]
    from ..document_version import document_version
    version = document_version(d)
    return {
        "document_id": d.id,
        "slot_key": d.slot_key,
        "label": labels.get(d.slot_key, "미배정 페이지"),
        "expected_doc_type": d.expected_doc_type,
        "detected_doc_type": d.doc_type,
        "classification_evidence": ocr.get("classification_evidence", ""),
        "status": d.stage1_status,
        "findings": stored_findings,
        # 담당자 화면용 분류·제목·설명(review_reasons, 응답 시점). findings는 저장값 그대로 둔다.
        "finding_views": annotate_findings(stored_findings, ocr.get("fields") or {}),
        "file_url": f"/api/files/{d.id}?version={version}",
        "document_version": version,
        "file_name": file_name,
        "file_format": (d.file_format or "").lower(),
        "page_index": d.page_index,
        "extracted": ocr.get("fields") or {},
        "bboxes": ocr.get("bboxes") or {},
        "ocr_confidence": ocr.get("confidence"),
        "ocr_tier": ocr.get("tier"),
        "ocr_engine": ocr.get("engine") or ocr.get("tier"),
        "ocr_fallback_reason": source_reason(d.doc_type, ocr.get("tier"), ocr.get("engine"),
                                             ocr.get("fallback_reason"), d.file_format) or None,
        "ocr_quality_note": ocr.get("quality_note") or None,
        "declared_issue_date": (
            d.declared_issue_date.isoformat() if d.declared_issue_date else None
        ),
        "uploaded_at": d.uploaded_at.isoformat(timespec="seconds"),
    }


def _eligibility(entry: Entry, items: dict[str, dict[str, Any]], documents=None) -> list[dict[str, Any]]:
    """자격요건 체크리스트 ①~④ (공고문).

    소득·거주지는 심사표 근거를, 연령·근로는 독립 자격 판정의 근거를 쓴다.
    근로 점수가 있다는 이유로 계속 근로 요건을 충족했다고 표시하지 않는다.
    """
    program = entry.program
    score = mask_data(entry.review.score_json or {}) if entry.review else {}
    form1 = entry.app.form1_json or {}
    age = assess_age(program, form1.get("birth"), entry.app.identity_json)

    rows: list[dict[str, Any]] = [
        {
            "key": "residence",
            "label": "① 거주지 — 공고일 기준 전북특별자치도 주민등록",
            "ok": bool(entry.region),
            "basis": (
                f"주소지 {entry.region} · {items.get('residence', {}).get('basis', '')}".strip(
                    " ·"
                )
                if entry.region
                else "주소에서 도내 시군을 확인하지 못했습니다."
            ),
        },
        {
            "key": "age",
            "label": f"② 연령 — {program.age_basis_date.isoformat()} 기준 만 18~39세",
            "ok": age.status == "PASS",
            "basis": age.basis,
        },
    ]
    # 근로요건이 있는 사업에서만 근로기간을 본다. 취업패키지의 자격요건은
    # 사업계획서상 "나이, 거주지 등"이 전부다.
    if program.has_work_requirement:
        work = ((entry.review.review_payload_json or {}).get("work_continuity") or {}) if entry.review else {}
        rows.append(
            {
                "key": "work",
                "label": "③ 근로 — 공고일 기준 계속 근로 중",
                "ok": work.get("status") == "MET",
                "source_document_ids": [e["document_id"] for e in (work.get("evidence") or [])
                                        if isinstance(e, dict) and e.get("document_id") is not None],
                "basis": work.get("basis", "근로 계속성 판정 근거가 없어 담당자 확인이 필요합니다."),
            }
        )
    if program.has_income_requirement:
        rows.append(
            {
                "key": "income",
                "label": "④ 소득 — 가구 기준 중위소득 140% 이하",
                "ok": score.get("income_status") == "MET",
                **({"unverified_ocr_source": True} if items.get("income", {}).get("unverified_ocr_source") else {}),
                "basis": items.get("income", {}).get("basis", "소득을 확인할 수 없습니다."),
            }
        )
    from ..rules.ocr_trust import project_eligibility_uncertainty
    return project_eligibility_uncertainty(rows, documents) if documents is not None else rows


#: 엔진 2단계가 잡는 제외 사유 → 화면 표기. 실서비스에서는 행복e음·일모아 조회 자리다.
EXCLUSION_CODES = {
    "DUPLICATE_APPLICATION": "동일 사업 중복 신청",
    "EXCEEDED_SUPPORT_COUNT": "지원 가능 횟수 초과",
    "OTHER_PROGRAM_CONFLICT": "유사 자산형성사업 동시 수혜",
}

#: 서식2 자가진단에서 제외대상과 직접 이어지는 문항.
SELF_CHECK_EXCLUSION_ITEMS = {
    "6": "제외 대상(유사 자산형성사업 수혜자·직업군인·수급자 등) 해당 시 선정 취소에 동의",
    "8": "중도해지 사유(사망·전출·부정수급 등) 확인",
}


def _exclusions(entry: Entry) -> list[dict[str, Any]]:
    """제외대상 조회 결과.

    데모는 행복e음·일모아 연동이 비목표(C3)라, 자가진단 답변과 엔진 2단계 판정으로
    같은 자리를 채운다. 실연동 시 이 목록의 `source`만 바뀐다.
    """
    answers = entry.app.self_check_json or {}
    asked = set(item_numbers(entry.app.program_code))
    rows: list[dict[str, Any]] = []
    for no, label in SELF_CHECK_EXCLUSION_ITEMS.items():
        if int(no) not in asked:
            # 취업패키지 자가진단은 나이·거주 2문항뿐이라 제외대상 문항이 없다.
            continue
        answer = str(answers.get(no) or answers.get(int(no)) or "")
        rows.append(
            {
                "label": f"자가진단 {no}. {label}",
                "answer": answer or "미응답",
                "ok": answer == "예",
                "source": "서식2 자가진단",
            }
        )

    payload = mask_data(entry.review.review_payload_json or {}) if entry.review else {}
    hit = {r.get("code") for r in payload.get("reasons", [])}
    for code, label in EXCLUSION_CODES.items():
        rows.append(
            {
                "label": label,
                "answer": "해당" if code in hit else "해당 없음",
                "ok": code not in hit,
                "source": "엔진 2단계 (행복e음·일모아 조회 자리 — 데모는 미연동)",
            }
        )
    return rows


def _supplement_view(
    app: Application, program: ProgramConfig, review: Review | None
) -> dict[str, Any] | None:
    """담당자 화면의 보완 기한 카운트다운 (E12).

    "7일 내 서류 보완안내 / 미보완시 지원대상자 제외 및 후순위자 선정"이 사업계획서
    원문이다. 담당자가 이 건을 언제까지 붙들고 있어야 하는지가 숫자로 보여야 한다.
    """
    if app.program_code == JOB_PACKAGE:
        return supplement_view(review, supplement_for_application(app), officer=True)
    if not program.allows_supplement or review is None or review.supplement_deadline is None:
        return None
    deadline = review.supplement_deadline
    seconds = (deadline - datetime.now()).total_seconds()
    return {
        "days": program.supplement_days,
        "deadline": deadline.isoformat(timespec="seconds"),
        "days_left": max(0, math.ceil(seconds / 86400)),
        "hours_left": max(0, int(seconds // 3600)),
        "expired": seconds <= 0,
        "notice": (
            "보완 기한이 지났습니다. 미보완 시 지원대상에서 제외하고 후순위자를 선정합니다."
            if seconds <= 0
            else f"{program.supplement_days}일 내 보완 안내 대상입니다. "
            "미보완 시 후순위자로 교체됩니다."
        ),
    }


def _incoming_household_warnings(app: Application) -> list[dict[str, Any]]:
    """Project persisted incoming links; never reopen or rewrite an old Review.

    The source submission and its edge commit atomically. Draft/rolled-back
    sources do not become warnings. Return no household names or birth dates.
    """
    with get_session() as session:
        sources = session.exec(
            select(Application, Review).join(Review, Review.application_id == Application.id)
            .where(Application.program_code == app.program_code,
                   Application.status.in_(SUBMITTED_STATUSES), Application.id != app.id)
        ).all()
    warnings = []
    for source, source_review in sources:
        if source.created_at.year != app.created_at.year:
            continue
        links = (source_review.review_payload_json or {}).get("related_applications") or []
        if any(link.get("application_id") == app.id for link in links):
            from .common import document_fact
            from ..rules.ocr_trust import unverified_document
            qualifiers = [document_fact(d) for d in list_documents(source.id)
                          if d.doc_type == "건강보험자격확인서"]
            if not qualifiers or any(unverified_document(d) for d in qualifiers):
                warnings.append({
                    "code": "HISTORICAL_HOUSEHOLD_SOURCE_REVIEW", "severity": "NEEDS_REVIEW",
                    "message": f"연관 신청 {source.application_no}의 가구 연관 기록은 저장 이력입니다. "
                               "판독 근거가 미확인이므로 원본 재확인이 필요합니다.",
                    "unverified_ocr_source": True, "related_application_id": source.id,
                })
                continue
            warnings.append({
                "code": "HEALTH_INSURANCE_HOUSEHOLD_RECHECK",
                "message": f"연관 신청 {source.application_no}에서 가구원 중복이 확인되었습니다. "
                           "기존 결정과 메모는 보존되어 있습니다. 관련 신청을 확인하고 담당자가 재검토해 주세요.",
                "related_application_id": source.id,
            })
    return warnings


@router.get("/applications/{application_id}")
def review_detail(application_id: int, role: str = Query(ROLE_PROVINCE)) -> dict[str, Any]:
    """심사 상세 — 분할 뷰가 읽는 전부 (R4.2/R4.3).

    좌측 원본 뷰어는 `documents[].file_url`을, 우측 판독 결과는 `score_sheet`와
    `ai`를 읽는다. 심사표 항목을 클릭했을 때 좌측이 어디로 가야 하는지는
    `score_sheet.items[].source_document_id` + `bbox`가 알려준다.
    """
    try:
        role_config = get_role(role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    app = load_application(application_id)
    if app.status == STATUS_CANCELLED:
        raise HTTPException(404, CANCELLED_OFFICER_MESSAGE)
    if generic.is_generic(app.program_code):
        raise HTTPException(409, "이 사업은 신청 목록의 규칙 결과로 확인해 주세요.")
    require_officer_visible(app)

    with get_session() as s:
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()

    entry = Entry(app, review)
    checklist = checklist_for(app)
    labels = {r.slot_key: r.label for r in checklist}
    originals = list_documents(application_id)
    documents = [_document_view(d, labels) for d in originals]

    score = mask_data(review.score_json or {}) if review else {}
    score = project_score_uncertainty(score, documents)
    items = {i["key"]: i for i in score.get("items", [])}

    # 심사표 항목 → 좌측에서 열어야 할 서류. 클릭 한 번에 원본으로 가기 위한 연결이다.
    by_document = {d["document_id"]: d for d in documents}
    for item in score.get("items", []):
        target = by_document.get(item.get("source_document_id"))
        item["source_slot_key"] = target["slot_key"] if target else None
        item["source_file_url"] = target["file_url"] if target else None
        item["source_file_format"] = target["file_format"] if target else None

    payload = mask_data(review.review_payload_json or {}) if review else {}
    from ..rules.ocr_trust import project_historical_reasons
    eligibility = _eligibility(entry, items, documents)
    current_reasons = project_historical_reasons(
        project_reasons(payload.get("reasons", []), documents)
        + _incoming_household_warnings(app), eligibility, documents)
    # 과거 심사는 변경하지 않고 담당자 조회 시 대조 누락을 알린다.
    if entry.program.selection == "scored":
        from ..rules.household import household_source_warning, missing_household_source
        source_warning = household_source_warning()
        if missing_household_source([{"doc_type": d["detected_doc_type"], "fallback_reason": d["ocr_fallback_reason"]}
                                     for d in documents]) and not any(
                row.get("code") == source_warning["code"] for row in current_reasons):
            current_reasons.append(source_warning)
    evidence_review = any(row.get("unverified_ocr_source") for row in eligibility + current_reasons)
    supplement = _supplement_view(app, entry.program, review)
    policy = (_supplement_policy(app, review, role_config, checklist, originals)
              if app.program_code == JOB_PACKAGE else None)

    return {
        "application_id": app.id,
        "application_no": app.application_no,
        "criteria_version": app.criteria_version,
        "name": entry.name,
        **({"job_queue": job_queue(entry, datetime.now()),
            "can_reopen": bool(app.status == STATUS_DECIDED and _job_final(review)
                               and review.officer_role == role_config.key),
            "decision_history": list(reversed(review.decision_history_json or [])) if review else [],
            "closed_supplement_history": officer_supplement_history(review)
            if review and policy and policy["allowed"] and supplement is None else [],
            "job_fields": job_fields(app, subsidy_rows(application_id), review)}
           if app.program_code == JOB_PACKAGE else {}),
        # 본인인증 여부. 연락처 등 원문은 내보내지 않는다.
        "identity": {
            "verified": bool(app.identity_json),
            "method": (app.identity_json or {}).get("method"),
            "verified_at": (app.identity_json or {}).get("verified_at"),
            "pledge_signed": bool((app.identity_json or {}).get("pledge_signature_path")),
            # electronic(직접 서명) | uploaded(서명 파일)
            "pledge_kind": (app.identity_json or {}).get("pledge_signature_kind"),
        },
        "program_code": app.program_code,
        "program_name": entry.program.name,
        "region": entry.region,
        "town": entry.town,
        "status": app.status,
        "submitted_at": (
            app.submitted_at.isoformat(timespec="seconds") if app.submitted_at else None
        ),
        "ai": {
            "final_status": entry.ai_status,
            "final_status_label": AI_STATUS_LABELS.get(entry.ai_status or "", "미심사"),
            "stage1_status": review.stage1_status if review else None,
            "stage2_status": review.stage2_status if review else None,
            "recommended_action": payload.get("recommended_action", ""),
            # 신청 단위 사유는 서류별 실제 사유와 맞춰 보인다(review_reasons.project_reasons, 응답 시점).
            # 엔진이 저장한 원문은 stored_reasons(감사·진단용)와 각 사유의 origin에 그대로 남는다.
            "reasons": current_reasons,
            "evidence_review_required": evidence_review,
            "stored_reasons": payload.get("reasons", []),
        },
        "score_sheet": score,
        # 선발 방식이 갈리는 지점. 점수제는 심사표가, 선착순은 접수 순번과 보완
        # 기한이 판단 근거다.
        "selection": entry.program.selection,
        "subsidy": (
            subsidy_estimate(application_id) if entry.program.has_subsidy_items else None
        ),
        "supplement": supplement,
        "supplement_policy": policy,
        "documents": documents,
        # 작성 서식(P7, 선택). 업로드 서류와 같은 뷰어에서 나란히 본다 — 여기도
        # 인라인이라 다운로드 0회가 유지된다. 준비가 안 됐으면 빈 목록이다.
        "forms": form_links(application_id),
        "eligibility": eligibility,
        "exclusions": _exclusions(entry),
        "revision": review.revision if review else None,
        "decision": {
            "decision": entry.decision,
            "label": decision_label(review.officer_role if review else None, entry.decision),
            "memo": review.officer_memo if review else None,
            "officer_role": review.officer_role if review else None,
            "decided_at": (
                review.decided_at.isoformat(timespec="seconds")
                if review and review.decided_at
                else None
            ),
        },
        "role": _role_dict(role_config, app.program_code),
    }


# ---------------------------------------------------------------- 확인 필요 사유


#: SQLite 정수 범위. 이보다 큰 번호는 조회 자체가 오류가 되므로 없는 건으로 답한다.
_ID_LIMIT = 2**63


def _reason_findings(d: Document) -> list[dict[str, Any]]:
    """서류에 저장된 확인 사항. 심사 상세와 같은 방식으로 가린 뒤 세 값만 낸다."""
    rows: list[dict[str, Any]] = []
    for finding in mask_data(d.findings_json or []):
        if not isinstance(finding, dict):
            continue
        rows.append(
            {
                "code": str(finding.get("code") or ""),
                "message": str(finding.get("message") or ""),
                "severity": finding.get("severity") or d.stage1_status or "NEEDS_REVIEW",
            }
        )
    return rows


@router.get("/applications/{application_id}/reasons")
def review_reasons(application_id: int, role: str = Query(ROLE_PROVINCE)) -> dict[str, Any]:
    """이 건을 왜 확인해야 하는가 — 목록에서 행을 펼쳤을 때 읽는다.

    심사가 이미 저장해 둔 값만 쓴다: 적합이 아닌 서류와 그 확인 사항, 그리고 아직
    올리지 않은 필수 서류. 여기서 다시 판독하거나 판정하지 않는다. 역할과 404는
    심사 상세(`review_detail`)와 같게 다룬다.
    """
    try:
        get_role(role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if not 0 < application_id < _ID_LIMIT:
        raise HTTPException(404, "신청 건을 찾을 수 없습니다.")

    app = load_application(application_id)
    require_officer_visible(app)

    with get_session() as s:
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()
    entry = Entry(app, review)

    pending, missing, labels = _pending_reasons(app, list_documents(application_id))

    return {
        "application_id": app.id,
        "ai_status": entry.ai_status,
        "ai_status_label": AI_STATUS_LABELS.get(entry.ai_status or "", "미심사"),
        # 사유의 출처. 지금은 규칙 판정 결과뿐이다.
        "source": "rules",
        **({"program_notice": generic.NOTICE} if generic.is_generic(app.program_code) else {}),
        "documents": [
            {
                "slot_key": d.slot_key,
                "label": labels.get(d.slot_key, "미배정 페이지"),
                "status": d.stage1_status,
                "status_label": AI_STATUS_LABELS.get(d.stage1_status or "", "미심사"),
                "findings": _reason_findings(d),
            }
            for d in pending
        ],
        "missing": [{"slot_key": r.slot_key, "label": r.label} for r in missing],
    }


def _pending_reasons(app: Application, uploaded: list[Document]) -> tuple[list[Document], list[Any], dict[str, str]]:
    """확인 필요 사유의 바탕: 적합이 아닌 서류와 아직 올리지 않은 필수 서류.

    목록의 중요도순(`check_count`)과 행을 펼친 사유(`review_reasons`)가 같은 함수로
    센다 — 따로 세면 '확인 필요 3건'인데 펼치면 2개가 보이는 일이 생긴다.
    """
    checklist = checklist_for(app)
    labels = {r.slot_key: r.label for r in checklist}
    order = {r.slot_key: i for i, r in enumerate(checklist)}
    # 체크리스트 순서대로. 체크리스트에 없는 서류(미배정 페이지)는 맨 뒤다.
    uploaded = sorted(uploaded, key=lambda d: (order.get(d.slot_key, len(order)), d.id or 0))
    filled = {d.slot_key for d in uploaded}
    pending = [d for d in uploaded if d.stage1_status != "PASS"]
    missing = [r for r in upload_slots(checklist) if r.required and r.slot_key not in filled]
    return pending, missing, labels


def _check_counts(entries: list[Entry]) -> dict[int, int]:
    """신청 건별 확인 필요 항목 수. 담당자가 이미 판단한 건은 0이다."""
    docs = list_documents_bulk([e.app.id or 0 for e in entries])
    counts = {}
    for e in entries:
        if e.decision:
            counts[e.app.id or 0] = 0
            continue
        pending, missing, _ = _pending_reasons(e.app, docs.get(e.app.id or 0, []))
        counts[e.app.id or 0] = len(pending) + len(missing)
    return counts


# ---------------------------------------------------------------- 담당자 판단


class ReviewChangeRequest(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    role: str
    reason: str = Field(min_length=1, max_length=300)
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)


@router.post("/applications/{application_id}/reopen")
@transactional_write
def reopen_job_review(application_id: int, body: ReviewChangeRequest) -> dict[str, Any]:
    """같은 역할에서만 최종 결과를 회수한다. 보완 메시지는 별도로 전송한다."""
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    with get_session() as s:
        app = s.get(Application, application_id)
        if not app or app.program_code != JOB_PACKAGE:
            raise HTTPException(404, "취업지원 신청을 찾을 수 없습니다.")
        require_officer_visible(app)
        review = s.exec(select(Review).where(Review.application_id == application_id)).first()
        if not review or app.status != STATUS_DECIDED or not _job_final(review):
            raise HTTPException(409, "선정·반려 상태만 변경할 수 있습니다. 최신 상태를 확인해 주세요.")
        if review.officer_role != role.key:
            raise HTTPException(403, "기존 결과를 처리한 역할에서만 변경할 수 있습니다.")

        now = datetime.now()
        event = {
            "decision": review.officer_decision, "role": role.key, "memo": review.officer_memo,
            "notice": review.reject_notice, "revision": review.revision,
            "decided_at": review.decided_at.isoformat() if review.decided_at else None,
            "reopened_at": now.isoformat(), "reason": body.reason,
        }
        values = dict(officer_role=None, officer_decision=None, decided_at=None, reject_notice=None,
                      decision_history_json=[*(review.decision_history_json or []), event])
        # 결정 회수 시 완료된 보완도 이력으로 옮겨 신청 탭에서 다시 검토한다.
        if review.supplement_requested_at and review.supplement_targets_json:
            values.update(archive_request(review))
        revision = update_review(s, application_id, body.expected_revision, **values)
        app.status = STATUS_REVIEWING
        app.updated_at = now
        s.add(app)
        s.commit()
    return {"application_id": application_id, "revision": revision, "job_queue": "applied"}


class DecisionRequest(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str = ROLE_PROVINCE
    #: approve | hold | reject
    decision: str
    memo: str = ""
    #: 반려 페이지에서 쓴 신청자 안내. 반려가 아니면 무시한다.
    notice: str | None = Field(None, max_length=2000)


class BulkDecisionRequest(DecisionRequest):
    application_ids: list[int]
    expected_revisions: dict[int, Annotated[StrictInt, Field(ge=1, le=MAX_EXPECTED_REVISION)]] = Field(default_factory=dict)


@transactional_write
def _apply_decision(
    application_id: int, role: OfficerRole, decision: str, memo: str, notice: str | None = None, expected_revision: int | None = None
) -> dict[str, Any]:
    with get_session() as s:
        app = s.get(Application, application_id)
        if app is not None and app.status == STATUS_CANCELLED:
            # 신청자 취소와 같은 쓰기 예약 안에서 본다. 먼저 취소됐으면 판단이 취소를 덮어쓰지 않는다.
            raise HTTPException(404, CANCELLED_OFFICER_MESSAGE)
        if app is None or app.status == STATUS_DRAFT:
            raise HTTPException(404, "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()
        validate_decision(app, review, decision, memo)
        if review is None:
            raise HTTPException(400, "심사 결과가 없어 판단을 기록할 수 없습니다.")

        # 단건·일괄 판단으로 변경 사유와 이력 기록을 건너뛰지 못하게 한다.
        if app.program_code == JOB_PACKAGE and _job_final(review):
            if require_revision(expected_revision) != review.revision:
                raise HTTPException(409, {"code": "REVIEW_REVISION_CONFLICT",
                                          "message": "최신 심사 상태를 확인해 주세요."})
            raise HTTPException(409, "심사 결과 변경으로 신청 상태로 되돌린 후 처리해 주세요.")

        decided_at = datetime.now()
        values = dict(officer_role=role.key, officer_decision=decision,
                      officer_memo=memo, decided_at=decided_at)
        values["reject_notice"] = ((notice or "").strip() or None) if decision == DECISION_REJECT else None
        revision = update_review(s, application_id, expected_revision, **values)
        # 보류는 아직 처리 중이다. 승인·반려만 결정 완료로 올린다.
        app.status = STATUS_REVIEWING if decision == DECISION_HOLD else STATUS_DECIDED
        app.updated_at = datetime.now()
        s.add(app)
        s.commit()

    return {
        "application_id": application_id,
        "revision": revision,
        "decision": decision,
        "label": decision_label(role.key, decision),
        "officer_role": role.key,
        "memo": memo,
        "notice": notice if decision == DECISION_REJECT else None,
        "decided_at": decided_at.isoformat(timespec="seconds") if decided_at else None,
    }


def _check_action(role: OfficerRole, decision: str) -> None:
    if action_of(role, decision) is None:
        raise HTTPException(
            403, f"'{role.name}' 역할에서는 할 수 없는 처리입니다: {decision}"
        )


@router.post("/applications/{application_id}/decision")
def decide(application_id: int, body: DecisionRequest) -> dict[str, Any]:
    """승인 / 반려 / 보류 + 담당자 메모.

    같은 `approve`라도 역할에 따라 뜻이 다르다(서류 완비 확인 / 1차 선발 / 최종
    선정). 그래서 판단값과 함께 **어느 역할이 눌렀는지**를 반드시 남긴다.
    """
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    _check_action(role, body.decision)
    return _apply_decision(application_id, role, body.decision, body.memo, body.notice, body.expected_revision)


def _unchecked_numbers(application_ids: list[int]) -> list[str]:
    """고른 건 가운데 확인 필요 구분(`queue_of`)에 있는 건의 신청번호."""
    ids = sorted({i for i in application_ids if 0 < i < _ID_LIMIT})
    if not ids:
        return []
    with get_session() as s:
        apps = s.exec(select(Application).where(Application.id.in_(ids))).all()
        reviews = {
            r.application_id: r
            for r in s.exec(select(Review).where(Review.application_id.in_(ids))).all()
        }
    return [
        app.application_no or str(app.id)
        for app in apps
        if app.status in SUBMITTED_STATUSES
        and queue_of(Entry(app, reviews.get(app.id or 0))) == QUEUE_NEEDS_CHECK
    ]


@router.post("/applications/decisions")
@transactional_write
def decide_bulk(body: BulkDecisionRequest) -> dict[str, Any]:
    """목록에서 체크한 건을 한 번에 처리.

    읍·면·동은 구비서류를 건별로 확인하는 단계라 일괄 처리를 제공하지 않는다.
    권한 차이를 화면에서 바로 보이게 하려는 의도다 (R4.5).

    확인 필요 건(판단 없음 + 자동 판정이 적합이 아님)은 일괄 승인할 수 없다. 서류를
    보지 않은 통과를 막기 위해서다. 보류·반려는 일괄로 할 수 있다. 고른 건 중 하나라도
    걸리면 아무것도 처리하지 않고 409로 답한다.
    """
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if not role.can_bulk:
        raise HTTPException(
            403, f"'{role.name}' 역할은 건별 확인이 원칙이라 일괄 처리를 할 수 없습니다."
        )
    _check_action(role, body.decision)
    validate_bulk_decisions(body.application_ids, body.decision, body.memo)
    if body.decision == DECISION_APPROVE:
        unchecked = _unchecked_numbers(body.application_ids)
        if unchecked:
            action = action_of(role, DECISION_APPROVE)
            label = action.result_label if action else body.decision
            raise HTTPException(
                409,
                f"확인 필요 건은 일괄로 {label}할 수 없습니다. 심사 화면에서 서류를 확인한 뒤 "
                f"건별로 처리해 주세요: {', '.join(unchecked)}",
            )
    # No duplicate ID can increment twice; every selected row needs its own token.
    if len(set(body.application_ids)) != len(body.application_ids):
        raise HTTPException(400, "중복 신청 건은 일괄 처리할 수 없습니다.")
    if set(body.expected_revisions) != set(body.application_ids):
        require_revision(None)
    results = [
        _apply_decision(app_id, role, body.decision, body.memo, expected_revision=body.expected_revisions[app_id])
        for app_id in body.application_ids
    ]
    return {"processed": len(results), "results": results}


def _withdrawable(app: Application, review: Review | None) -> bool:
    return bool(app.status in SUBMITTED_STATUSES and app.status != STATUS_DECIDED
                and supplement_state(review, datetime.now()) in (STATE_OPEN, "expired"))


def _supplement_policy(app: Application, review: Review | None, role: OfficerRole,
                       checklist, originals: list[Document]) -> dict[str, Any]:
    policy = supplement_for_application(app)
    can_request = bool(
        policy["allowed"] and review and role.key in SUPPLEMENT_REQUEST_ROLES
        and review.officer_decision not in FINAL_DECISIONS
        and supplement_state(review, datetime.now()) != STATE_OPEN
    )
    current = {d.slot_key: d.id for d in originals}
    return {
        "allowed": policy["allowed"], "days": policy["days"], "can_request": can_request,
        "can_withdraw": bool(policy["allowed"] and _withdrawable(app, review)
                             and role.key in SUPPLEMENT_REQUEST_ROLES and role.key == review.supplement_requested_role),
        "request_roles": sorted(SUPPLEMENT_REQUEST_ROLES),
        "slots": [
            {"slot_key": req.slot_key, "label": req.label, "document_id": current.get(req.slot_key)}
            for req in upload_slots(checklist)
        ] if can_request else [],
    }


class SupplementTargetBody(BaseModel):
    model_config = {"extra": "forbid"}
    slot_key: str
    reason: str = ""


class SupplementRequestBody(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str = ROLE_PROVINCE
    targets: list[SupplementTargetBody] = Field(default_factory=list)
    message: str | None = None


def _supplement_conflict(code: str, message: str) -> HTTPException:
    return HTTPException(409, {"code": code, "message": message})


def _validated_targets(app: Application, targets: list[SupplementTargetBody]) -> list[dict[str, Any]]:
    """화면과 같은 한도로 다시 확인한다. 서류 칸은 이 신청의 체크리스트 업로드 칸만 받는다."""
    if not targets:
        raise HTTPException(400, "보완할 서류를 하나 이상 골라 주세요.")
    if len(targets) > MAX_TARGETS:
        raise HTTPException(400, f"한 번에 {MAX_TARGETS}개 서류까지 요청할 수 있습니다.")
    slots = {req.slot_key: req for req in upload_slots(checklist_for(app))}
    current = {d.slot_key: d.id for d in list_documents(app.id or 0)}
    seen: set[str] = set()
    stored: list[dict[str, Any]] = []
    for target in targets:
        key = target.slot_key.strip()
        if key in seen:
            raise HTTPException(400, "같은 서류를 두 번 고를 수 없습니다.")
        seen.add(key)
        req = slots.get(key)
        if req is None:
            raise HTTPException(400, "이 신청의 서류 칸이 아닙니다.")
        reason = target.reason.strip()
        if not reason:
            raise HTTPException(400, f"{req.label}의 보완 사유를 적어 주세요.")
        if len(reason) > MAX_REASON_LENGTH:
            raise HTTPException(400, f"보완 사유는 {MAX_REASON_LENGTH}자 이내로 적어 주세요.")
        stored.append({"slot_key": key, "label": req.label, "reason": reason, "document_id": current.get(key)})
    return stored


@transactional_write
def _apply_supplement_request(
    application_id: int, role: OfficerRole, targets: list[SupplementTargetBody], expected_revision: int | None,
    message: str | None = None,
) -> dict[str, Any]:
    with get_session() as s:
        app = s.get(Application, application_id)
        if app is not None and app.status == STATUS_CANCELLED:
            raise HTTPException(404, CANCELLED_OFFICER_MESSAGE)
        if app is None or app.status == STATUS_DRAFT:
            raise HTTPException(404, "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(select(Review).where(Review.application_id == application_id)).first()
        if review is None:
            raise HTTPException(400, "심사 결과가 없어 보완을 요청할 수 없습니다.")
        if app.program_code != JOB_PACKAGE:
            raise _supplement_conflict("SUPPLEMENT_NOT_ALLOWED", "이 사업에는 취업지원 보완을 요청할 수 없습니다.")
        policy = supplement_for_application(app)
        days = policy.get("days")
        if not policy["allowed"] or type(days) is not int or not 1 <= days <= 365:
            raise _supplement_conflict("SUPPLEMENT_NOT_ALLOWED", "이 신청의 심사 기준에는 담당자 보완 요청이 없습니다.")
        if review.officer_decision in FINAL_DECISIONS:
            raise _supplement_conflict("SUPPLEMENT_AFTER_DECISION", "승인·반려한 신청에는 보완을 요청할 수 없습니다.")
        now = datetime.now()
        if supplement_state(review, now) == STATE_OPEN:
            raise _supplement_conflict("SUPPLEMENT_ALREADY_OPEN", "이미 진행 중인 보완 요청이 있습니다.")
        if message is None:
            stored = _validated_targets(app, targets)
        else:
            if targets or not 1 <= len(message.strip()) <= MAX_REASON_LENGTH:
                raise HTTPException(400, f"보완 요청 내용만 1~{MAX_REASON_LENGTH}자로 입력해 주세요.")
            stored = [{"slot_key": MESSAGE_SLOT, "label": "보완 요청", "reason": message.strip()}]
            stored.extend({"slot_key": req.slot_key, "label": req.label, "reason": ""}
                          for req in checklist_for(app) if req.upload or req.slot_key == "bank_account")
        history = list(review.supplement_history_json or [])
        if review.supplement_requested_at is not None:
            history.append(history_entry(review))
        values = dict(
            supplement_targets_json=stored, supplement_requested_at=now, supplement_requested_role=role.key,
            supplement_deadline=now + timedelta(days=days), supplement_submitted_at=None,
            supplement_history_json=history,
        )
        revision = update_review(s, application_id, expected_revision, **values)
        s.commit()

    return {"application_id": application_id, "revision": revision}


@router.post("/applications/{application_id}/supplement-request")
def request_supplement(application_id: int, body: SupplementRequestBody) -> dict[str, Any]:
    """기존 판단과 신청 상태를 유지하면서 서류별 사유와 기한을 기록한다."""
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if role.key not in SUPPLEMENT_REQUEST_ROLES:
        raise HTTPException(403, f"'{role.name}' 역할에서는 보완을 요청할 수 없습니다.")
    return _apply_supplement_request(application_id, role, body.targets, body.expected_revision, body.message)


@router.post("/applications/{application_id}/supplement-request/withdraw")
@transactional_write
def withdraw_supplement(application_id: int, body: ReviewChangeRequest) -> dict[str, Any]:
    """미제출 보완 요청만 취소한다. 신청과 기존 제출 자료는 그대로 유지한다."""
    if body.role not in SUPPLEMENT_REQUEST_ROLES:
        raise HTTPException(403, "보완 요청을 취소할 수 없는 역할입니다.")
    with get_session() as session:
        app = session.get(Application, application_id)
        if not app or app.program_code != JOB_PACKAGE:
            raise HTTPException(404, "취업지원 신청을 찾을 수 없습니다.")
        require_officer_visible(app)
        review = session.exec(select(Review).where(Review.application_id == application_id)).first()
        if not review or not _withdrawable(app, review) or not supplement_for_application(app)["allowed"]:
            raise _supplement_conflict("SUPPLEMENT_NOT_PENDING", "취소할 수 있는 미제출 보완 요청이 없습니다.")
        if review.supplement_requested_role != body.role:
            raise HTTPException(403, "보완을 요청한 역할에서만 취소할 수 있습니다.")
        values = archive_request(review, withdrawn_at=datetime.now().isoformat(),
                                 withdrawn_role=body.role, withdraw_reason=body.reason)
        revision = update_review(session, application_id, body.expected_revision, **values)
        session.commit()
    return {"application_id": application_id, "revision": revision, "job_queue": "applied"}
