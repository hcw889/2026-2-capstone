"""업로드 즉시 1단계 판정 (R2).

엔진의 `run_stage1`은 신청 건 전체(필수서류 목록 대비 누락까지)를 본다. 업로드
직후에는 아직 나머지 서류가 없으므로 그걸 그대로 쓰면 항상 '누락'이 뜬다.
그래서 서류 **한 건**만 보는 `engine.stage1_document_check.check_single_document`를
그대로 재사용하고, 엔진에 없는 항목(오분류·화면캡처·주소이력)만 여기서 얹는다.

엔진 판정 로직을 복제하지 않는 것이 핵심이다. 임계값(신뢰도 0.85, 화질 0.6)이
엔진과 어긋나면 업로드 화면과 최종 심사 결과가 달라진다.

공통 OCR 블록은 CODE_PAGE_IMAGE_SHARED·RESIDENT_HISTORY_REASON_LEGEND·_repeats_from_shared_image·_check_resident_pages뿐이며
두 저장소에서 같아야 한다(common_ocr_parity.MIXED include). 나머지 규칙은 사업별이다.
"""

from dataclasses import dataclass, field
from datetime import date
import json

from engine_v2.extractors import insurance_workplace

from ..engine_adapter import (IMAGE_QUALITY_REVIEW_MESSAGE, engine_check_single_document,
                              engine_config, engine_image_quality_status, engine_models)
from ..ocr.base import OcrResult
from .document_dates import DATE_FIELDS, document_date, requires_date, decision_date_confidence
from .doc_types import DocType
from .identity import Identity, compare, nhis_subscriber_assessment, only_payment_amounts_failed
from .ocr_trust import unverified_ocr
from .verified_quality import verified_small_print
from .months import format_month_ranges
from .required_docs import DocRequirement
from .scoring import ESTIMATE_LABEL

#: 판독 신뢰도·화질 컷라인은 **엔진 config의 가정값**이다. 엔진 config.py 첫 줄이
#: "회의 전 데모용으로 우리가 임의로 정한 값"이라고 밝히고 있고, PRD의 Open
#: Question 5(저신뢰 시 자동 반려인가 담당자 큐인가, 임계값은 얼마인가)가 아직
#: 열려 있다. 코드와 화면 양쪽에 같은 라벨을 달아 둔다.
THRESHOLD_NOTES: list[str] = [
    f"{ESTIMATE_LABEL} 자동 판독 신뢰도가 "
    f"{engine_config.OCR_CONFIDENCE_THRESHOLD:.2f} 미만이면 반려하지 않고 '확인필요'로 "
    "담당자에게 넘깁니다. 이 컷라인은 TF 미확정 값입니다.",
    f"{ESTIMATE_LABEL} 화질 점수 "
    f"{engine_config.IMAGE_QUALITY_THRESHOLD:.1f} 미만을 화질 불량으로 봅니다. "
    "이 기준도 TF 미확정 값입니다.",
]

#: 데모가 자체적으로 얹는 사유 코드. 엔진 `ReasonCode`에 없는 항목이다.
#: 진과 합의되면 엔진 쪽으로 옮긴다 (design.md 9절 E-목록의 후속).
CODE_SCREEN_CAPTURE = "SCREEN_CAPTURE_SUSPECTED"
CODE_MISSING_ADDRESS_HISTORY = "MISSING_ADDRESS_HISTORY"
CODE_PAST_ADDRESS_OMISSION_SUSPECTED = "PAST_ADDRESS_OMISSION_SUSPECTED"
CODE_RESIDENT_APPLICANT_UNREADABLE = "RESIDENT_APPLICANT_UNREADABLE"
CODE_UNKNOWN_DOCUMENT_TYPE = "UNKNOWN_DOCUMENT_TYPE"
CODE_MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
#: 사진·스캔을 OCR로 읽어 필수 항목을 찾지 못함 — '안 적힌 것'과 '못 읽은 것'을 구별할 수 없어 담당자 확인
CODE_REQUIRED_FIELD_UNREADABLE = "REQUIRED_FIELD_UNREADABLE"
CODE_RECEIPT_AMOUNT_UNREADABLE = "RECEIPT_AMOUNT_UNREADABLE"
#: 서류의 성명·생년월일이 본인인증 정보와 다름 (판독 확실 → 부적합)
CODE_IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
#: 위와 같으나 판독이 불확실 → 오독일 수 있어 담당자 확인
CODE_IDENTITY_UNCERTAIN = "IDENTITY_UNCERTAIN"
CODE_MISSING_BILLING_MONTHS = "MISSING_BILLING_MONTHS"
CODE_NHIS_DEPENDENT_INSURED_PERSON = "NHIS_DEPENDENT_INSURED_PERSON"
CODE_NHIS_SUBSCRIBER_IDENTITY_REVIEW = "NHIS_SUBSCRIBER_IDENTITY_REVIEW"
CODE_PAGES_INCOMPLETE = "PAGES_INCOMPLETE"
CODE_PAGES_UNREADABLE = "PAGES_UNREADABLE"
CODE_PAGES_DUPLICATED = "PAGES_DUPLICATED"
#: 11-19 D10: the repeated page markers come from pages that read one shared embedded image (xref).
CODE_PAGE_IMAGE_SHARED = "PAGE_IMAGE_SHARED"
CODE_ISSUE_DATE_MISSING = "ISSUE_DATE_MISSING"
CODE_VIEW_ONLY_DOCUMENT = "VIEW_ONLY_DOCUMENT"
CODE_ADDRESS_HISTORY_INCOMPLETE = "ADDRESS_HISTORY_INCOMPLETE"
#: 주소이력불확실사유 코드 설명 (ocr/localocr._from_resident, 두 사업 공통 판독 신호). 담당자 세부 사유 문구용.
#: 사유 코드를 localocr._from_resident에 더하면 여기에도 더한다(담당자 세부 사유에 설명 없는 코드가 남지 않게).
#: 시험: tests/test_resident_history_incomplete.py·test_p2_resident_uploads.py (CI 필수), engine_v2/tests/test_p2_resident.py.
RESIDENT_HISTORY_REASON_LEGEND = (
    "NUMBER_GAP 번호 누락, NUMBER_UNREADABLE 번호 판독 실패, EMPTY_PAGE 표 머리글만 읽힌 쪽, "
    "NUMBER_START 순번이 1로 시작하지 않음, UNREAD_ROWS 표를 못 찾은 쪽의 이력 번호, "
    "TABLE_NOT_FOUND 후속 표 미확인, ROWS_UNREADABLE 후속 이력 판독 불완전, "
    "END_UNCONFIRMED 마지막 이력 아래 끝 표시(이하 여백·다음 구역) 미확인, "
    "SCAN_UNVERIFIED 스캔 초본 완결성 자동 확인 제한, "
    "HISTORY_NOT_OBSERVED 글자층 주소이력 근거 미검출"
)
CODE_PAYMENT_AMOUNT_COLUMN_UNCERTAIN = "PAYMENT_AMOUNT_COLUMN_UNCERTAIN"
#: 11-19 (T3): a 보수외소득월액 sub-header under a legacy 고지금액/납부금액 group is only partly read.
CODE_PAYMENT_COMPONENT_HEADER_INCOMPLETE = "PAYMENT_COMPONENT_HEADER_INCOMPLETE"
#: Findings shown on the officer screen only; applicant responses drop them (11-18 열람용).
OFFICER_ONLY_CODES = frozenset({CODE_VIEW_ONLY_DOCUMENT})
CODE_PAYMENT_PAGING_UNCERTAIN = "NHIS_PAYMENT_PAGING_UNCERTAIN"
CODE_PAYMENT_TABLE_UNCERTAIN = "NHIS_PAYMENT_TABLE_UNCERTAIN"
CODE_IMAGE_RESOLUTION_TOO_LOW = "IMAGE_RESOLUTION_TOO_LOW"
CODE_MISSING_ADDRESS_DATES = "MISSING_ADDRESS_DATES"
CODE_DAILY_RECORDS_PARTIALLY_SELECTED = "DAILY_RECORDS_PARTIALLY_SELECTED"

PHOTO_RETAKE_GUIDANCE = (
    "흐리거나 옆으로 누운 사진은 읽기 어렵습니다. "
    "서류 전체가 똑바로 보이게 밝은 곳에서 선명하게 다시 촬영해 주세요. "
)
RETAKE_GUIDANCE = PHOTO_RETAKE_GUIDANCE + "이대로 제출해도 담당자가 확인합니다."

QUALITY_REUPLOAD_GUIDANCE = (
    "이미지가 흐리거나 작아 읽을 수 없습니다. "
    "발급처에서 PDF로 받아 그대로 올리는 것이 가장 확실합니다. "
    "사진은 서류 전체가 똑바로, 밝고 선명하게 나오게 다시 찍어 올려 주세요."
)

QUALITY_REVIEW_GUIDANCE = "재업로드 없이 이대로 제출할 수 있습니다. 담당자가 원본을 확인합니다."

