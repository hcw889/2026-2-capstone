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

import math

from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlmodel import select
from engine_v2.pipeline.privacy import mask_data

from ..ocr.base import without_open_error_text, without_storage_paths
from .. import officer_scores
from ..models import transactional_write
from ..review_revision import update_review, require_revision, MAX_EXPECTED_REVISION
from pydantic import StrictInt
from ..officer_form_view import application_form_view
from ..officer_household import OVERLAP, RECHECK, household_notice
from ..officer_summary import readable_reason, summarize
from ..officer_corrections import (
    MAX_ENTRIES as CORRECTION_MAX_ENTRIES,
    MAX_VALUE_LENGTH as CORRECTION_MAX_VALUE_LENGTH,
    current_value as correction_current_value,
    effective as effective_corrections,
    is_editable as correction_is_editable,
    new_entry as correction_entry,
    normalize_value as correction_value,
    shown_original as correction_shown_original,
)
from ..review_reasons import annotate_findings, project_reasons
from ..models import (
    STATUS_CANCELLED,
    STATUS_DECIDED,
    STATUS_REVIEWING,
    SUBMITTED_STATUSES,
    UNASSIGNED_SLOT,
    Application,
    Document,
    Review,
    get_session,
)
from ..rules.ocr_trust import project_score_uncertainty

from ..rules.facts import extract_region, extract_town
from ..rules.age_eligibility import assess_age
from ..rules.doc_types import DocType
from ..rules.programs import (
    DOUBLE_SAVINGS,
    JOB_PACKAGE,
    PROGRAMS,
    ProgramConfig,
    get_program,
)
from ..rules.required_docs import upload_slots
from ..rules.roles import (
    DECISION_APPROVE,
    DECISION_HOLD,
    DECISION_REJECT,
    ROLE_ORDER,
    ROLE_PROVINCE,
    OfficerRole,
    action_of,
    decision_label,
    get_role,
)
from ..rules.self_check import item_numbers
from ..rules.supplement import (
    MAX_REASON_LENGTH,
    MAX_TARGETS,
    STATE_NONE,
    STATE_OPEN,
    SUPPLEMENT_REQUEST_ROLES,
    TRIGGER_OFFICER,
    history_entry,
    officer_supplement_view,
    supplement_state,
)
from ..rules.criteria import supplement_for_application
from .common import (
    checklist_for,
    list_documents,
    list_documents_bulk,
    load_application,
    subsidy_estimate,
)
from .forms import export_form, form_links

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
        self.adjusted = officer_scores.active(review) if review and app.program_code == DOUBLE_SAVINGS else None
        program = get_program(app.program_code)
        self.program = program
        form1 = app.form1_json or {}
        self.name = str(form1.get("name") or "")
        self.region = extract_region(
            str(form1.get("address") or ""), program.target_regions
        )
        # Leave disputed applications visible in the province queue. Do not
        # allocate them to a municipality on the applicant's assertion alone.
        if review and (review.score_json or {}).get("region_pending") and self.decision != DECISION_APPROVE:
            self.region = ""
        self.town = extract_town(str(form1.get("address") or ""), self.region) if self.region else ""

    @property
    def ai_status(self) -> str | None:
        return self.review.final_status if self.review else None

    @property
    def total_score(self) -> int | None:
        if self.adjusted:
            return sum(self.adjusted.values())
        return self.review.total_score if self.review else None

    @property
    def rankable(self) -> bool:
        if self.review is None:
            return False
        score = self.review.score_json or {}
        # A human can confirm a complete provisional score. An unscored period
        # still needs a fresh assessment before it can enter the cutoff.
        return not score.get("ranking_pending") or (
            self.decision == DECISION_APPROVE and not score.get("incomplete")
        )

    @property
    def tiebreak(self) -> list[float]:
        # 심사 결과가 없거나 점수제가 아닌 사업(선착순)이면 맨 뒤로 보낸다.
        # 점수순 목록에서 점수 없는 건이 앞줄을 차지하면 커트라인이 뒤틀린다.
        if not self.rankable:
            return [999.0]
        key = list(self.review.tiebreak_json or [])
        if self.adjusted and key:
            key[0] = -self.total_score
        return key or [999.0]

    @property
    def decision(self) -> str | None:
        return self.review.officer_decision if self.review else None


