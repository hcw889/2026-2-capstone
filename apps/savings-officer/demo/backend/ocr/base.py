"""OCR adapter interface and stored raw observations.

The current chain in ocr/__init__.py is FixtureOcr (tests only; disabled in
servers), optional JbaiOcr, LocalOcr (engine_v2 / pinned PP-OCRv5 ONNX or PDF
text), PdfTextOcr, then the Upstage stub. An unavailable adapter yields to the
next one; exhausted reads have zero confidence and need officer review.
Resident-specific failures retain their conservative boundary and D10 hold.

Fields and boxes are observations for original review, not confirmed facts.
Downstream consumers must retain confidence and visibility provenance; see
capstone handoff/02 and handoff/17. No adapter proves document authenticity.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

from ..rules.doc_types import DocType
from engine_v2.pipeline.privacy import mask_data, mask_rrn


@dataclass(frozen=True)
class BBox:
    """원본 파일에서 값을 읽어낸 위치. 담당자 화면 하이라이트용(R2.4/R4.3).

    좌표계는 PDF 포인트(좌상단 원점). 이미지는 픽셀.
    """

    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    def as_dict(self) -> dict[str, float | int]:
        return {"page": self.page, "x0": self.x0, "y0": self.y0, "x1": self.x1, "y1": self.y1}


@dataclass
class OcrResult:
    """서류 한 건(또는 한 페이지)의 판독 결과."""

    #: 판독된 문서 종류. 분류 실패 시 None.
    detected_doc_type: DocType | None = None
    #: 0.0 ~ 1.0. 엔진의 OCR_CONFIDENCE_THRESHOLD(0.85)와 비교된다.
    confidence: float = 0.0
    #: 0.0 ~ 1.0. 엔진의 IMAGE_QUALITY_THRESHOLD(0.6)와 비교된다.
    image_quality: float = 1.0
    #: 서류 본문에서 읽은 발급일.
    issue_date: date | None = None
    #: 서명란 감지 결과. 서명이 필요 없는 서류는 None.
    has_signature: bool | None = None
    #: {"성명": "홍길동", "가구원수": "4", ...}
    fields: dict[str, str] = field(default_factory=dict)
    #: 필드명 → 원본 좌표
    bboxes: dict[str, BBox] = field(default_factory=dict)
    #: 암호가 걸렸거나 열 수 없는 파일.
    is_encrypted: bool = False
    #: 모니터 화면을 캡처한 것으로 의심됨 (공고문: 화면 캡처 불인정).
    is_screen_capture: bool = False
    page_count: int = 1
    #: 어느 계층이 읽었는지. 담당자 API용(화면 표시는 앱별로 다름).
    tier: str = "none"
    #: 실제로 글자를 읽은 엔진(own·jbai·pdftext 등). 담당자 API용, 신청자에게 노출하지 않음.
    engine: str = ""
    #: 앞 계층이 실패해 다음 계층으로 넘어온 사유. 담당자 화면 전용 — 신청자 응답에는 싣지 않는다.
    fallback_reason: str = ""
    #: 판독을 유지했을 때 담당자가 참고할 품질 메모. 신청자 응답에는 싣지 않는다.
    quality_note: str = ""
    #: OCR 본문에서 찾은 종류 단서. 신청자 응답에는 보내지 않는다.
    classification_evidence: str = ""
    #: 문서 종류 판별 신뢰도. 추출 필드 신뢰도와 분리한다.
    classification_confidence: float = 0.0
    #: 판독 소요 시간(ms). R2.1의 5초 기준을 화면에서 보여주기 위해 남긴다.
    elapsed_ms: int = 0
    #: Fixed labels only. For officer inspection, outside extracted facts and AI input.
    payment_retry_note: str = ""

    def __post_init__(self) -> None:
        self.fields = mask_data(self.fields)
        self.fallback_reason = mask_rrn(self.fallback_reason)
        self.quality_note = mask_rrn(self.quality_note)
        self.classification_evidence = mask_rrn(self.classification_evidence)

    def bboxes_as_dict(self) -> dict[str, dict[str, float | int]]:
        return {k: v.as_dict() for k, v in self.bboxes.items()}


class OcrFallback(Exception):
    """계층이 맡은 파일을 읽다 실패했음을 알린다. 체인은 `reason`을 기록하고 다음 계층으로 넘어간다.

    `reason`은 담당자 화면에 그대로 보이므로 키·응답 본문·서류 내용을 넣지 않는다.
    """

    def __init__(self, reason: str, fallback_result: OcrResult | None = None) -> None:
        reason = mask_rrn(reason)
        super().__init__(reason)
        self.reason = reason
        self.fallback_result = fallback_result


@runtime_checkable
class OcrAdapter(Protocol):
    """판독기 한 계층.

    `read`는 처리하지 못한 파일에 대해 `None`을 돌려준다. 예외를 던지지 않는다 —
    한 계층이 실패해도 다음 계층으로 넘어가야 하기 때문이다.
    """

    name: str

    def read(self, file_path: str, expected: DocType | None) -> OcrResult | None: ...


#: 11-28 이전에는 열지 못한 파일의 사유에 라이브러리 예외 문장(저장 경로 포함)을 그대로 붙여 저장했다.
_LEGACY_OPEN_ERROR = ("파일을 열 수 없습니다: ", "이미지를 열 수 없습니다: ")


def without_open_error_text(fields: dict) -> dict:
    """담당자 응답용: 11-28 이전에 저장된 `판독실패` 사유에서 예외 문장(서버 저장 경로)을 뺀다. 다른 값은 그대로다.

    새로 저장하는 사유에는 경로가 없다(pdftext). 이미 저장된 행은 고치지 않고 응답할 때만 가린다.
    """
    reason = fields.get("판독실패")
    if isinstance(reason, str):
        for prefix in _LEGACY_OPEN_ERROR:
            if reason.startswith(prefix):
                return {**fields, "판독실패": prefix[:-2] + "."}
    return fields


#: 서버 저장 경로로 보이는 토막 (순서대로 가린다).
_STORAGE_PATHS = (
    # 저장소 폴더를 지나는 절대 경로: 드라이브·루트·UNC에서 시작해 `/storage/`(윈도우 `\\storage\\`)를 지나 공백 전까지.
    # 경로 앞부분에 공백이 있어도(`/Users/My Name/…`, `C:\\Program Files\\…`) 시작부터 가린다. 인터넷 주소는 걸리지 않는다.
    re.compile(r"""(?<![\w.:/\\])(?:[A-Za-z]:[\\/]|[/\\])[^'"\r\n]*?[/\\]storage[/\\][^\s'"]*"""),
    # 앞에 다른 폴더가 붙은 상대 경로(`demo/storage/documents/…`).
    re.compile(r"""(?<![\w.:/\\])(?!https?://)[^\s'"]*[/\\]storage[/\\][^\s'"]*"""),
    # 저장소 기준 상대 경로(DB에 저장하는 모양: `storage/documents/…`, `storage/signatures/…`).
    re.compile(r"""(?<![\w.:/\\-])storage[/\\](?:documents|signatures|forms_exports)[/\\][^\s'"]*"""),
    # 업로드 임시 파일 이름.
    re.compile(r"""[^\s'"]*jeonbuk-upload-[^\s'"]*"""),
)
STORAGE_PATH_MARK = "(저장 경로 생략)"