#: 사유 코드 → 해결 방법. 공고문 문구와 발급 절차를 그대로 옮긴 것이다.
#: "무엇이 잘못됐는지"만 말하면 신청자는 또 전화한다. 해결 방법이 같이 있어야 한다.
HOW_TO_FIX: dict[str, str] = {
    CODE_PAYMENT_PAGING_UNCERTAIN: "현재 서류는 담당자가 원본과 전체 쪽수를 확인합니다.",
    CODE_PAYMENT_TABLE_UNCERTAIN: "담당자가 원본의 조회기간과 월별 금액, 합계 및 발급 정보를 확인합니다.",
    CODE_DAILY_RECORDS_PARTIALLY_SELECTED: "전체 이력을 선택해 다시 발급받아 올려 주세요",
    CODE_IMAGE_RESOLUTION_TOO_LOW: "선명한 원본(원본 PDF 또는 고해상도 스캔)으로 다시 올려 주세요",
    CODE_MISSING_ADDRESS_DATES: "정부24에서 초본을 발급할 때 주소 변동 사항의 발생일·신고일이 표시되도록 선택해 다시 발급받아 주세요",
    "WRONG_DOCUMENT_TYPE": "요구되는 서류와 다른 종류를 올리셨습니다. 아래 발급처에서 '{label}'을(를) 다시 발급받아 올려 주세요.",
    "DOCUMENT_ISSUED_TOO_EARLY": "{cutoff} 이후 발급분만 인정됩니다. 발급처에서 새로 발급받아 다시 올려 주세요.",
    "DECLARED_DATE_MISMATCH": "입력하신 발급일과 서류에 찍힌 발급일이 다릅니다. 발급일을 다시 확인하시거나, 올바른 파일을 올려 주세요.",
    CODE_MISSING_BILLING_MONTHS: "조회기간에 {months}이 포함되도록 다시 발급해 주세요.",
    "DECLARED_DATE_UNCERTAIN": "발급일을 서류에 찍힌 대로 입력하셨다면 그대로 두셔도 됩니다. 담당자가 원본에서 직접 확인합니다. " + RETAKE_GUIDANCE,
    "UNREADABLE_FILE": "PDF 암호를 해제한 뒤 다시 올려 주세요. 발급처에서 '암호 설정 안 함'으로 재발급받는 것이 가장 확실합니다.",
    "LOW_IMAGE_QUALITY": QUALITY_REUPLOAD_GUIDANCE,
    "LOW_OCR_CONFIDENCE": RETAKE_GUIDANCE,
    "MISSING_SIGNATURE": "서명란에 서명한 뒤 다시 올려 주세요.",
    CODE_SCREEN_CAPTURE: "모니터 화면을 캡처한 이미지는 인정되지 않습니다. 발급처에서 내려받은 pdf 원본이나 스캔본으로 올려 주세요.",
    CODE_MISSING_ADDRESS_HISTORY: "정부24에서 초본을 발급할 때 '과거의 주소 변동사항(최근 5년)' 포함을 체크해 다시 발급받아 주세요.",
    CODE_MISSING_REQUIRED_FIELD: "{field}이(가) 표기된 서류로 다시 발급받아 올려 주세요. 발급 기관에 {field} 표기를 요청하시면 됩니다.",
    CODE_REQUIRED_FIELD_UNREADABLE: "서류에 {field}이(가) 적혀 있다면 그대로 두셔도 됩니다. 담당자가 원본에서 직접 확인합니다. {field}이(가) 잘 보이게 다시 찍어 올리면 더 빨리 확인됩니다. " + RETAKE_GUIDANCE,
    CODE_IDENTITY_MISMATCH: "본인 명의로 발급받은 서류만 인정됩니다. 가족이나 다른 사람 명의의 서류가 아닌지 확인하고 다시 올려 주세요.",
    CODE_IDENTITY_UNCERTAIN: RETAKE_GUIDANCE,
    CODE_NHIS_DEPENDENT_INSURED_PERSON: "건강보험 가입자 명의 서류로 확인했습니다.",
    CODE_NHIS_SUBSCRIBER_IDENTITY_REVIEW: "가입자 명의 확인이 필요해 담당자가 확인합니다.",
    CODE_UNKNOWN_DOCUMENT_TYPE: RETAKE_GUIDANCE,
    CODE_RESIDENT_APPLICANT_UNREADABLE: RETAKE_GUIDANCE,
    CODE_PAGES_UNREADABLE: "서류 전체가 선명하게 보이게 다시 촬영해 주세요. " + RETAKE_GUIDANCE,
    CODE_PAGES_INCOMPLETE: "빠진 쪽까지 모두 올려 주세요.",
    CODE_PAGES_DUPLICATED: "중복된 쪽을 확인하고 서로 다른 모든 쪽을 올려 주세요.",
    CODE_PAGE_IMAGE_SHARED: "그대로 두셔도 담당자가 원본의 모든 쪽을 확인합니다.",
    CODE_ISSUE_DATE_MISSING: "발급일이 인쇄된 원본을 올려 주세요. 열람용·출력용 문서에는 발급일이 없을 수 있습니다.",
    "NHIS_HISTORY_PERIOD_UNREADABLE": "최근 변동내역의 범위는 담당자가 원본에서 확인합니다. " + RETAKE_GUIDANCE,
    "NHIS_HISTORY_PERIOD_MISSING": "조회기간에 최근 {years}년 전체가 포함되도록 다시 발급받아 올려 주세요.",
}

_DOC_TYPE_DISPLAY = {
    DocType.NHIS_PAYMENT: "건강보험료 납부확인서",
    DocType.NHIS_QUALIFICATION: "건강보험 자격확인서",
    DocType.NHIS_ACQUISITION_LOSS: "건강보험 자격득실확인서",
    DocType.RESIDENT_ABSTRACT: "주민등록초본",
    DocType.RESIDENT_CERTIFICATE: "주민등록등본",
    DocType.INTERVIEW_CONFIRMATION: "면접확인서",
    DocType.PAYMENT_RECEIPT: "결제영수증",
    DocType.EXAM_CONFIRMATION: "응시확인서",
    DocType.EXAM_TRANSCRIPT: "성적표",
    DocType.INSURANCE_4: "4대보험가입내역확인서",
    DocType.DAILY_WORK_RECORD: "고용산재보험일용근로내역서",
    DocType.BIZ_REG_PROOF: "사업자등록증명",
    DocType.BIZ_REG_CERT: "사업자등록증",
    DocType.FARM_BIZ_CERT: "농업경영체증명서",
    DocType.FISHERY_BIZ_CERT: "어업경영체증명서",
    DocType.LABOR_CONTRACT: "근로계약서",
    DocType.ID_PHOTO_COPY: "면접용사진사본",
    DocType.ADMIN_INFO_CONSENT: "행정정보공동이용동의서",
}


def _display_doc_type(doc_type: DocType) -> str:
    return _DOC_TYPE_DISPLAY.get(doc_type, str(doc_type))


def _date_korean(value: date) -> str:
    return f"{value.year}년 {value.month}월 {value.day}일"


def _has_final_consonant(value: str) -> bool:
    if not value:
        return False
    code = ord(value[-1]) - 0xAC00
    return 0 <= code <= 11171 and code % 28 != 0

#: NEEDS_REVIEW로만 보내는 코드. 나머지는 확정 부적합(FAIL)이다.
#: 화면캡처는 오탐 시 신청자가 억울해지므로 자동 반려하지 않는다.
REVIEW_ONLY_CODES = {
    CODE_PAYMENT_PAGING_UNCERTAIN,
    CODE_PAYMENT_TABLE_UNCERTAIN,
    "LOW_OCR_CONFIDENCE",
    "NHIS_HISTORY_PERIOD_UNREADABLE",
    CODE_RESIDENT_APPLICANT_UNREADABLE,
    CODE_PAGES_UNREADABLE,
    # 같은 그림을 두 쪽에서 읽어 쪽표기가 되풀이된 경우 — 화면의 쪽은 다를 수 있어 반려하지 않는다.
    CODE_PAGE_IMAGE_SHARED,
    # 입력 발급일 불일치이나 판독이 불확실 — 오독일 수 있어 자동 반려하지 않는다.
    "DECLARED_DATE_UNCERTAIN",
    # 본인 정보 불일치이나 판독이 불확실 — 남의 서류로 단정하지 않는다.
    CODE_IDENTITY_UNCERTAIN,
    CODE_SCREEN_CAPTURE,
    CODE_UNKNOWN_DOCUMENT_TYPE,
    CODE_RECEIPT_AMOUNT_UNREADABLE,
    CODE_REQUIRED_FIELD_UNREADABLE,
    CODE_ISSUE_DATE_MISSING,
}

#: Forms that print a 발급일 (11-18 S3). Job-package documents carry 결제일·면접일·응시일 instead.
ISSUE_DATED_TYPES = frozenset({
    DocType.RESIDENT_ABSTRACT, DocType.RESIDENT_CERTIFICATE, DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION,
    DocType.NHIS_ACQUISITION_LOSS, DocType.INSURANCE_4, DocType.ADMIN_INFO_CONSENT,
})

ESSENTIAL_FIELD_UNREADABLE_CODES = {
    CODE_REQUIRED_FIELD_UNREADABLE,
    CODE_RESIDENT_APPLICANT_UNREADABLE,
    CODE_RECEIPT_AMOUNT_UNREADABLE,
    "RECEIPT_OCR_UNAVAILABLE",
    "NHIS_HISTORY_PERIOD_UNREADABLE",
    "ADMIN_CONSENT_IDENTITY_UNREADABLE",
    # 동의 표시·서명 판독 실패(ADMIN_CONSENT_MARK_UNREADABLE·ADMIN_CONSENT_SIGNATURE_UNREADABLE)는
    # 넣지 않는다(11-18 C1): 판독 방식의 한계로 생기므로 원본 150dpi 미만과 겹쳐도 재업로드(FAIL)가
    # 아니라 담당자 확인(NEEDS_REVIEW)으로 둔다.
}


@dataclass
class CheckFinding:
    code: str
    message: str
    how_to_fix: str = ""
    link: str = ""
    #: FAIL | NEEDS_REVIEW
    severity: str = "FAIL"
    #: 담당자 화면에서만 보는 근거. 신청자 API는 이 값을 직렬화하지 않는다.
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "message": self.message,
            "how_to_fix": self.how_to_fix,
            "link": self.link,
            "severity": self.severity,
            "detail": self.detail,
        }


@dataclass
class CheckResult:
    #: PASS | FAIL | NEEDS_REVIEW
    status: str
    findings: list[CheckFinding] = field(default_factory=list)

    @property
    def codes(self) -> list[str]:
        return [f.code for f in self.findings]


def to_engine_spec(req: DocRequirement):
    """체크리스트 한 줄 → 엔진 `RequiredDocumentSpec`."""
    return engine_models.RequiredDocumentSpec(
        doc_type=str(req.doc_type),
        required=req.required,
        requires_signature=req.requires_signature,
        min_issue_date=req.min_issue_date,
        max_issue_date=req.max_issue_date,
        check_declared_date=req.check_declared_date,
    )