def _require_visible(app: Application | None, message: str) -> Application:
    """담당자가 볼 수 있는 신청인가. 작성 중(draft)과 신청자가 취소한 신청(cancelled)은 404다.

    취소한 신청은 담당자 화면에서 숨긴다(신청자 취소, `api/review.py`의 `cancel`). 열어 둔 상세나 오래된 목록에서
    들어오면 왜 없어졌는지 알 수 있게 신청번호와 함께 알린다. 판단·보완 요청·판독값 수정은 쓰기 트랜잭션 안에서 이
    검사를 하므로, 신청자 취소와 겹쳐도 취소된 신청에 판단을 덮어쓰지 않는다.
    """
    if app is None or app.status not in SUBMITTED_STATUSES:
        if app is not None and app.status == STATUS_CANCELLED:
            raise HTTPException(404, f"신청자가 취소한 신청입니다({app.application_no}). 목록을 새로고침해 주세요.")
        raise HTTPException(404, message)
    return app


def _load_entries() -> list[Entry]:
    """제출된 신청 건 전부. 임시저장(draft)과 신청자가 취소한 신청(cancelled)은 담당자에게 보이지 않는다."""
    with get_session() as s:
        apps = list(
            s.exec(select(Application).where(Application.status.in_(SUBMITTED_STATUSES))).all()
        )
        reviews = {r.application_id: r for r in s.exec(select(Review)).all()}
    return [Entry(a, reviews.get(a.id or 0)) for a in apps]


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
        scoped = [e for e in scoped if e.town == picked_town]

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
            [e for e in mine if e.rankable], key=lambda e: e.tiebreak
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