def without_storage_paths(value):
    """응답으로 내보내는 저장 값에서 서버 저장 경로로 보이는 토막을 가린다(문자열·dict·list 안쪽까지). 값의 모양은 그대로다.

    지금 저장하는 값에는 경로가 없다. 이 함수는 **이미 저장된 과거 행**과 앞으로 생길지 모르는 누락에 대한 두 번째 방어다:
    11-28 이전 행의 `판독실패`(`without_open_error_text`가 문장째 바꾼다)처럼 예외 문장이 섞여 저장된 값이 다른 키·다른
    응답으로 나가도 경로는 나가지 않는다. 저장된 행은 고치지 않는다(응답할 때만 가린다). 경로가 없는 값은 그대로 돌려준다.
    날짜(`2026/11/28`)·쪽 표기(`1/3`)·주소·인터넷 주소·사유 코드는 건드리지 않는다.
    """
    if isinstance(value, str):
        if "storage" not in value and "jeonbuk-upload-" not in value:
            return value
        cleaned = value
        for pattern in _STORAGE_PATHS:
            cleaned = pattern.sub(STORAGE_PATH_MARK, cleaned)
        return cleaned if cleaned != value else value
    if isinstance(value, dict):
        return {key: without_storage_paths(item) for key, item in value.items()}
    if isinstance(value, list):
        return [without_storage_paths(item) for item in value]
    return value


def unreadable(reason: str, *, tier: str) -> OcrResult:
    """파일을 열지 못했을 때의 결과. 엔진이 UNREADABLE_FILE로 잡는다."""
    return OcrResult(
        detected_doc_type=None,
        confidence=0.0,
        image_quality=0.0,
        is_encrypted=True,
        fields={"판독실패": reason},
        tier=tier,
    )