def to_engine_document(
    req: DocRequirement,
    ocr: OcrResult,
    declared_issue_date: date | None,
    file_format: str,
    date_basis: str | None = None,
):
    """판독 결과 → 엔진 `Document`.

    `doc_type`에는 **요구된 서류 종류**를 넣는다. 엔진의 단건 검사는 doc_type을
    메시지 렌더링에만 쓰고, 오분류 판정은 데모 쪽에서 별도로 하기 때문이다.
    """
    effective_date = document_date(ocr.fields, req.date_basis if date_basis is None else date_basis)
    return engine_models.Document(
        doc_type=str(req.doc_type),
        file_format=file_format,
        ocr_confidence=ocr.confidence,
        date_confidence=decision_date_confidence(ocr.fields, req.date_basis if date_basis is None else date_basis, ocr.fallback_reason),
        image_quality_score=ocr.image_quality,
        has_signature=ocr.has_signature,
        issue_date=effective_date,
        declared_issue_date=declared_issue_date,
        extracted_fields=dict(ocr.fields),
        is_encrypted_or_corrupted=ocr.is_encrypted,
    )


def _finding(code: str, message: str, req: DocRequirement, **fmt: str) -> CheckFinding:
    how_to_fix = HOW_TO_FIX.get(code, "")
    if how_to_fix:
        how_to_fix = how_to_fix.format(
            label=req.label,
            cutoff=req.min_issue_date.isoformat() if req.min_issue_date else "",
            **fmt,
        )
    return CheckFinding(
        code=code,
        message=message,
        how_to_fix=how_to_fix,
        link=req.issuer_url,
        severity="NEEDS_REVIEW" if code in REVIEW_ONLY_CODES else "FAIL",
    )


def _insurance_identity_unreadable(req: DocRequirement, ocr: OcrResult) -> CheckFinding | None:
    name = str(ocr.fields.get("성명") or "").strip()
    try:
        birth = date.fromisoformat(str(ocr.fields.get("생년월일") or "")[:10])
    except ValueError:
        birth = None
    missing = (["성명"] if not name else []) + (["생년월일"] if birth is None else [])
    if not missing:
        return None
    field = "·".join(missing)
    action = "을 모두 읽지 못했습니다" if len(missing) == 2 else "을 읽지 못했습니다"
    return _finding(
        CODE_REQUIRED_FIELD_UNREADABLE,
        f"4대보험 서류의 {field}{action}. 담당자가 원본을 확인합니다.",
        req, field=field,
    )


def _uncertain(finding: CheckFinding) -> CheckFinding:
    """읽기 불확실성은 확정 위반 문구와 제출 차단을 함께 없앤다."""
    finding.message = "서류의 내용을 확실하게 읽지 못했습니다. 담당자가 원본에서 직접 확인합니다."
    finding.how_to_fix = RETAKE_GUIDANCE
    finding.severity = "NEEDS_REVIEW"
    return finding


def _nhis_history_coverage(data, issue: date, years: int, structure_complete: bool):
    """Read new evidence conservatively while retaining legacy positive results."""
    from engine_v2.extractors.nhis_acquisition_loss import history_covers_recent_years

    if not isinstance(data, dict):
        raise ValueError("invalid history")
    covered = data.get("recent_five_years_covered")
    has_basis = "coverage_basis" in data
    basis = data.get("coverage_basis")
    # Markerless legacy true booleans were already accepted without parsing.
    if not has_basis and covered is True:
        return True, False
    if has_basis:
        if basis == "undetermined" or covered is None:
            return None, False
        if type(covered) is not bool or basis not in {"query_period", "full_history", "history_rows"}:
            raise ValueError("invalid coverage evidence")
        if basis == "full_history":
            if (covered and structure_complete and data.get("period") is None
                    and data.get("period_label_present") is False):
                return True, False
            return None, False
    raw_period = data.get("period")
    period = None
    # Old JSON treated every empty period representation as absent.
    if raw_period is not None and (has_basis or raw_period):
        if not isinstance(raw_period, (list, tuple)) or len(raw_period) != 2:
            raise ValueError("invalid period")
        period = (date.fromisoformat(raw_period[0]), date.fromisoformat(raw_period[1]))
        if period[0] > period[1]:
            raise ValueError("reversed period")
    if has_basis and (basis == "query_period") != (period is not None):
        raise ValueError("conflicting coverage evidence")
    if period is not None:
        return history_covers_recent_years(issue, period, (), years), True
    if has_basis and data.get("period_label_present") is not False:
        return None, False
    if not has_basis and covered is False:
        return False, False
    raw_rows = data.get("rows", [])
    if not isinstance(raw_rows, list) or any(not isinstance(row, dict) for row in raw_rows):
        raise ValueError("invalid rows")
    history = [(date.fromisoformat(row["acquired"]) if row.get("acquired") else None,
                date.fromisoformat(row["lost"]) if row.get("lost") else None) for row in raw_rows]
    covered = history_covers_recent_years(issue, None, history, years)
    # A new insufficient row range is unknown; legacy negatives retain their
    # finding code, but the caller downgrades them to review without reissuance.
    return (covered if covered or not has_basis else None), False


def _repeats_from_shared_image(data, markers, sheets) -> bool:
    """11-19 D10: every repeated marker was read from pages that share one embedded main image but
    render differently (the OCR input repeats; the pages shown do not).

    ``image_groups`` (localocr, per counted page) is None or [image group, render number] for pages
    whose main image xref is read as another page too. A repeat is shared only when all its pages
    carry the same image group and pairwise different render numbers. Anything else (missing or
    malformed data, different images, the same page shown twice) stays PAGES_DUPLICATED.
    """
    groups = data.get("image_groups")
    units = sheets if sheets is not None else [[marker] for marker in markers]
    if (not isinstance(groups, list) or len(groups) != len(units) or any(
            group is not None and (not isinstance(group, list) or len(group) != 2
                                   or any(type(v) is not int for v in group)) for group in groups)):
        return False
    pages_of: dict[tuple[int, int], list] = {}
    for unit, group in zip(units, groups):
        for marker in unit:
            pages_of.setdefault(tuple(marker), []).append(group)
    repeated = [found for found in pages_of.values() if len(found) > 1]
    return bool(repeated) and all(
        None not in found and len({g[0] for g in found}) == 1 and len({g[1] for g in found}) == len(found)
        for found in repeated)


def _check_resident_pages(ocr: OcrResult, req: DocRequirement) -> list[CheckFinding]:
    # 쪽 완전성 검사를 수행한 추출기의 구조화된 결과만 소비한다.
    # 기존 fixture/일반 글자층 판독값에는 이 검사의 결과 자체가 없다.
    if "쪽표기자료" not in ocr.fields:
        return []
    unreadable = _finding(
        CODE_PAGES_UNREADABLE,
        "주민등록초본의 쪽표기를 확실하게 읽지 못했습니다. 담당자가 전체 쪽을 확인합니다.", req,
    )
    try:
        data = json.loads(ocr.fields["쪽표기자료"])
        markers = data["markers"]
        confidence = min(float(data["confidence"]), ocr.confidence)
        failed = {name.strip() for name in ocr.fields.get("판독검증실패", "").split(",") if name.strip()}
        # Duplicated pages can invalidate the combined history and cap document
        # confidence. Their independently read page markers still prove a page
        # defect when type and marker evidence are both reliable.
        history_limited = (ocr.tier == "localocr" and not ocr.fallback_reason and ocr.confidence == .4 and
                           any(name.startswith(("history", "occurred")) for name in failed) and
                           all(name == "pages_complete" or name.startswith(("history", "occurred"))
                               for name in failed))
        if history_limited:
            confidence = min(float(data["confidence"]), ocr.classification_confidence)
        # 내용 없는 쪽(빈 쪽·머리 상자만 되풀이된 쪽)은 추출기가 쪽표기 목록에서 빼고 수만 남긴다.
        blank_pages = data.get("blank_pages", 0)
        if type(blank_pages) is not int or blank_pages < 0:
            return [unreadable]
        sheets = data.get("sheets")
        # Positive, independently reliable page numbering can clear a spurious
        # warning. Never use this exception to turn uncertain evidence into FAIL.
        if (ocr.tier == "localocr" and ocr.engine == "own" and not ocr.fallback_reason
                and sheets is None and not blank_pages and ocr.page_count > 0
                and ocr.classification_confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD
                and engine_config.OCR_CONFIDENCE_THRESHOLD <= float(data["confidence"]) <= 1
                and isinstance(markers, list) and len(markers) == ocr.page_count
                and all(isinstance(pair, list) and all(type(n) is int for n in pair)
                        and pair == [i, ocr.page_count] for i, pair in enumerate(markers, 1))):
            return []
        if sheets is not None:
            # S1 (held): every header marker of a 2-up sheet counts as a page; sheets, not
            # markers, are compared with the uploaded page count.
            if (not isinstance(sheets, list) or not sheets or len(sheets) + blank_pages != ocr.page_count
                    or any(not isinstance(sheet, list) or not sheet for sheet in sheets)):
                return [unreadable]
            markers = [marker for sheet in sheets for marker in sheet]
            if not confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD:
                return [unreadable]
        elif (not markers or len(markers) + blank_pages != ocr.page_count
                or not confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD):
            return [unreadable]
        if any(not isinstance(m, list) or len(m) != 2
               or any(type(v) is not int for v in m) or not 1 <= m[0] <= m[1] for m in markers):
            return [unreadable]
        totals = {m[1] for m in markers}
        if len(totals) != 1:
            return [unreadable]
        total = totals.pop()
        seen = {m[0] for m in markers}
        if len(seen) < total:
            return [_finding(
                CODE_PAGES_INCOMPLETE,
                f"주민등록초본 {total}쪽 중 {len(seen)}쪽만 올라왔습니다. 빠진 쪽까지 모두 올려 주세요.", req,
            )]
        if len(markers) != len(seen):
            if _repeats_from_shared_image(data, markers, sheets):
                return [_finding(
                    CODE_PAGE_IMAGE_SHARED,
                    "주민등록초본의 여러 쪽이 같은 그림을 담고 있어 쪽을 확실히 확인하지 못했습니다. "
                    "담당자가 원본을 확인합니다.", req,
                )]
            return [_finding(CODE_PAGES_DUPLICATED, "주민등록초본에 중복된 쪽이 올라왔습니다.", req)]
    except (ValueError, TypeError, KeyError, AttributeError):
        return [unreadable]
    return []