def _first_come_summary(
    entries: list[Entry], program_code: str | None
) -> dict[str, Any] | None:
    """선착순 사업의 접수 진행률 (C4 경계선 안의 배지).

    시군별 정원 배지가 점수제 사업의 진행률이라면, 이쪽은 선착순 사업의
    "총 900건 중 몇 건"이다. 사업 필터가 선착순 사업일 때만 낸다.
    """
    if not program_code:
        return None
    try:
        program = get_program(program_code)
    except ValueError:
        return None
    if not program.is_first_come:
        return None

    mine = [e for e in entries if e.app.program_code == program_code]
    quota = program.quota_total or 0
    applied = len(mine)
    return {
        "program_code": program.code,
        "program_name": program.name,
        "quota": quota,
        "applied": applied,
        "selected": sum(1 for e in mine if e.decision == DECISION_APPROVE),
        "remaining": max(0, quota - applied),
        "rate_percent": round(applied / quota * 100, 1) if quota else 0.0,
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
    entry: Entry, rank: int | None, documents: list[Document]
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
        "name": entry.name,
        "region": entry.region,
        "town": entry.town,
        "program_code": app.program_code,
        "program_name": entry.program.name,
        "ai_status": entry.ai_status,
        "ai_status_label": AI_STATUS_LABELS.get(entry.ai_status or "", "미심사"),
        "total_score": entry.total_score,
        "score_adjusted": bool(entry.adjusted),
        "ranking_pending": bool(entry.review and not entry.rankable),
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
        #: 시군 내 고득점순 순위. 커트라인 판단의 근거다.
        "rank": rank,
        #: 서류 칸. 두배적금이 아니면 빈 배열이다.
        "documents": doc_cells,
        #: 담당자 보완 요청 상태(묶음 B1). 요청이 없으면 none이다.
        "supplement_state": (state := supplement_state(entry.review)),
        "supplement_deadline": (
            entry.review.supplement_deadline.isoformat(timespec="seconds")
            if state != STATE_NONE and entry.review and entry.review.supplement_deadline else None
        ),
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
            [e for e in entries if e.region == region and e.rankable],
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
    sort: str | None = Query(None, description="score | submitted"),
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> dict[str, Any]:
    """접수 목록 (R4.4).

    정렬 기본값은 사업에 따라 갈린다 — 두배적금은 **점수순**, 취업패키지는
    **접수순**이다. 선발 방식이 점수제와 선착순으로 다르기 때문이다.
    """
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

    rows = scoped
    if program:
        rows = [e for e in rows if e.app.program_code == program]
    if ai_status:
        rows = [e for e in rows if e.ai_status == ai_status]
    if status == PENDING:
        rows = [e for e in rows if not e.decision]
    elif status in DECISIONS:
        rows = [e for e in rows if e.decision == status]
    elif status:
        raise HTTPException(400, f"알 수 없는 처리상태: {status}")

    day_from = _parse_day(submitted_from, "신청일 시작")
    day_to = _parse_day(submitted_to, "신청일 종료")
    if day_from:
        rows = [
            e for e in rows if e.app.submitted_at and e.app.submitted_at.date() >= day_from
        ]
    if day_to:
        rows = [
            e for e in rows if e.app.submitted_at and e.app.submitted_at.date() <= day_to
        ]

    default_sort = (
        "submitted"
        if program and get_program(program).selection == "first_come"
        else "score"
    )
    sort_key = sort or default_sort
    if sort_key == "submitted":
        rows = sorted(rows, key=lambda e: e.app.submitted_at or datetime.max)
    elif sort_key == "score":
        rows = sorted(rows, key=lambda e: e.tiebreak)
    else:
        raise HTTPException(400, f"알 수 없는 정렬: {sort_key}")

    ranks = _rank_by_region(entries)
    total = len(rows)
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    start = (page - 1) * page_size
    window = rows[start : start + page_size]

    # 서류 상태는 **이 페이지의 행만** 필요하다. 행마다 조회하면 한 페이지에
    # 쿼리가 행 수만큼 나간다 — `IN` 하나로 읽고 신청 건별로 나눠 준다.
    docs_by_app = list_documents_bulk([e.app.id or 0 for e in window])

    return {
        "role": _role_dict(role_config),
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
            "sorts": [
                {"value": "score", "label": "점수순 (두배적금)"},
                {"value": "submitted", "label": "접수순 (취업패키지)"},
            ],
            "applied": {
                "program": program,
                "status": status,
                "ai_status": ai_status,
                "submitted_from": submitted_from,
                "submitted_to": submitted_to,
                "sort": sort_key,
            },
        },
        "columns": _columns(program),
        "quota": quota,
        "first_come": _first_come_summary(entries, program),
        "total": total,
        "page": page,
        "page_size": page_size,
        "page_count": max(1, math.ceil(total / page_size)),
        "rows": [
            _row(e, ranks.get(e.app.id or 0), docs_by_app.get(e.app.id or 0, []))
            for e in window
        ],
    }