def _payment_identity_readable(ocr: OcrResult, file_format: str) -> bool:
    """Only remove a redundant review for this applicant. Never release a payment or a related document."""
    from engine_v2.extractors.payment_completeness import FIELD
    from engine_v2.pipeline.text_layer_trust import RASTER_ONLY

    # The extractor caps failed arithmetic at .4. A missing or invalid
    # document score cannot substitute for this known cap.
    if (ocr.detected_doc_type != DocType.NHIS_PAYMENT or ocr.tier != "localocr"
            or ocr.engine != "own" or ocr.page_count != 1 or ocr.is_screen_capture or ocr.confidence != .4
            or ocr.fallback_reason != (RASTER_ONLY if file_format.lower() == "pdf" else "")
            or not only_payment_amounts_failed(ocr.fields)
            or not {"성명", "생년월일"} <= ocr.bboxes.keys()):
        return False
    try:
        proof = json.loads(ocr.fields[FIELD])
        score = proof["subscriber_confidence"]
    except (KeyError, ValueError, TypeError):
        return False
    return (proof.get("version") == 1 and type(score) in (float, int)
            and engine_config.OCR_CONFIDENCE_THRESHOLD <= score <= 1
            and engine_config.OCR_CONFIDENCE_THRESHOLD <= ocr.classification_confidence <= 1)


def _check_billing_months(ocr: OcrResult, req: DocRequirement) -> list[CheckFinding]:
    """Reject only independently proven range or bounded amount omissions."""
    from engine_v2.extractors.payment_period import FIELD

    def review():
        finding = _finding(
            CODE_MISSING_BILLING_MONTHS,
            "납부확인서의 조회기간 또는 심사 대상 고지월을 확실하게 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
            req, months=format_month_ranges(req.premium_months),
        )
        finding.severity = "NEEDS_REVIEW"
        finding.how_to_fix = RETAKE_GUIDANCE
        return [finding]

    raw = ocr.fields.get(FIELD)
    if raw is not None:
        try:
            data = json.loads(raw)
            period = data.get("period")
            if (data.get("version") != 1 or data.get("status") != "READABLE" or
                    not isinstance(period, list) or len(period) != 2 or
                    any(not isinstance(value, str) or len(value) != 7 or
                        date.fromisoformat(value + "-01").strftime("%Y-%m") != value for value in period) or
                    period[0] > period[1]):
                return review()
            missing = [month for month in req.premium_months if not period[0] <= month <= period[1]]
            if not missing and data.get("amounts_certain") is True:
                absent = data.get("absent_amount_months")
                uncertain_absent = data.get("uncertain_absent_amount_months")
                if (not isinstance(absent, list) or not isinstance(uncertain_absent, list) or
                        any(not isinstance(value, str) for value in absent + uncertain_absent)):
                    return review()
                missing = [month for month in req.premium_months if month in absent]
                if not missing and any(month in uncertain_absent for month in req.premium_months):
                    return review()
            if missing:
                rendered = format_month_ranges(missing)
                finding = _finding(
                    CODE_MISSING_BILLING_MONTHS,
                    f"납부확인서에 심사 대상 고지월 {rendered}의 고지금액이 없어 평균 보험료를 계산할 수 없습니다.",
                    req, months=rendered,
                )
                finding.detail = (f"독립 판독 조회기간 {period[0]}~{period[1]}; "
                                  "제목·월 행 모순 없음. 금액 부재는 표 머리글·열·합계 검증 근거에 한함.")
                return [finding]
        except (ValueError, TypeError, KeyError, AttributeError):
            return review()

    # Historical fields without independent range evidence retain their good
    # monthly maps, but absence/corruption cannot establish a certain rejection.
    raw_months = ocr.fields.get("월별고지금액")
    if raw_months is None:
        return review()
    try:
        found = json.loads(raw_months)
        if not isinstance(found, dict) or any(month not in found for month in req.premium_months):
            return review()
    except (ValueError, TypeError):
        return review()
    return []


def _check_document(
    req: DocRequirement,
    ocr: OcrResult,
    declared_issue_date: date | None = None,
    file_format: str = "pdf",
    identity: Identity | None = None,
    related_nhis_docs: list[tuple[str, dict[str, str]]] | None = None,
    suggested_slot_label: str | None = None,
) -> CheckResult:
    """업로드된 서류 한 건을 적합/부적합/확인필요로 판정한다.

    `identity`(본인인증 결과)가 있으면 서류의 성명·생년월일이 본인 것인지 대조한다.
    """
    findings: list[CheckFinding] = []
    nhis_review_needed = False

    # File facts are independent of OCR confidence and survive type failure.
    if ocr.is_encrypted:
        return CheckResult("FAIL", [_finding("UNREADABLE_FILE", "파일을 열 수 없습니다.", req)])
    from ..ocr.file_evidence import resolution_defect
    if (size := resolution_defect(ocr)) is not None:
        finding = _finding(CODE_IMAGE_RESOLUTION_TOO_LOW,
                           "원본 이미지가 너무 작아 서류 종류 또는 주요 내용을 판독할 수 없습니다.", req)
        finding.detail = f"원본 {size['width']}×{size['height']}px; 짧은 변 600px 및 긴 변 800px 미만과 미판독 조건 모두 충족."
        findings.append(finding)
        try:
            data = json.loads(ocr.fields.get("독립쪽표기자료", "null"))
            markers = data["markers"]
            if (data["confidence"] >= .85 and len(markers) == ocr.page_count and
                    all(isinstance(m, list) and len(m) == 2 and
                        all(type(v) is int for v in m) and 1 <= m[0] <= m[1] for m in markers) and
                    len({m[1] for m in markers}) == 1 and len({m[0] for m in markers}) < markers[0][1]):
                findings.append(_finding(CODE_PAGES_INCOMPLETE,
                    f"서류 {markers[0][1]}쪽 중 {len({m[0] for m in markers})}쪽만 올라왔습니다. 빠진 쪽까지 모두 올려 주세요.", req))
        except (ValueError, TypeError, KeyError, IndexError):
            pass
        return CheckResult("FAIL", findings)

    # 종류 판별이 끝나지 않았거나 다른 지원 서류로 판명되면 여기서 끝낸다.
    # 그 파일과 무관한 발급일·필수 항목 경고를 뒤에 붙이지 않는다.
    if not ocr.is_encrypted:
        detected = ocr.detected_doc_type
        if detected is None:
            finding = CheckFinding(
                code=CODE_UNKNOWN_DOCUMENT_TYPE,
                message=f"'{req.label}' 자리에 올리신 파일의 서류 종류를 판별하지 못했습니다. 담당자가 확인합니다.",
                link=req.issuer_url,
                severity="NEEDS_REVIEW",
                how_to_fix=HOW_TO_FIX[CODE_UNKNOWN_DOCUMENT_TYPE],
                detail=ocr.classification_evidence or "본문에서 지원 서류의 제목·서식 단서를 찾지 못했습니다.",
            )
            return CheckResult(status="NEEDS_REVIEW", findings=[finding])
        elif not req.accepts(detected):
            expected_label = req.label if req.accepted_doc_types else _display_doc_type(req.doc_type)
            detected_label = _display_doc_type(detected)
            object_particle = "을" if _has_final_consonant(detected_label) else "를"
            subject_particle = "이" if _has_final_consonant(expected_label) else "가"
            title = f"'{expected_label}' 자리에 '{detected_label}'{object_particle} 올리신 것 같습니다."
            body = f"이 자리에는 {expected_label}{subject_particle} 필요합니다."
            if suggested_slot_label:
                body += f"\n{suggested_slot_label} 칸에 올리실 파일이라면 그 칸에 올려 주세요."
            evidence = ocr.classification_evidence or f"본문 단서로 '{_display_doc_type(detected)}' 판별"
            finding = CheckFinding(
                code="WRONG_DOCUMENT_TYPE",
                message=title,
                how_to_fix=body,
                link=req.issuer_url,
                detail=evidence,
            )
            # 다른 항목을 못 읽어도 제목은 확실히 읽었을 수 있다.
            type_confidence = ocr.classification_confidence or ocr.confidence
            if type_confidence < engine_config.OCR_CONFIDENCE_THRESHOLD:
                _uncertain(finding)
            return CheckResult(status=finding.severity, findings=[finding])

    if ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT:
        try:
            data = json.loads(ocr.fields.get("주소날짜검증자료", "null"))
            if (data["status"] == "MISSING" and data["confidence"] >= .85 and
                    ocr.classification_confidence >= .85):
                finding = _finding(CODE_MISSING_ADDRESS_DATES,
                    "초본 주소 이력에 발생일·신고일 날짜 값이 없어 도 거주기간을 확인할 수 없습니다.", req)
                finding.detail = "주소 표·행은 확인됐지만 날짜가 없습니다. 신청서 전입일은 참고 입력값이며 서류상 거주기간 근거를 대신하지 않습니다."
                findings.append(finding)
        except (ValueError, TypeError, KeyError):
            pass

    if ocr.detected_doc_type is DocType.DAILY_WORK_RECORD and ocr.tier != "fixture":
        from engine_v2.extractors.daily_work_record import selection_status
        if selection_status(ocr.fields) == "PARTIAL":
            return CheckResult("FAIL", [_finding(CODE_DAILY_RECORDS_PARTIALLY_SELECTED,
                "일용근로 이력 중 일부만 선택해 발급된 서류입니다. 전체 이력을 선택해 다시 발급받아 올려 주세요.", req)])
        if ocr.fields.get("양식판독상태") != "완전":
            return CheckResult("NEEDS_REVIEW", [_finding(CODE_REQUIRED_FIELD_UNREADABLE,
                "일용근로·노무제공내역서의 표·조회기간·확인 내용을 완전히 읽지 못했습니다. 담당자가 확인합니다.",
                req, field="표·조회기간")])
        if identity is not None and not ocr.fields.get("생년월일"):
            try:
                candidates = json.loads(ocr.fields.get("생년월일후보", "[]"))
                matched = (ocr.fields.get("성명", "").replace(" ", "") == identity.name and
                           identity.birth.isoformat() in candidates)
            except (ValueError, TypeError):
                matched = False
            if not matched:
                return CheckResult("NEEDS_REVIEW", [_finding(CODE_IDENTITY_UNCERTAIN,
                    "일용근로 서류의 신청인 성명·생년월일을 본인인증 정보와 확인해야 합니다.", req)])

    if (not ocr.is_encrypted and ocr.tier != "fixture" and ocr.detected_doc_type is DocType.BIZ_REG_PROOF):
        from ..ocr.localocr import ensure_business_required_fields

        ensure_business_required_fields(ocr)
        if ocr.fields.get("양식판독상태") != "완전":
            from engine_v2.extractors.business_registration import MASKED_BIRTH_WARNING
            if (MASKED_BIRTH_WARNING in str(ocr.fields.get("판독경고", ""))
                    and set(ocr.fields.get("판독검증실패", "").split(", ")) ==
                    {"business_생년월일_read", "생년월일_required"}):
                return CheckResult(status="NEEDS_REVIEW", findings=[CheckFinding(
                    CODE_REQUIRED_FIELD_UNREADABLE, MASKED_BIRTH_WARNING, severity="NEEDS_REVIEW",
                    how_to_fix="주민등록번호 뒷자리를 공개할 필요는 없습니다. 담당자가 생년월일을 확인합니다.",
                )])
            return CheckResult(status="NEEDS_REVIEW", findings=[_finding(
                CODE_REQUIRED_FIELD_UNREADABLE,
                "사업자등록증명의 필수 정보 또는 양식을 완전히 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
                req, field="사업자등록증명 필수 정보",
            )])
        checked, mismatched = compare(identity, ocr.fields) if identity is not None else ([], [])
        if len(checked) != 2 or mismatched:
            return CheckResult(status="NEEDS_REVIEW", findings=[_finding(
                CODE_IDENTITY_UNCERTAIN,
                "사업자등록증명의 대표자 성명·생년월일을 본인인증 정보와 확인해야 합니다. 담당자가 원본을 확인합니다.",
                req,
            )])

    if (not ocr.is_encrypted and ocr.tier != "fixture"
            and ocr.detected_doc_type is DocType.INSURANCE_4
            and ocr.fields.get("양식판독상태") == "불완전"):
        finding = _insurance_identity_unreadable(req, ocr) or _finding(
            CODE_REQUIRED_FIELD_UNREADABLE,
            "4대보험 서류의 양식 또는 가입 표를 완전히 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
            req, field="양식·가입 표",
        )
        return CheckResult(status="NEEDS_REVIEW", findings=[finding])

    if (not ocr.is_encrypted and ocr.tier != "fixture"
            and (ocr.detected_doc_type is DocType.NHIS_ACQUISITION_LOSS or
                 (ocr.detected_doc_type is DocType.NHIS_QUALIFICATION and "양식판독상태" in ocr.fields))):
        missing = []
        for label in ("성명", "생년월일", "발급일"):
            value = str(ocr.fields.get(label) or "").strip()
            valid = bool(value)
            if label != "성명":
                try:
                    date.fromisoformat(value[:10])
                except ValueError:
                    valid = False
            if not valid:
                missing.append(label)
        if ocr.fields.get("양식판독상태") == "불완전":
            if (ocr.detected_doc_type is DocType.NHIS_QUALIFICATION and not missing
                    and ocr.fields.get("판독검증실패") == "nhis_single_page"):
                return CheckResult(status="NEEDS_REVIEW", findings=[CheckFinding(
                    CODE_REQUIRED_FIELD_UNREADABLE, "건강보험 자격확인서의 전체 쪽수를 확인하지 못했습니다.",
                    severity="NEEDS_REVIEW", how_to_fix="담당자가 원본의 쪽수와 가구원 목록을 확인합니다.",
                )])
            if (ocr.detected_doc_type is DocType.NHIS_QUALIFICATION and
                    "household_acquisition_dates_valid" in str(ocr.fields.get("판독검증실패", "")).split(", ")):
                return CheckResult(status="NEEDS_REVIEW", findings=[_finding(
                    CODE_REQUIRED_FIELD_UNREADABLE,
                    "건강보험 자격확인서에서 출생 전 또는 발급일 이후로 읽힌 자격취득일이 있습니다. "
                    "담당자가 가구원의 생년월일·자격취득일과 발급일을 원본에서 확인합니다.",
                    req, field="가구원 자격취득일",
                )])
            return CheckResult(status="NEEDS_REVIEW", findings=[_finding(
                CODE_REQUIRED_FIELD_UNREADABLE,
                f"{_display_doc_type(ocr.detected_doc_type)}의 양식 또는 표 구조를 완전히 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
                req, field="양식·표 구조",
            )])
        if missing:
            nhis_review_needed = True
            findings.append(_finding(
                CODE_REQUIRED_FIELD_UNREADABLE,
                f"{_display_doc_type(ocr.detected_doc_type)}의 필수 정보를 읽지 못했습니다. 담당자가 원본을 확인합니다.",
                req, field="·".join(missing),
            ))

    # 2) 엔진 단건 검사 — 암호/화질/서명/발급일/입력일 대조/신뢰도.
    engine_doc = to_engine_document(req, ocr, declared_issue_date, file_format, req.date_basis)
    if (not ocr.is_encrypted and ocr.tier != "fixture" and requires_date(req, declared_issue_date)
            and engine_doc.issue_date is None):
        # A missing policy date is a specific review task even when the whole
        # read is uncertain. Absence cannot establish a date mismatch.
        findings.append(_finding(
            CODE_REQUIRED_FIELD_UNREADABLE,
            f"서류의 {DATE_FIELDS.get(req.date_basis, '기준 날짜')} 라벨과 날짜를 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
            req, field=DATE_FIELDS.get(req.date_basis, "기준 날짜"),
        ))
    # PdfText's missing label date is already REQUIRED_FIELD_UNREADABLE above.
    if (not ocr.is_encrypted and ocr.tier not in ("fixture", "pdftext")
            and ocr.detected_doc_type in ISSUE_DATED_TYPES
            and req.date_basis == "issue_date" and engine_doc.issue_date is None
            and (req.min_issue_date is not None or req.max_issue_date is not None)):
        # 11-18 S3: without a labeled or fixed-position issue date the period rule cannot run;
        # never let the document pass on that rule, and never guess a date from elsewhere.
        findings.append(_finding(
            CODE_ISSUE_DATE_MISSING,
            "서류에서 발급일을 확인하지 못해 발급 기간을 판정하지 못했습니다. 담당자가 원본을 확인합니다.",
            req, field="발급일",
        ))
    for f in engine_check_single_document(engine_doc, to_engine_spec(req)):
        finding = _finding(f.code.value, f.message, req)
        if f.code.value == "DECLARED_DATE_MISMATCH" and req.date_basis == "issue_date":
            actual = engine_doc.issue_date
            if actual is not None and declared_issue_date is not None:
                finding.message = (
                    f"서류에서 읽은 발급일은 {_date_korean(actual)}입니다. "
                    f"입력하신 날짜({_date_korean(declared_issue_date)})와 다릅니다. 서류를 보고 고쳐 주세요. "
                    f"(서류 날짜 {actual.isoformat()}, 입력 날짜 {declared_issue_date.isoformat()})"
                )
                finding.how_to_fix = "입력하신 발급일을 서류를 보고 다시 확인해 주세요."
                finding.detail = (
                    f"발급일 판독 신뢰도 {(engine_doc.date_confidence if engine_doc.date_confidence is not None else ocr.confidence):.2f} (전체 OCR {ocr.confidence:.2f}); "
                    f"확정 불일치 기준 {engine_config.OCR_CONFIDENCE_THRESHOLD:.2f} 이상."
                )
        elif f.code.value == "DOCUMENT_ISSUED_TOO_EARLY" and req.date_basis == "issue_date":
            actual = engine_doc.issue_date
            cutoff = req.min_issue_date
            if actual is not None and cutoff is not None:
                finding.message = (
                    f"서류에서 읽은 발급일은 {_date_korean(actual)}입니다. "
                    f"이 사업은 {_date_korean(cutoff)} 이후 발급된 서류만 인정합니다. "
                    f"(서류 발급일 {actual.isoformat()})"
                )
                finding.how_to_fix = (
                    f"{_date_korean(cutoff)} 이후 새로 발급받아 올려 주세요. "
                    f"(기준일: {cutoff.isoformat()})"
                )
        date_label = {
            "payment_date": "결제일", "interview_date": "면접일", "exam_date": "응시일",
        }.get(req.date_basis)
        if date_label:
            finding.message = finding.message.replace("발급일", date_label).replace("발급분", "기준 날짜")
            finding.how_to_fix = finding.how_to_fix.replace("발급일", date_label).replace("발급분", "기준 날짜")
        if (f.code.value in {"DOCUMENT_ISSUED_TOO_EARLY", "DOCUMENT_ISSUED_AFTER_APPLICATION"}
                and (engine_doc.date_confidence if engine_doc.date_confidence is not None else ocr.confidence)
                < engine_config.OCR_CONFIDENCE_THRESHOLD):
            _uncertain(finding)
        findings.append(finding)

    # 3) 데모가 얹는 항목.
    if not ocr.is_encrypted and ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT:
        findings.extend(_check_resident_pages(ocr, req))
    if ocr.is_screen_capture:
        findings.append(
            _finding(
                CODE_SCREEN_CAPTURE,
                "모니터 화면을 캡처한 이미지로 보입니다. 담당자가 직접 확인합니다.",
                req,
            )
        )

    # 서류에 반드시 찍혀 있어야 하는 항목. 취업패키지 응시확인서·성적표의
    # "응시일 표기 필수"가 여기로 들어온다. 사업별 하드코딩 없이 체크리스트가
    # 요구한 필드만 본다.
    #
    # 서류 종류가 이미 틀렸다면 필드를 따지지 않는다. "엉뚱한 서류다 + 그 서류에
    # 응시일이 없다"를 같이 띄우면 신청자는 무엇부터 고쳐야 할지 헷갈린다.
    if not ocr.is_encrypted and req.accepts(ocr.detected_doc_type):
        for name in req.required_fields:
            if not str(ocr.fields.get(name) or "").strip():
                if name == "결제금액" and req.slot_key.endswith("_receipt"):
                    findings.append(CheckFinding(
                        code=CODE_RECEIPT_AMOUNT_UNREADABLE,
                        message="영수증 결제금액을 자동으로 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
                        how_to_fix="영수증에 표시된 결제금액을 확인할 수 있도록 담당자에게 원본을 제출해 주세요.",
                        severity="NEEDS_REVIEW",
                    ))
                    continue
                if ocr.tier in ("localocr", "jbai") and ocr.engine != "pdftext":
                    # 사진·스캔을 OCR로 읽었으면 '안 적힌 것'과 '못 읽은 것'을 구별할 수 없다.
                    # 글자층 PDF에서 없을 때만 부적합으로 본다 (영수증 결제금액 미판독과 같은 처리).
                    findings.append(
                        _finding(
                            CODE_REQUIRED_FIELD_UNREADABLE,
                            f"'{req.label}'에서 {name}을(를) 자동으로 확인하지 못했습니다. 담당자가 원본을 확인합니다.",
                            req,
                            field=name,
                        )
                    )
                    continue
                findings.append(
                    _finding(
                        CODE_MISSING_REQUIRED_FIELD,
                        f"'{req.label}'에서 {name}을(를) 찾지 못했습니다. "
                        f"{name}이(가) 표기된 서류만 인정됩니다.",
                        req,
                        field=name,
                    )
                )

    if (not ocr.is_encrypted and ocr.detected_doc_type is DocType.NHIS_PAYMENT
            and req.slot_key == "nhis_payment" and req.premium_months):
        findings.extend(_check_billing_months(ocr, req))

    if (not ocr.is_encrypted and req.slot_key == "nhis_acquisition_loss" and req.recent_years
            and (ocr.fields.get("자격이력자료") or ocr.tier != "fixture")):
        try:
            data = json.loads(ocr.fields["자격이력자료"])
            issue = ocr.issue_date
            if issue is None:
                issue = date.fromisoformat(ocr.fields.get("발급일", ""))
            covered, explicit_period = _nhis_history_coverage(
                data, issue, req.recent_years, ocr.fields.get("양식판독상태") == "완전")
            if covered is None:
                raise ValueError("undetermined coverage")
            if covered is False:
                finding = _finding(
                    "NHIS_HISTORY_PERIOD_MISSING",
                    f"자격득실확인서에 최근 {req.recent_years}년 변동내역이 포함되지 않았습니다.",
                    req, years=str(req.recent_years),
                )
                if (not explicit_period or ocr.confidence < engine_config.OCR_CONFIDENCE_THRESHOLD
                        or ocr.image_quality < engine_config.IMAGE_QUALITY_THRESHOLD):
                    _uncertain(finding)
                findings.append(finding)
        except (ValueError, TypeError, KeyError):
            findings.append(_finding(
                "NHIS_HISTORY_PERIOD_UNREADABLE",
                "자격득실확인서의 조회 기간을 확인하지 못했습니다. 담당자가 확인합니다.", req,
            ))

    abstract_applicant_name = ocr.fields.get("초본신청인성명")
    abstract_applicant_birth = ocr.fields.get("초본신청인생년월일")
    abstract_applicant_birth_date = None
    try:
        abstract_applicant_birth_date = date.fromisoformat((abstract_applicant_birth or "")[:10])
    except ValueError:
        pass
    abstract_applicant_missing = (
        req.doc_type is DocType.RESIDENT_ABSTRACT
        and ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT
        and ocr.tier != "fixture"
        and (not abstract_applicant_name or abstract_applicant_birth_date is None)
    )
    if abstract_applicant_missing:
        findings.append(CheckFinding(
            CODE_RESIDENT_APPLICANT_UNREADABLE,
            "초본의 신청인 정보를 읽지 못해 담당자가 확인합니다.",
            severity="NEEDS_REVIEW",
            how_to_fix=RETAKE_GUIDANCE,
            detail="첫 쪽 신청인 성명과 생년월일을 모두 판독해야 본인인증 정보와 대조할 수 있습니다.",
        ))

    if (not ocr.is_encrypted and ocr.tier != "fixture"
            and ocr.detected_doc_type is DocType.INSURANCE_4):
        finding = _insurance_identity_unreadable(req, ocr)
        if finding:
            findings.append(finding)

    # 본인 대조 — 서류 종류가 맞았을 때만 본다 (엉뚱한 서류면 그 사유가 먼저다).
    # 판독이 확실할 때만 '본인 서류가 아님'으로 반려하고, 불확실하면 담당자에게 넘긴다.
    # 신청자 안내에는 서류에 적힌 남의 이름을 되읊지 않는다.
    # 시연용 고정 샘플(Tier1 fixture)은 전부 가상 인물 명의라 대조하지 않는다 — 실제로
    # 읽은 서류(로컬 판독·텍스트 PDF)만 대상이다. 본인 초본 + 나머지는 샘플로 시연할 수 있게.
    if (
        identity is not None
        and not ocr.is_encrypted
        and req.accepts(ocr.detected_doc_type)
    ):
        if ocr.detected_doc_type in (DocType.NHIS_PAYMENT, DocType.NHIS_QUALIFICATION):
            if unverified_ocr(ocr.confidence, ocr.fallback_reason):
                assessment = (
                    "NHIS_SUBSCRIBER_UNVERIFIED", "NEEDS_REVIEW",
                    "가입자 정보의 자동 대조가 보류되어 담당자가 확인합니다.",
                    "판독 신뢰도 또는 출처가 불확실해 가입자 정보를 대조할 수 없습니다.",
                )
                if _payment_identity_readable(ocr, file_format):
                    checked, mismatched = compare(identity, ocr.fields)
                    if len(checked) == 2:
                        assessment = None if not mismatched else (
                            CODE_NHIS_SUBSCRIBER_IDENTITY_REVIEW, "NEEDS_REVIEW",
                            "가입자와 신청자의 관계를 담당자가 확인합니다.",
                            "가입자 정보가 본인인증 정보와 다릅니다. 자격확인서에서 피부양자 관계를 확인하세요.",
                        )
            else:
                assessment = nhis_subscriber_assessment(
                    identity, str(ocr.detected_doc_type), ocr.fields, related_nhis_docs or []
                )
            if assessment:
                code, severity, applicant_message, officer_detail = assessment
                findings.append(CheckFinding(
                    code,
                    applicant_message,
                    HOW_TO_FIX.get(code, "가입자 명의 확인이 필요해 담당자가 확인합니다."),
                    severity=severity,
                    detail=officer_detail,
                ))
        elif ocr.detected_doc_type is DocType.NHIS_ACQUISITION_LOSS and ocr.tier != "fixture":
            checked, mismatched = compare(identity, ocr.fields)
            if len(checked) != 2 or mismatched:
                nhis_review_needed = True
                findings.append(_finding(
                    CODE_IDENTITY_UNCERTAIN,
                    "자격득실확인서의 성명·생년월일을 본인인증 정보와 확인해야 합니다. 담당자가 원본을 확인합니다.",
                    req,
                ))
        elif req.doc_type is DocType.RESIDENT_ABSTRACT and ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT and ocr.tier != "fixture":
            if abstract_applicant_missing:
                pass  # 신청인 칸 미판독은 위에서 인증 여부와 무관하게 확인필요로 기록했다.
            elif (abstract_applicant_name or "").replace(" ", "") != identity.name or abstract_applicant_birth_date != identity.birth:
                finding = CheckFinding(
                    CODE_IDENTITY_MISMATCH,
                    "본인이 직접 발급받은 초본이 아닙니다. 본인 명의로 발급받아 다시 올려 주세요.",
                    severity="FAIL",
                    detail=(
                        f"초본 첫 쪽 신청인 칸 판독: 성명={abstract_applicant_name}, 생년월일={abstract_applicant_birth_date.isoformat()}; "
                        f"본인인증 정보와 일치하지 않음."
                    ),
                )
                if ocr.confidence < engine_config.OCR_CONFIDENCE_THRESHOLD:
                    finding.code = CODE_IDENTITY_UNCERTAIN
                    _uncertain(finding)
                findings.append(finding)
            else:
                # 기존 주민등록표 성명·생년월일 대조도 유지한다. 신청인 칸이 본인과
                # 맞더라도 초본 본문에서 읽은 대상자 정보가 다르면 기존 신뢰도 규칙을 쓴다.
                _, mismatched = compare(identity, ocr.fields)
                if mismatched:
                    what = "·".join(mismatched)
                    if ocr.confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD:
                        findings.append(_finding(
                            CODE_IDENTITY_MISMATCH,
                            f"올리신 '{req.label}'의 {what}이(가) 본인인증 정보와 다릅니다.",
                            req,
                        ))
                    else:
                        findings.append(_finding(
                            CODE_IDENTITY_UNCERTAIN,
                            f"올리신 '{req.label}'의 {what}이(가) 본인인증 정보와 다르게 판독되었습니다. "
                            "담당자가 원본에서 직접 확인합니다.",
                            req,
                        ))
        elif req.doc_type is DocType.ADMIN_INFO_CONSENT and ocr.detected_doc_type is DocType.ADMIN_INFO_CONSENT:
            name = str(ocr.fields.get("성명") or "").strip()
            birth = str(ocr.fields.get("생년월일") or "").strip()[:10]
            try:
                birth_date = date.fromisoformat(birth)
            except ValueError:
                birth_date = None
            if not name or birth_date is None:
                findings.append(CheckFinding(
                    "ADMIN_CONSENT_IDENTITY_UNREADABLE",
                    "서식의 본인 정보를 자동 판독하지 못했습니다. 담당자가 원본을 확인합니다.",
                    severity="NEEDS_REVIEW",
                    detail="종이 서식의 성명과 생년월일을 모두 읽어 본인인증 정보와 대조해야 합니다.",
                ))
            elif name.replace(" ", "") != identity.name or birth_date != identity.birth:
                severity = "FAIL" if ocr.confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD else "NEEDS_REVIEW"
                findings.append(CheckFinding(
                    "ADMIN_CONSENT_IDENTITY_MISMATCH" if severity == "FAIL" else "ADMIN_CONSENT_IDENTITY_UNCERTAIN",
                    "서식의 본인 정보가 본인인증 정보와 다릅니다. 담당자가 원본을 확인합니다." if severity != "FAIL" else "본인 명의 서식이 아닙니다. 본인 명의 서식으로 다시 제출해 주세요.",
                    severity=severity,
                    detail=f"서식 판독 성명={name}, 생년월일={birth_date.isoformat()}; 본인인증 정보와 대조 결과 불일치.",
                ))
        elif ocr.tier != "fixture":
            _, mismatched = compare(identity, ocr.fields)
            if mismatched:
                what = "·".join(mismatched)
                if ocr.confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD:
                    findings.append(
                        _finding(
                            CODE_IDENTITY_MISMATCH,
                            f"올리신 '{req.label}'의 {what}이(가) 본인인증 정보와 다릅니다.",
                            req,
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            CODE_IDENTITY_UNCERTAIN,
                            f"올리신 '{req.label}'의 {what}이(가) 본인인증 정보와 다르게 판독되었습니다. "
                            "담당자가 원본에서 직접 확인합니다.",
                            req,
                        )
                    )

    if (
        req.doc_type is DocType.RESIDENT_ABSTRACT
        and ocr.fields.get("주소변동내역") in {"미포함", "없음"}
    ):
        # Only this absence finding depends on history-reading certainty.
        # Keep independent identity/date/type/page/quality failures unchanged.
        if (unverified_ocr(ocr.confidence, ocr.fallback_reason)
                or ocr.fields.get("주소이력상태") == "불확실"):
            findings.append(CheckFinding(
                CODE_MISSING_ADDRESS_HISTORY,
                "판독 불확실: 초본 주소이력 포함 여부를 자동으로 확인하지 못했습니다.",
                how_to_fix="다시 올리실 필요는 없습니다. 담당자가 원본을 확인합니다.",
                severity="NEEDS_REVIEW",
                detail="미포함 판독값의 신뢰도 또는 주소이력 영역이 불확실하여 누락으로 확정하지 않습니다.",
            ))
        else:
            findings.append(
                _finding(
                    CODE_MISSING_ADDRESS_HISTORY,
                    "주민등록초본에 최근 5년 주소변동내역이 포함되어 있지 않습니다.",
                    req,
                )
            )

    if (
        req.doc_type is DocType.RESIDENT_ABSTRACT
        and ocr.fields.get("주소이력건수") == "1"
    ):
        findings.append(CheckFinding(
            CODE_PAST_ADDRESS_OMISSION_SUSPECTED,
            "과거 주소 변동사항이 빠진 초본으로 보입니다. 정부24에서 '과거의 주소 변동사항'을 포함해 다시 발급받으면 거주기간이 정확히 계산됩니다.",
            severity="NEEDS_REVIEW",
            detail="판독한 주소 이력이 1건뿐이어서 과거 주소 변동사항이 생략됐을 가능성이 있습니다. 부적합으로 단정하지 않습니다.",
        ))

    if (ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT and req.accepts(ocr.detected_doc_type)
            and ocr.fields.get("주소이력상태") == "불확실"):
        # 주소이력상태=불확실(ocr/localocr._from_resident 주소이력불확실사유: 11-18 순번·빈 표, 11-21 후속 표, 11-26 시작 번호·
        # 표 밖 번호·끝 표시·스캔 안전장치). 확인필요만 낸다: 전입일·현주소시도는 '불확실'이라 자동 판정에 쓰이지 않고,
        # 다른 확정 FAIL은 그대로다.
        findings.append(CheckFinding(
            CODE_ADDRESS_HISTORY_INCOMPLETE,
            "초본 주소 이력 일부를 읽지 못했을 수 있습니다. 전입일과 주소 이력은 담당자가 원본에서 확인합니다.",
            how_to_fix="그대로 두셔도 담당자가 원본을 확인합니다. 주소 이력이 모든 쪽에 선명하게 보이는 초본 전체를 다시 올리면 더 빨리 확인됩니다.",
            severity="NEEDS_REVIEW",
            detail=f"세부 사유: {ocr.fields.get('주소이력불확실사유') or '미상'} "
                   f"({RESIDENT_HISTORY_REASON_LEGEND}).",
        ))

    if (ocr.detected_doc_type is DocType.NHIS_PAYMENT and req.accepts(ocr.detected_doc_type)
            and ocr.fields.get("월별고지금액상태") == "불확실"):
        # 11-19: a 2025-10~12 고지금액 may come from the 장기요양 column (or a 0원 pick); the income
        # decision does not use the amounts (facts._payment_amounts_trusted) and values are not guessed.
        findings.append(CheckFinding(
            CODE_PAYMENT_AMOUNT_COLUMN_UNCERTAIN,
            "납부확인서의 월별 건강보험료 고지금액을 확실히 읽지 못했습니다. 담당자가 원본에서 확인합니다.",
            how_to_fix="그대로 두셔도 담당자가 원본을 확인합니다. 월별 표가 선명하게 보이는 납부확인서를 다시 올리면 더 빨리 확인됩니다.",
            severity="NEEDS_REVIEW",
            detail=f"세부 사유: {ocr.fields.get('월별고지금액불확실사유') or '미상'} "
                   "(ZERO_AMOUNT 0원, CARE_RATIO 같은 줄 금액의 12~14%, HEADER_CARE 장기요양 머리글, "
                   "HEADER_UNCERTAIN 머리글 판독 불확실, LARGER_HEALTH 같은 줄 건강 머리글에 더 큰 금액).",
        ))

    if (ocr.detected_doc_type is DocType.NHIS_PAYMENT and req.accepts(ocr.detected_doc_type)
            and ocr.fields.get("구성머리글상태") == "불완전"):
        # 11-19 (T3): the 합계 row now agrees with the 건강 column even when a sub-header is damaged;
        # a lost 보수외소득월액 header line (legacy reader only, GAP or BOTH) is never a PASS. A
        # FRAGMENT alone leaves 구성머리글상태 unset and only records 구성머리글불완전사유.
        findings.append(CheckFinding(
            CODE_PAYMENT_COMPONENT_HEADER_INCOMPLETE,
            "납부확인서 월별 표의 보수외소득월액 머리글 일부를 읽지 못했습니다. 담당자가 원본에서 확인합니다.",
            how_to_fix="그대로 두셔도 담당자가 원본을 확인합니다. 월별 표가 선명하게 보이는 납부확인서를 다시 올리면 더 빨리 확인됩니다.",
            severity="NEEDS_REVIEW",
            detail=f"세부 사유: {ocr.fields.get('구성머리글불완전사유') or '미상'} "
                   "(GAP 머리글 줄 사이에 빠진 줄, BOTH 빠진 줄과 알려진 이름으로 완성되지 않은 머리글 조각).",
        ))

    from .manual_evidence import requires_manual_evidence
    if req.accepts(ocr.detected_doc_type) and requires_manual_evidence(ocr.detected_doc_type, ocr.tier):
        findings.append(CheckFinding(
            "MANUAL_EVIDENCE_REVIEW",
            f"'{req.label}'의 필수 증빙 내용은 담당자가 원본에서 확인합니다.",
            severity="NEEDS_REVIEW",
            detail="현재 자동 판독은 이 증빙의 필수 내용을 검증하지 않습니다. 제목·발급일만으로 적합 처리하지 않습니다.",
        ))

    if nhis_review_needed:
        # Incomplete or mismatching identity cannot establish this applicant's
        # eligibility. Retain legacy finding codes while sending them for review.
        for finding in findings:
            if finding.severity == "FAIL":
                _uncertain(finding)
    if any(f.severity == "FAIL" for f in findings):
        status = "FAIL"
    elif any(f.severity == "NEEDS_REVIEW" for f in findings):
        status = "NEEDS_REVIEW"
    else:
        status = "PASS"

    return CheckResult(status=status, findings=findings)