def _role_dict(role: OfficerRole) -> dict[str, Any]:
    return {
        "key": role.key,
        "name": role.name,
        "stage": role.stage,
        "scope": role.scope,
        "requires_region": role.requires_region,
        "requires_town": role.requires_town,
        "quota_ratio": role.quota_ratio,
        "can_bulk": role.can_bulk,
        "notes": role.notes,
        "actions": [
            {
                "key": a.key,
                "label": a.label,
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
        "findings": [readable_reason(f) for f in stored_findings],
        # 담당자 화면용 분류·제목·설명(review_reasons, 응답 시점). findings는 기존 응답 그대로 둔다.
        "finding_views": annotate_findings([readable_reason(f) for f in stored_findings],
                                           ocr.get("fields") or {}),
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
        "payment_retry_note": ocr.get("payment_retry_note") or None,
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
    payload = (entry.review.review_payload_json or {}) if entry.review else {}
    codes = {r.get("code") for r in payload.get("reasons") or [] if isinstance(r, dict)}
    residence = None
    residence_basis = "신청서 주소와 초본을 대조해 시군을 확인해 주세요."
    if "NOT_TARGET_REGION" in codes:
        residence = False
        residence_basis = "저장된 심사에서 전북 거주 요건을 충족하지 못했습니다."
    elif "RESIDENCE_PERIOD_UNCONFIRMED" in codes:
        residence_basis = "공고일 기준 전북 연속 거주 시작일을 확인해 주세요."
    elif entry.region and "REGION_UNCONFIRMED" not in codes:
        residence = True
        residence_basis = f"주소지 {entry.region} · {items.get('residence', {}).get('basis', '')}".strip(" ·")

    rows: list[dict[str, Any]] = [
        {
            "key": "residence",
            "label": "① 거주지 — 공고일 기준 전북특별자치도 주민등록",
            "ok": residence,
            "basis": residence_basis,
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
    """담당자 화면의 보완 기한 카운트다운 (E12, 묶음 B1).

    신청 건의 기준 버전을 따른다(신청자 쪽 `_supplement`와 같은 기준). 취업패키지(trigger=submission)는
    "7일 내 서류 보완안내 / 미보완시 지원대상자 제외 및 후순위자 선정"이 사업계획서 원문이라 접수 때 붙은
    기한을 보인다. 두배적금(trigger=officer)은 담당자가 요청한 보완만 보인다(rules/supplement.py).
    """
    policy = supplement_for_application(app)
    if not policy["allowed"] or review is None:
        return None
    if policy.get("trigger") == TRIGGER_OFFICER:
        return officer_supplement_view(review, policy)
    if review.supplement_deadline is None:
        return None
    deadline = review.supplement_deadline
    seconds = (deadline - datetime.now()).total_seconds()
    return {
        "days": policy["days"],
        "deadline": deadline.isoformat(timespec="seconds"),
        "days_left": max(0, math.ceil(seconds / 86400)),
        "hours_left": max(0, int(seconds // 3600)),
        "expired": seconds <= 0,
        "notice": (
            "보완 기한이 지났습니다. 미보완 시 지원대상에서 제외하고 후순위자를 선정합니다."
            if seconds <= 0
            else f"{policy['days']}일 내 보완 안내 대상입니다. "
            "미보완 시 후순위자로 교체됩니다."
        ),
    }


#: 보완을 더 요청할 수 없는 담당자 판단(승인·반려). 보류는 처리 중이라 요청할 수 있다.
FINAL_DECISIONS = {DECISION_APPROVE, DECISION_REJECT}


def _supplement_slots(app: Application) -> list[dict[str, Any]]:
    """보완 요청 대상으로 고를 수 있는 서류 칸. 올리지 않은 필수 서류도 고를 수 있다(document_id=None)."""
    current = {d.slot_key: d.id for d in list_documents(app.id or 0)}
    return [
        {"slot_key": req.slot_key, "label": req.label, "document_id": current.get(req.slot_key),
         "required": bool(req.required)}
        for req in upload_slots(checklist_for(app))
    ]


def _supplement_policy(app: Application, review: Review | None, role: OfficerRole) -> dict[str, Any]:
    """상세의 보완 정책(묶음 B1). 버튼을 보일지는 서버가 정한다(역할·기준 버전·판단·진행 중 요청)."""
    policy = supplement_for_application(app)
    allowed = bool(policy["allowed"])
    officer_mode = allowed and policy.get("trigger") == TRIGGER_OFFICER
    decision = review.officer_decision if review else None
    can_request = bool(
        officer_mode and review is not None and role.key in SUPPLEMENT_REQUEST_ROLES
        and decision not in FINAL_DECISIONS and supplement_state(review) != STATE_OPEN
    )
    return {
        "allowed": allowed,
        "days": policy.get("days"),
        "trigger": policy.get("trigger"),
        "days_note": policy.get("days_note"),
        "can_request": can_request,
        "request_roles": sorted(SUPPLEMENT_REQUEST_ROLES),
        "slots": _supplement_slots(app) if officer_mode else [],
    }


@router.get("/applications/{application_id}/forms/{form_no}.pdf")
def read_authored_form(application_id: int, form_no: str) -> Response:
    """OfficerAccess protects this read; drafts and applicant archives stay private.

    Individual forms use the existing in-memory renderer, including its program
    and paper-consent checks. No original, archive, or database row is written.
    """
    try:
        _require_visible(load_application(application_id), "아직 제출되지 않은 신청 건입니다.")
        return export_form(application_id, form_no)
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), "Cache-Control": "private, no-store"}
        raise


def _outgoing_household_notices(app: Application, reasons: list[dict[str, Any]]) -> None:
    """담당자 응답의 연관 사유에만 안내를 붙인다. 과거 신청은 Review가 없을 수도 있다."""
    links = [row for row in reasons if row.get("code") == OVERLAP]
    if not links:
        return
    ids = {r["related_application_id"] for r in links if type(r.get("related_application_id")) is int}
    with get_session() as session:
        rows = session.exec(select(Application.id, Application.identity_json, Application.created_at)
                            .where(Application.id.in_(ids), Application.id != app.id,
                                   Application.program_code == app.program_code,
                                   Application.status.in_(SUBMITTED_STATUSES))).all()
    identities = {key: identity for key, identity, created in rows if created.year == app.created_at.year}
    for row in links:
        key = row.get("related_application_id")
        related = identities.get(key) if type(key) is int else None
        row.setdefault("origin", {"code": OVERLAP, "message": row.get("message")})
        row.update(household_notice(app.identity_json, related, row.get("related_application_no")))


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
                          if d.slot_key != UNASSIGNED_SLOT and d.doc_type == "건강보험자격확인서"]
            if not qualifiers or any(unverified_document(d) for d in qualifiers):
                warnings.append({
                    "code": "HISTORICAL_HOUSEHOLD_SOURCE_REVIEW", "severity": "NEEDS_REVIEW",
                    "message": f"연관 신청 {source.application_no}의 가구 연관 기록은 저장 이력입니다. "
                               "판독 근거가 미확인이므로 원본 재확인이 필요합니다.",
                    "unverified_ocr_source": True, "related_application_id": source.id,
                })
                continue
            notice = household_notice(app.identity_json, source.identity_json, source.application_no)
            notice["message"] += " 기존 결정과 메모는 그대로 유지됩니다."
            warnings.append({"code": RECHECK, **notice, "related_application_id": source.id})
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

    app = _require_visible(load_application(application_id), "아직 제출되지 않은 신청 건입니다.")

    with get_session() as s:
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()

    entry = Entry(app, review)
    labels = {r.slot_key: r.label for r in checklist_for(app)}
    documents = [_document_view(d, labels) for d in list_documents(application_id)]
    # 담당자가 고친 판독값(12-17). 원래 판독값(extracted)·판정·점수는 그대로 두고 칸별 고친 값만 덧붙인다.
    corrected = _correction_views(review.field_corrections_json if review else None)
    for doc in documents:
        doc["corrections"] = corrected.get(doc["document_id"], {})

    score = mask_data(review.score_json or {}) if review else {}
    score = project_score_uncertainty(score, documents)
    if score.get("ranking_pending"):
        score["ranking_pending"] = not entry.rankable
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
        project_reasons([readable_reason(r) for r in payload.get("reasons", [])], documents)
        + _incoming_household_warnings(app), eligibility, documents)
    _outgoing_household_notices(app, current_reasons)
    # 과거 심사는 변경하지 않고 담당자 조회 시 대조 누락을 알린다.
    if entry.program.selection == "scored":
        from ..rules.household import household_source_warning, missing_household_source
        source_warning = household_source_warning()
        if missing_household_source([{"doc_type": d["detected_doc_type"], "fallback_reason": d["ocr_fallback_reason"]}
                                     for d in documents if d.get("slot_key") != UNASSIGNED_SLOT]) and not any(
                row.get("code") == source_warning["code"] for row in current_reasons):
            current_reasons.append(source_warning)
    evidence_review = any(row.get("unverified_ocr_source") for row in eligibility + current_reasons)

    return {
        "application_id": app.id,
        "application_no": app.application_no,
        "criteria_version": app.criteria_version,
        "name": entry.name,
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
            "stored_reasons": [readable_reason(r) for r in payload.get("reasons", [])],
        },
        "score_sheet": score,
        "score_adjustment": officer_scores.view(review) if app.program_code == DOUBLE_SAVINGS else None,
        # 선발 방식이 갈리는 지점. 점수제는 심사표가, 선착순은 접수 순번과 보완
        # 기한이 판단 근거다.
        "selection": entry.program.selection,
        "subsidy": (
            subsidy_estimate(application_id) if entry.program.has_subsidy_items else None
        ),
        "supplement": _supplement_view(app, entry.program, review),
        "supplement_policy": _supplement_policy(app, review, role_config),
        "documents": documents,
        # 작성 서식(P7, 선택). 업로드 서류와 같은 뷰어에서 나란히 본다 — 여기도
        # 인라인이라 다운로드 0회가 유지된다. 준비가 안 됐으면 빈 목록이다.
        "forms": form_links(application_id, officer=True),
        # 신청서(서식1) 입력값을 묶음별 표로(B2). 작성 서식 PDF와 같은 값이며 담당자 응답에만 싣는다.
        "application_form": application_form_view(app.form1_json),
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
        "role": _role_dict(role_config),
    }


# ---------------------------------------------------------------- AI 종합의견


def _summary(application_id: int, role: str, force: bool) -> dict[str, Any]:
    # 상세 화면과 같은 저장값·같은 404/400 규칙을 그대로 쓴다. 판정은 다시 계산하지 않는다.
    detail = review_detail(application_id, role)
    app = load_application(application_id)
    return summarize(application_id, detail, app.form1_json or {}, app.identity_json or {}, force=force)


@router.get("/applications/{application_id}/summary")
def review_summary(application_id: int, role: str = Query(ROLE_PROVINCE)) -> dict[str, Any]:
    """최종 판정 패널 맨 위의 'AI 종합의견'.

    캐시가 입력과 같으면 그대로, 판정·서류가 바뀌었으면 새로 만든다. 전북AI가
    꺼져 있거나 실패하면 같은 형태의 규칙 기반 요약(`source="rules"`)을 준다.
    """
    return _summary(application_id, role, force=False)


@router.post("/applications/{application_id}/summary")
def regenerate_summary(application_id: int, role: str = Query(ROLE_PROVINCE)) -> dict[str, Any]:
    """'다시 생성' — 캐시를 무시하고 새로 만든다."""
    return _summary(application_id, role, force=True)


# ---------------------------------------------------------------- 담당자 판단


class DecisionRequest(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str = ROLE_PROVINCE
    #: approve | hold | reject
    decision: str
    memo: str = ""


class BulkDecisionRequest(DecisionRequest):
    application_ids: list[int]
    expected_revisions: dict[int, Annotated[StrictInt, Field(ge=1, le=MAX_EXPECTED_REVISION)]] = Field(default_factory=dict)


@transactional_write
def _apply_decision(
    application_id: int, role: OfficerRole, decision: str, memo: str, expected_revision: int | None = None
) -> dict[str, Any]:
    with get_session() as s:
        app = _require_visible(s.get(Application, application_id), "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(
            select(Review).where(Review.application_id == application_id)
        ).first()
        if review is None:
            raise HTTPException(400, "심사 결과가 없어 판단을 기록할 수 없습니다.")

        decided_at = datetime.now()
        values = dict(officer_role=role.key, officer_decision=decision,
                      officer_memo=memo, decided_at=decided_at)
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
    return _apply_decision(application_id, role, body.decision, body.memo, body.expected_revision)


@router.post("/applications/decisions")
@transactional_write
def decide_bulk(body: BulkDecisionRequest) -> dict[str, Any]:
    """목록에서 체크한 건을 한 번에 처리.

    읍·면·동은 구비서류를 건별로 확인하는 단계라 일괄 처리를 제공하지 않는다.
    권한 차이를 화면에서 바로 보이게 하려는 의도다 (R4.5).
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
    # No duplicate ID can increment twice; every selected row needs its own token.
    if len(set(body.application_ids)) != len(body.application_ids):
        raise HTTPException(400, "중복 신청 건은 일괄 처리할 수 없습니다.")
    if set(body.expected_revisions) != set(body.application_ids):
        require_revision(None)
    results = [
        _apply_decision(app_id, role, body.decision, body.memo, body.expected_revisions[app_id])
        for app_id in body.application_ids
    ]
    return {"processed": len(results), "results": results}


# ---------------------------------------------------------------- 보완 요청 (묶음 B1)


class SupplementTargetBody(BaseModel):
    model_config = {"extra": "forbid"}
    slot_key: str
    reason: str = ""


class SupplementRequestBody(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str = ROLE_PROVINCE
    message: str | None = None
    targets: list[SupplementTargetBody] = Field(default_factory=list)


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
        app = _require_visible(s.get(Application, application_id), "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(select(Review).where(Review.application_id == application_id)).first()
        if review is None:
            raise HTTPException(400, "심사 결과가 없어 보완을 요청할 수 없습니다.")
        policy = supplement_for_application(app)
        days = policy.get("days")
        if not policy["allowed"] or policy.get("trigger") != TRIGGER_OFFICER or not isinstance(days, int) or days < 1:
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
                raise HTTPException(400, f"서류 지정 없이 보완 요청 내용을 1~{MAX_REASON_LENGTH}자로 작성해 주세요.")
            stored = [{"message": message.strip()}]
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

    from types import SimpleNamespace
    return {
        "application_id": application_id,
        "revision": revision,
        "supplement": officer_supplement_view(SimpleNamespace(**values), policy, now),
    }


@router.post("/applications/{application_id}/supplement-request")
def request_supplement(application_id: int, body: SupplementRequestBody) -> dict[str, Any]:
    """두배적금 담당자 보완 요청(묶음 B1).

    서류별 대상·사유와 기한(기준 버전 일수)을 남기고, 담당자 판단과 신청 상태는 바꾸지 않는다.
    저장은 Review CAS를 거친다(428·409). 신청자 쪽 안내·다시 올리기·보완 제출은 묶음 A가 만든다.
    """
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if role.key not in SUPPLEMENT_REQUEST_ROLES:
        raise HTTPException(403, f"'{role.name}' 역할에서는 보완을 요청할 수 없습니다.")
    return _apply_supplement_request(application_id, role, body.targets, body.expected_revision, body.message)


# ---------------------------------------------------------------- 판독값 수정 (12-17)


def _correction_views(entries: list[Any] | None) -> dict[int, dict[str, dict[str, Any]]]:
    """서류 ID → 칸 → 고친 값 화면용. 역할 이름을 붙인다(역할은 화면 범위일 뿐 계정이 아니다)."""
    views = effective_corrections(entries)
    for fields in views.values():
        for item in fields.values():
            try:
                item["role_name"] = get_role(item["role"]).name if item.get("role") else None
            except ValueError:
                item["role_name"] = None
    return views


class FieldCorrectionBody(BaseModel):
    """판독값 한 칸 수정. value가 null이면 원래 판독값으로 되돌린다(기록은 남는다)."""

    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str = ROLE_PROVINCE
    document_id: StrictInt = Field(ge=1)
    field: str = Field(min_length=1, max_length=100)
    value: str | None = Field(default=None, max_length=CORRECTION_MAX_VALUE_LENGTH)


def _apply_field_correction(application_id: int, role: OfficerRole, body: FieldCorrectionBody) -> dict[str, Any]:
    with get_session() as s:
        app = _require_visible(s.get(Application, application_id), "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(select(Review).where(Review.application_id == application_id)).first()
        if review is None:
            raise HTTPException(400, "심사 결과가 없어 판독값을 고칠 수 없습니다.")
        doc = s.get(Document, body.document_id)
        if doc is None or doc.application_id != application_id:
            raise HTTPException(404, "이 신청의 서류가 아닙니다.")
        fields = (doc.ocr_json or {}).get("fields") or {}
        if body.field not in fields:
            raise HTTPException(400, "판독 결과에 없는 칸입니다.")
        raw = fields.get(body.field)
        if not correction_is_editable(raw):
            raise HTTPException(400, "표·목록으로 읽은 값은 고칠 수 없습니다. 원본에서 확인해 주세요.")
        value = correction_value(body.value)
        if value == "":
            raise HTTPException(400, "고친 값을 입력해 주세요. 판독값으로 되돌리려면 '판독값으로 되돌리기'를 눌러 주세요.")
        entries = list(review.field_corrections_json or [])
        current = correction_current_value(entries, body.document_id, body.field)
        if value is None and current is None:
            raise HTTPException(400, "되돌릴 수정이 없습니다.")
        if value is not None and value == (current if current is not None else correction_shown_original(raw)):
            raise HTTPException(400, "바뀐 내용이 없습니다.")
        if len(entries) >= CORRECTION_MAX_ENTRIES:
            raise HTTPException(409, {"code": "FIELD_CORRECTION_LIMIT",
                                      "message": "이 신청의 판독값 수정 기록이 너무 많습니다."})
        entries.append(correction_entry(body.document_id, body.field, value, raw, role.key, datetime.now()))
        revision = update_review(s, application_id, body.expected_revision, field_corrections_json=entries)
        s.commit()
    view = _correction_views(entries)
    return {
        "application_id": application_id,
        "revision": revision,
        "document_id": body.document_id,
        "field": body.field,
        "correction": view.get(body.document_id, {}).get(body.field),
    }


@router.post("/applications/{application_id}/field-correction")
def correct_field(application_id: int, body: FieldCorrectionBody) -> dict[str, Any]:
    """담당자 판독값 수정(12-17, 도청 회의 요청).

    OCR이 잘못 읽은 글자 한 줄 값을 담당자가 고쳐 기록한다. 원래 판독값·서류 판정·점수는 바꾸지 않고
    다시 계산하지도 않는다. 모든 담당자 역할이 쓸 수 있고 역할·시각을 함께 남긴다. 저장은 Review CAS(428·409).
    """
    try:
        role = get_role(body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return _apply_field_correction(application_id, role, body)


class ScoreCorrectionBody(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt | None = Field(default=None, ge=1, le=MAX_EXPECTED_REVISION)
    role: str
    points: dict[str, StrictInt] | None
    reason: str = Field(min_length=1, max_length=300)


@router.post("/applications/{application_id}/score-correction")
@transactional_write
def correct_score(application_id: int, body: ScoreCorrectionBody) -> dict[str, Any]:
    """Keep the automatic sheet, evidence and decision independent of officer points."""
    try:
        role = get_role(body.role)
    except ValueError:
        raise HTTPException(400, "담당자 역할을 확인해 주세요.") from None
    with get_session() as s:
        app = _require_visible(s.get(Application, application_id), "심사할 수 있는 신청 건이 아닙니다.")
        review = s.exec(select(Review).where(Review.application_id == application_id)).first()
        if app.program_code != DOUBLE_SAVINGS or not review:
            raise HTTPException(400, "두배적금 심사표에서만 점수를 정정할 수 있습니다.")
        entries = list(review.field_corrections_json or [])
        if len(entries) >= CORRECTION_MAX_ENTRIES:
            raise HTTPException(409, "수정 기록 한도에 도달했습니다.")
        if require_revision(body.expected_revision) != review.revision:
            raise HTTPException(409, {"code": "REVIEW_REVISION_CONFLICT",
                                      "message": "다른 변경과 충돌했습니다. 최신 심사 상태를 확인해 주세요."})
        entries.append(officer_scores.correction(review, body.points, correction_value(body.reason), role.key))
        revision = update_review(s, application_id, body.expected_revision, field_corrections_json=entries)
        s.commit()
    return {"revision": revision}