def _check_payment_paging(ocr: OcrResult, req: DocRequirement) -> list[CheckFinding]:
    from engine_v2.extractors import payment_paging, payment_completeness

    if ocr.is_encrypted or ocr.detected_doc_type is not DocType.NHIS_PAYMENT:
        return []
    raw = ocr.fields.get(payment_paging.FIELD)
    if raw is None:
        return []  # Historical rows without new evidence cannot prove an omission.
    folios_confirmed = False
    try:
        data = json.loads(raw)
        state = payment_paging.assess(data)
        file_count_valid = (type(ocr.page_count) is int and ocr.page_count > 0 and
                            isinstance(data, dict) and data.get("uploaded_page_count") == ocr.page_count)
        # Explicit upload slots replace the previous file. The current file is
        # the complete submission for that slot; never add files from a folder.
        if state == "INCOMPLETE" and file_count_valid and data["expected_total"] > ocr.page_count:
            return [_finding(CODE_PAGES_INCOMPLETE,
                "납부확인서에 표시된 전체 쪽수보다 받은 쪽이 적습니다. 빠진 쪽까지 모두 올려 주세요.", req)]
        folios_confirmed = file_count_valid and state in {"COMPLETE", "NOT_REQUIRED"}
        table = json.loads(ocr.fields.get(payment_completeness.FIELD, "null"))
        complete = (payment_paging.fallback_allowed(data, ocr.page_count) and
                    payment_completeness.confirmed(table, ocr.fields, ocr.issue_date, req.premium_months))
    except (TypeError, ValueError):
        complete = False
    if not complete and folios_confirmed:
        return [_finding(CODE_PAYMENT_TABLE_UNCERTAIN,
            "납부확인서의 조회기간·월별 금액·합계 또는 발급 정보를 검증하지 못했습니다. 담당자가 원본을 확인합니다.", req)]
    if not complete:
        return [_finding(CODE_PAYMENT_PAGING_UNCERTAIN,
            "납부확인서의 쪽수 표시 또는 조회기간·월별 표·발급 정보를 확실히 확인하지 못했습니다. "
            "담당자가 원본을 확인합니다.", req)]
    return []


#: Only corroborated text or supported print scans can clear this source
#: hold. Independent failures and other review reasons remain.
RESIDENT_ABSTRACT_AUTO_PASS_HOLD = True
CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW = "RESIDENT_ABSTRACT_MANUAL_REVIEW"
RESIDENT_ABSTRACT_HOLD_DETAIL = (
    "초본의 화면과 글자층을 독립적으로 대조해 필수 항목의 일치를 확인하지 못했습니다(D10). "
    "원본 화면의 신청인 성명·생년월일, 발급일, "
    "쪽표기와 모든 쪽 제출 여부, 마지막 주소이력·전입일을 판독값과 대조하세요."
)


def _resident_abstract_hold(req, ocr, result):
    """초본 칸·초본 판독 결과의 PASS를 확인필요로 보낸다 (D10, 위 설명). FAIL은 건드리지 않고 판독값을 바꾸지 않는다.

    이미 확인필요인 초본에도 사유를 더해 담당자가 보이는 원본과 대조해야 한다는 것을 알게 한다. 초본이 아닌 서류가 초본 칸에
    올라와 이미 다른 사유(종류 불일치·판별 불가)로 PASS가 아니면 더하지 않는다.
    """
    if not RESIDENT_ABSTRACT_AUTO_PASS_HOLD or result.status == "FAIL" or ocr.tier == "fixture":
        return result
    abstract_read = ocr.detected_doc_type is DocType.RESIDENT_ABSTRACT
    from engine_v2.pipeline.text_layer_trust import SCAN_MATCH, render_matched
    matched_scan = (ocr.tier == "localocr" and ocr.engine == "own" and ocr.fallback_reason == SCAN_MATCH
                    and not ocr.fields.get("주소이력상태") and not ocr.fields.get("판독검증실패"))
    if (abstract_read and (matched_scan or render_matched(ocr.tier, ocr.engine, ocr.fallback_reason))
            and ocr.confidence >= engine_config.OCR_CONFIDENCE_THRESHOLD):
        return result
    abstract_slot = req.accepts(DocType.RESIDENT_ABSTRACT)
    if not (abstract_read or abstract_slot) or (not abstract_read and result.status != "PASS"):
        return result
    if any(f.code == CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW for f in result.findings):
        return result
    path = "PDF 글자층" if ocr.engine == "pdftext" or ocr.tier == "pdftext" else f"판독 계층 {ocr.tier or '없음'}"
    result.findings.append(CheckFinding(
        CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW,
        "주민등록초본은 담당자가 원본을 직접 확인합니다.",
        how_to_fix="다시 올리실 필요는 없습니다. 담당자가 원본을 확인합니다.",
        severity="NEEDS_REVIEW",
        detail=f"{RESIDENT_ABSTRACT_HOLD_DETAIL} 판독 경로: {path}.",
    ))
    result.status = "NEEDS_REVIEW"
    return result


def check_document(
    req: DocRequirement,
    ocr: OcrResult,
    declared_issue_date: date | None = None,
    file_format: str = "pdf",
    identity: Identity | None = None,
    related_nhis_docs: list[tuple[str, dict[str, str]]] | None = None,
    suggested_slot_label: str | None = None,
) -> CheckResult:
    """Combine independent payment paging, essential fields and file quality."""
    result = _check_document(req, ocr, declared_issue_date, file_format, identity,
                             related_nhis_docs, suggested_slot_label)
    for finding in _check_payment_paging(ocr, req):
        if not any(f.code == finding.code and f.severity == finding.severity for f in result.findings):
            result.findings.append(finding)
    if (not ocr.is_encrypted and ocr.detected_doc_type is DocType.INSURANCE_4
            and req.accepts(ocr.detected_doc_type) and insurance_workplace.name_review(ocr.fields)):
        result.findings.append(CheckFinding(
            insurance_workplace.CODE,
            "같은 관리번호의 사업장 명칭이 서로 다르게 판독되었습니다. 담당자가 원본 명칭 칸을 확인합니다.",
            how_to_fix="그대로 제출해도 담당자가 원본을 확인합니다. 사업장 명칭이 선명한 전체 서류를 올리면 확인에 도움이 됩니다.",
            severity="NEEDS_REVIEW", detail=insurance_workplace.REASON,
        ))
        if result.status == "PASS":
            result.status = "NEEDS_REVIEW"
    _review_uncertain_absence(result)
    if (not ocr.is_encrypted and req.accepts(ocr.detected_doc_type)
            and ocr.fields.get("열람용표시") == "있음"):
        # 11-18: a printed '열람용' (viewing copy) mark is never accepted automatically. Officer-only reason.
        result.findings.append(CheckFinding(
            CODE_VIEW_ONLY_DOCUMENT, "열람용 문서입니다. 발급일과 원본 여부를 담당자가 확인합니다.",
            severity="NEEDS_REVIEW", detail="서류에 '열람용' 문구가 인쇄되어 있습니다.",
        ))
        if result.status == "PASS":
            result.status = "NEEDS_REVIEW"
    result = finalize_image_quality(req, ocr, result, file_format)
    # 11-30 D10: 초본 PASS → 확인필요 (공통 _resident_abstract_hold). 화질 판정 뒤에 둬 확정 FAIL은 그대로 둔다.
    result = _resident_abstract_hold(req, ocr, result)
    from engine_v2.pipeline.text_layer_trust import needs_text_review
    if (result.status != "FAIL" and needs_text_review(ocr.detected_doc_type, ocr.tier,
            ocr.engine, ocr.fallback_reason, file_format)):
        result.findings.append(CheckFinding(
            "PDF_TEXT_UNVERIFIED", "담당자가 PDF 원본의 표시 내용과 판독값을 직접 확인합니다.",
            how_to_fix="다시 올리실 필요는 없습니다. 담당자가 원본을 확인합니다.",
            severity="NEEDS_REVIEW",
            detail="D10-b 임시 안전장치: PDF 글자층과 화면의 값이 같은지 검증되지 않았습니다. "
                   "성명·날짜·금액·이력 등 결정 필드를 원본과 대조하세요. 추출값은 미확인 보조값입니다."))
        result.status = "NEEDS_REVIEW"
    return result


#: Absence FAIL codes without their own region-level proof (11-18 S4). MISSING_ADDRESS_DATES,
#: the certain MISSING_BILLING_MONTHS and NHIS_HISTORY_PERIOD_MISSING already require the region
#: itself to be read with confidence >= 0.85, so an unrelated reading cap does not weaken them.
ABSENCE_FAIL_CODES = frozenset({CODE_MISSING_ADDRESS_HISTORY, "MISSING_REQUIRED_FIELD"})
#: Evidence that the region behind an absence was not read reliably.
UNCERTAIN_READING_CODES = frozenset({CODE_REQUIRED_FIELD_UNREADABLE, "LOW_OCR_CONFIDENCE"})
UNCERTAIN_ABSENCE_PREFIX = "판독 불확실: "


def _review_uncertain_absence(result: CheckResult) -> None:
    """11-18 S4: 'absent' rejects only when the region was read reliably.

    An absence FAIL that comes with an unreadable required field or low reading confidence
    may be a reading failure, so it becomes NEEDS_REVIEW and says so. FAIL to NEEDS_REVIEW only.
    """
    if not any(f.code in UNCERTAIN_READING_CODES for f in result.findings):
        return
    changed = False
    for finding in result.findings:
        if finding.code in ABSENCE_FAIL_CODES and finding.severity == "FAIL":
            finding.severity = "NEEDS_REVIEW"
            if not finding.message.startswith(UNCERTAIN_ABSENCE_PREFIX):
                finding.message = UNCERTAIN_ABSENCE_PREFIX + finding.message
            changed = True
    if changed:
        result.status = ("FAIL" if any(f.severity == "FAIL" for f in result.findings) else
                         "NEEDS_REVIEW" if any(f.severity == "NEEDS_REVIEW" for f in result.findings) else "PASS")


def finalize_image_quality(
    req: DocRequirement,
    ocr: OcrResult,
    result: CheckResult,
    file_format: str = "pdf",
) -> CheckResult:
    """Apply the shared quality policy after required-field observations settle."""
    if not ocr.is_encrypted:
        result.findings[:] = [f for f in result.findings if f.code != "LOW_IMAGE_QUALITY"]
        specific_resolution = any(f.code == CODE_IMAGE_RESOLUTION_TOO_LOW for f in result.findings)
        required_fields_unreadable = any(
            f.code in ESSENTIAL_FIELD_UNREADABLE_CODES
            or f.code == CODE_MISSING_BILLING_MONTHS and f.severity == "NEEDS_REVIEW"
            or f.code in {CODE_NHIS_SUBSCRIBER_IDENTITY_REVIEW, "NHIS_SUBSCRIBER_UNVERIFIED"}
            and not str(ocr.fields.get("성명") or ocr.fields.get("가입자성명") or "").strip()
            for f in result.findings
        )
        quality_status = engine_image_quality_status(
            ocr.image_quality,
            classification_succeeded=ocr.detected_doc_type is not None,
            required_fields_readable=not required_fields_unreadable,
            verified_small_print=verified_small_print(vars(ocr), file_format),
        )
        if quality_status != engine_models.Status.PASS and not specific_resolution:
            finding = _finding("LOW_IMAGE_QUALITY", "이미지가 흐리거나 작아 읽을 수 없습니다.", req)
            finding.severity = quality_status.value
            if quality_status == engine_models.Status.NEEDS_REVIEW:
                finding.message = IMAGE_QUALITY_REVIEW_MESSAGE
                finding.how_to_fix = QUALITY_REVIEW_GUIDANCE
            result.findings.append(finding)
        result.status = ("FAIL" if any(f.severity == "FAIL" for f in result.findings) else
                         "NEEDS_REVIEW" if any(f.severity == "NEEDS_REVIEW" for f in result.findings) else "PASS")
    if file_format.lower() == "pdf":
        for finding in result.findings:
            finding.message = finding.message.replace(PHOTO_RETAKE_GUIDANCE, "")
            finding.how_to_fix = finding.how_to_fix.replace(PHOTO_RETAKE_GUIDANCE, "")
    return result
