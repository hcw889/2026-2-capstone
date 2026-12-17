"""Fallback PDF text-layer reader (PyMuPDF).

Reads supported labels and their observed coordinates without OCR. It does not
prove that a text layer matches visible glyphs or that a document is authentic.
The chain applies visibility checks and holds uncorroborated resident reads. Generic qualification forms have no name/birth reader;
notification subscriber cells use LocalOcr's dedicated coordinate extractor.
Encrypted/unreadable files retain the existing conservative result.

공통 OCR 혼합 파일: read_page_text·VIEWING_COPY_*·viewing_copy_note·mark_viewing_copy(두배적금 '열람용' 정책) 밖의
최상위 블록은 두 저장소에서 같아야 한다(common_ocr_parity.MIXED).
"""

import re
from datetime import date
from pathlib import Path

from ..rules.doc_types import DocType
from .base import BBox, OcrResult, unreadable
from engine_v2.pipeline.privacy import mask_rrn

NAME = "pdftext"

#: 문서종류 분류 키워드. 앞에 오는 항목부터 검사하므로 **더 구체적인 것을 위에** 둔다.
#: 예: "주민등록표 초본"이 "주민등록표"보다 먼저 와야 초본/등본이 갈린다.
DOC_TYPE_KEYWORDS: list[tuple[DocType, tuple[str, ...]]] = [
    # 실측(2026-11-10): 실제 초본 제목은 "주민등록표 ( 초 본 )" → 공백 제거 후 "주민등록표(초본)".
    # 괄호가 남아 기존 키워드로는 안 잡혔다. 본문 첫 문장 "이 초본은 ..."도 함께 본다.
    (DocType.RESIDENT_ABSTRACT, ("주민등록표초본", "주민등록초본", "주민등록표(초본)", "이초본은")),
    (DocType.RESIDENT_CERTIFICATE, ("주민등록표등본", "주민등록등본", "주민등록표(등본)", "이등본은")),
    (DocType.NHIS_ACQUISITION_LOSS, ("자격득실확인서",)),
    (DocType.NHIS_QUALIFICATION, ("자격확인서", "건강보험자격확인")),
    (DocType.NHIS_PAYMENT, ("보험료납부확인서", "건강보험료납부확인")),
    (DocType.INSURANCE_4, ("4대사회보험가입자가입내역확인서", "4대사회보험정보연계")),
    (DocType.DAILY_WORK_RECORD, ("일용근로내역", "일용근로·노무제공내역서", "일용근로ㆍ노무제공내역서", "일용근로노무제공내역서")),
    (DocType.BIZ_REG_PROOF, ("사업자등록증명",)),
    (DocType.BIZ_REG_CERT, ("사업자등록증",)),
    (DocType.FARM_BIZ_CERT, ("농업경영체",)),
    (DocType.FISHERY_BIZ_CERT, ("어업경영체",)),
    (DocType.LABOR_CONTRACT, ("근로계약서",)),
    (DocType.ADMIN_INFO_CONSENT, ("행정정보공동이용",)),
    (DocType.ID_PHOTO_COPY, ("면접용사진사본", "면접용증명사진사본", "면접사진")),
    (DocType.INTERVIEW_CONFIRMATION, ("면접확인서", "면접참석확인서", "면접사실확인서")),
    (DocType.EXAM_CONFIRMATION, ("응시확인서", "응시사실확인서", "응시증명서")),
    (DocType.EXAM_TRANSCRIPT, ("성적표", "성적통지서", "성적증명서", "성적확인서")),
    # 비슷하지만 인정되지 않는 서류(도청 문제 제안서). 영수증보다 먼저 본다.
    (DocType.ADMISSION_TICKET, ("수험표",)),
    (DocType.REGISTRATION_CONFIRMATION, ("접수확인서",)),
    # Recognition-only exclusions: a tax withholding receipt is not proof of payment.
    (DocType.FAMILY_RELATION_CERTIFICATE, ("가족관계증명서",)),
    (DocType.WITHHOLDING_RECEIPT, ("원천징수영수증",)),
    # 카드 전표·결제 화면·이체 확인증은 '영수증'이라는 말이 없을 수 있다.
    (DocType.PAYMENT_RECEIPT, ("영수증", "매출전표", "신용승인", "카드승인", "결제가완료", "결제완료",
                               "이체확인증")),
]

#: "2026년 3월 5일" / "2026. 3. 5." / "2026-03-05" / "2026/03/05"
_DATE_RE = re.compile(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?")
#: 발급일 라벨 뒤에 오는 날짜만 따로 잡는다.
_ISSUE_LABEL_RE = re.compile(
    r"(?:발급일자?|발행일자?|발급년월일|교부일자)\s*[:：]?\s*"
    r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"
)
_TRANSFER_RE = re.compile(
    r"(?:최종전입일|전입일자?|신고일)\s*[:：]?\s*"
    r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"
)
_APPLICANT_RE = re.compile(
    r"신청인[:：]?([가-힣]{2,6})[（(]?"
    r"(\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{4}년\d{1,2}월\d{1,2}일|\d{8})(?!\d)"
)
#: 건강보험 자격확인서의 "가구원수 4명" 표기만 읽는다.
_HOUSEHOLD_RE = re.compile(r"가구원\s*수\s*[:：]?\s*(\d{1,2})")
#: 건강보험료 고지금액. 세 자리 콤마 표기를 그대로 잡는다.
_PREMIUM_RE = re.compile(
    r"(?:고지금액|보험료|월보험료|합계금액)\s*[:：]?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{4,})"
)
#: 초본의 과거 주소이력 블록.
_ADDRESS_HISTORY_HINTS = ("주소변동", "변동사유", "세대주및관계", "번지")
#: 응시확인서·성적표의 응시일. 취업패키지 사업계획서가 "응시일 표기 필수"를 명문화했다.
_EXAM_DATE_RE = re.compile(
    r"(?:응시일자?|시험일자?|검정일자?|시험시행일)\s*[:：]?\s*"
    r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"
)
#: 결제영수증의 금액. 실비 정산이 이 값과 한도를 비교한다.
_PAYMENT_RE = re.compile(
    r"(?:결제금액|승인금액|총결제금액|받은금액|판매금액|합계)\s*[:：]?\s*"
    r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{3,})"
)
_ADMIN_NAME_RE = re.compile(r"(?:신청인|성명)\s*[:：]?\s*([가-힣]{2,6})")
_ADMIN_BIRTH_RE = re.compile(r"(?:생년월일|주민등록번호)\s*[:：]?\s*(\d{4})\s*[.\-/년]?\s*(\d{2})\s*[.\-/월]?\s*(\d{2})")

#: 흔한 모니터 해상도. 화면 캡처 휴리스틱에 쓴다.
SCREEN_RESOLUTIONS = [
    (1280, 720), (1366, 768), (1440, 900), (1536, 864), (1600, 900),
    (1680, 1050), (1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600),
    (2880, 1800), (3440, 1440), (3840, 2160),
]


def _squeeze(text: str) -> str:
    """공백을 모두 지운 비교용 문자열. PDF 텍스트는 글자 사이에 공백이 섞인다."""
    return re.sub(r"\s+", "", text)


def classify(text: str) -> DocType | None:
    """본문 텍스트로 문서 종류를 판별한다."""
    return classify_with_evidence(text)[0]


#: 4대보험 대체 판별: 고정 키워드가 하나도 맞지 않을 때만 본다. 제목 두 조각이 떨어져 있어도
#: (예: 둘째 줄 왼쪽의 용도 표시 '확인용'이 끼어든 제목) 4대보험 추출기의 서식 인식
#: (engine_v2/extractors/insurance_4.py)과 같은 범위로 받아들인다.
INSURANCE_4_FRAGMENTS = ("4대사회보험", "가입자가입내역확인서")


def classify_with_evidence(text: str) -> tuple[DocType | None, str]:
    """기대 슬롯과 무관하게 본문 제목·서식 키워드로 종류와 근거를 고른다."""
    flat = _squeeze(text)
    for doc_type, keywords in DOC_TYPE_KEYWORDS:
        for keyword in keywords:
            if _squeeze(keyword) in flat:
                return doc_type, f"본문에서 '{keyword}' 제목·서식 단서를 확인했습니다."
    if all(fragment in flat for fragment in INSURANCE_4_FRAGMENTS):
        return DocType.INSURANCE_4, "본문에서 '4대사회보험'과 '가입자가입내역확인서' 제목 조각을 함께 확인했습니다."
    return None, "본문에서 지원 서류의 제목·서식 단서를 찾지 못했습니다."


def _resident_with_family_notice(pages) -> tuple[DocType | None, str]:
    """Only discount family-certificate mentions in small, lower-page notice lines."""
    from statistics import median
    from engine_v2.pipeline.layout import group_lines, line_text, normalize
    from engine_v2.pipeline.resident_title import classify_resident_title

    keyword = DocType.FAMILY_RELATION_CERTIFICATE.value
    kind = None
    mentions = 0
    for page, result in pages:
        # Require a distinct, consistent resident title on *each* sheet. A
        # different certificate or a page without a title cannot borrow one.
        title, evidence = classify_resident_title([(page, result)])
        if not title or (kind and kind != title):
            return None, ""
        kind = title
        words = normalize(result.words, page.page, page.pixel_size)
        ordinary = median(w.y1 - w.y0 for w in words if re.search("[가-힣]", w.text))
        flat = _squeeze(result.text)
        if classify(flat.replace(keyword, "")) is not None:
            return None, ""  # A competing form keyword is not a footer-only collision.
        count = flat.count(keyword)
        footer_count = 0
        for row in group_lines(words):
            text = _squeeze(line_text(row))
            if keyword not in text:
                continue
            if (any(w.cy < 75 or w.cy > 100 for w in row)
                    or median(w.y1 - w.y0 for w in row) > ordinary
                    or len(text.replace(keyword, "")) < 4):
                return None, ""
            footer_count += text.count(keyword)
        if count != footer_count:
            return None, ""
        mentions += count
    if not mentions:
        return None, ""
    detected = DocType.RESIDENT_ABSTRACT if kind == "abstract" else DocType.RESIDENT_CERTIFICATE
    return detected, evidence + " 가족관계증명서 문구는 하단 안내문에서만 확인했습니다."


def classify_pages_with_evidence(pages) -> tuple[DocType | None, str]:
    """Check a possible footer collision before accepting a family certificate."""
    detected, evidence = classify_with_evidence("\n".join(r.text for _, r in pages))
    if detected == DocType.FAMILY_RELATION_CERTIFICATE:
        resident, title = _resident_with_family_notice(pages)
        if resident:
            return resident, title
    if detected is not None:
        return detected, evidence
    from engine_v2.extractors.daily_work_record import recognizes
    if recognizes(pages):
        return DocType.DAILY_WORK_RECORD, "좌표상 상단 일용근로·노무제공내역서 제목을 확인했습니다."
    from engine_v2.pipeline.resident_title import classify_resident_title
    kind, fallback_evidence = classify_resident_title(pages)
    if kind is None:
        return None, evidence
    return (DocType.RESIDENT_ABSTRACT if kind == "abstract" else DocType.RESIDENT_CERTIFICATE), fallback_evidence


def _to_date(groups: tuple[str, str, str]) -> date | None:
    try:
        return date(int(groups[0]), int(groups[1]), int(groups[2]))
    except ValueError:
        return None


def extract_issue_date(text: str) -> date | None:
    """발급일 라벨로 확인한 날짜만 읽는다. 다른 날짜로 추측하지 않는다."""
    labeled = _ISSUE_LABEL_RE.search(_squeeze(text))
    if labeled:
        return _to_date(labeled.groups())  # type: ignore[arg-type]
    return None


def extract_transfer_in(text: str) -> date | None:
    """초본의 최종 전입일. 라벨이 없으면 주소 변동 이력의 마지막 날짜를 쓴다."""
    labeled = _TRANSFER_RE.search(_squeeze(text))
    if labeled:
        return _to_date(labeled.groups())  # type: ignore[arg-type]
    return None


def extract_applicant(text: str) -> tuple[str, date] | None:
    """초본 첫 쪽의 신청인 성명·생년월일. 라벨이 없거나 형식이 불명확하면 비운다."""
    match = _APPLICANT_RE.search(_squeeze(text))
    if not match:
        return None
    name, raw_date = match.groups()
    labeled = _DATE_RE.fullmatch(raw_date)
    if labeled:
        birth = _to_date(labeled.groups())
    else:
        try:
            birth = date(int(raw_date[:4]), int(raw_date[4:6]), int(raw_date[6:8]))
        except ValueError:
            return None
    return (name, birth) if birth else None


def extract_household_size(text: str) -> str | None:
    m = _HOUSEHOLD_RE.search(_squeeze(text))
    return m.group(1) if m else None


def extract_premium(text: str) -> str | None:
    """건강보험료 고지금액. 실납부액이 아니라 고지금액이 심사 기준이다."""
    m = _PREMIUM_RE.search(_squeeze(text))
    return m.group(1).replace(",", "") if m else None


def extract_exam_date(text: str) -> date | None:
    """응시확인서·성적표의 응시일. 없으면 서류로 인정되지 않는다."""
    m = _EXAM_DATE_RE.search(_squeeze(text))
    return _to_date(m.groups()) if m else None  # type: ignore[arg-type]


def extract_payment_amount(text: str) -> str | None:
    """결제영수증 금액. 실비 한도 비교의 근거값이다."""
    m = _PAYMENT_RE.search(_squeeze(text))
    return m.group(1).replace(",", "") if m else None


def has_address_history(text: str) -> bool | None:
    """Return a history hint, explicit local absence, or unobserved evidence.

    False requires the address-history label's own negative value. Missing hints
    are None, never proof of omission. True is only the existing positive hint;
    it does not prove completeness or authorize automatic approval (D10).
    """
    if re.search(r"주소\s*변동\s*내역\s*[:：]?\s*(?:없\s*음|미\s*포\s*함)(?![가-힣])", text):
        return False
    return True if any(h in _squeeze(text) for h in _ADDRESS_HISTORY_HINTS) else None


def _locate(page, needle: str, page_index: int) -> BBox | None:
    """페이지에서 문자열 위치를 찾아 bbox로. 못 찾으면 None."""
    try:
        rects = page.search_for(needle)
    except Exception:  # noqa: BLE001 - 좌표를 못 구해도 판독은 계속돼야 한다
        return None
    if not rects:
        return None
    r = rects[0]
    return BBox(page_index, float(r.x0), float(r.y0), float(r.x1), float(r.y1))


def _confidence(text: str, doc_type: DocType | None, issue_date: date | None) -> float:
    """텍스트 레이어 판독의 신뢰도 추정.

    상용 OCR처럼 문자 단위 확률이 없으므로, **읽어낸 신호의 개수**로 근사한다.
    엔진 임계값(0.85)과 직접 비교되는 값이라 계산 근거를 눈에 보이게 둔다.
    길이만으로 매기면 짧지만 정확한 서류가 부당하게 담당자 큐로 밀려난다.
    """
    if doc_type is None:
        return 0.55  # 종류를 모르면 담당자 확인 대상
    length = len(_squeeze(text))
    score = 0.6
    score += 0.2  # 문서종류 판별 성공
    if issue_date is not None:
        score += 0.1
    if length >= 150:
        score += 0.05
    if length >= 400:
        score += 0.05
    return round(min(score, 1.0), 2)


def read_page_text(text: str, page, page_index: int) -> OcrResult:
    """페이지 텍스트 하나를 판독 결과로 만든다. 병합 PDF 분리에서도 이걸 쓴다."""
    text = mask_rrn(text)
    doc_type, type_evidence = classify_with_evidence(text)
    issue_date = extract_issue_date(text)

    fields: dict[str, str] = {}
    bboxes: dict[str, BBox] = {}

    if issue_date:
        fields["발급일"] = issue_date.isoformat()
        box = _locate(page, f"{issue_date.year}", page_index) if page else None
        if box:
            bboxes["발급일"] = box

    transfer_in = extract_transfer_in(text)
    if transfer_in:
        fields["전입일"] = transfer_in.isoformat()
    if "열람용" in _squeeze(text or ""):
        fields[VIEWING_COPY_FIELD] = "있음"

    size = extract_household_size(text)
    if size:
        fields["가구원수"] = size
        box = _locate(page, size, page_index) if page else None
        if box:
            bboxes["가구원수"] = box

    premium = extract_premium(text)
    if premium:
        fields["건강보험료"] = premium
        box = _locate(page, f"{int(premium):,}", page_index) if page else None
        if box:
            bboxes["건강보험료"] = box

    if doc_type is DocType.RESIDENT_ABSTRACT:
        history = has_address_history(text)
        fields["주소변동내역"] = {True: "포함", False: "미포함", None: "불확실"}[history]
        if history is None:
            fields["주소이력상태"] = "불확실"
            fields["주소이력불확실사유"] = "HISTORY_NOT_OBSERVED"
        applicant = extract_applicant(text)
        if applicant:
            name, birth = applicant
            fields["초본신청인성명"] = name
            fields["초본신청인생년월일"] = birth.isoformat()

    if doc_type is DocType.ADMIN_INFO_CONSENT:
        name_match = _ADMIN_NAME_RE.search(text)
        birth_match = _ADMIN_BIRTH_RE.search(text)
        if name_match:
            fields["성명"] = name_match.group(1)
            box = _locate(page, name_match.group(1), page_index) if page else None
            if box:
                bboxes["성명"] = box
        if birth_match:
            try:
                birth = date(int(birth_match.group(1)), int(birth_match.group(2)), int(birth_match.group(3)))
            except ValueError:
                birth = None
            if birth:
                fields["생년월일"] = birth.isoformat()
                box = _locate(page, birth_match.group(0), page_index) if page else None
                if box:
                    bboxes["생년월일"] = box

    # 취업지원패키지 추가서류. 응시일이 없으면 체크리스트의 `required_fields`
    # 검사에서 부적합으로 떨어진다 — 사업계획서 "(응시일 표기 필수)".
    if doc_type in (DocType.EXAM_CONFIRMATION, DocType.EXAM_TRANSCRIPT):
        exam_date = extract_exam_date(text)
        if exam_date:
            fields["응시일"] = exam_date.isoformat()
            box = _locate(page, f"{exam_date.year}", page_index) if page else None
            if box:
                bboxes["응시일"] = box

    if doc_type is DocType.PAYMENT_RECEIPT:
        amount = extract_payment_amount(text)
        if amount:
            fields["결제금액"] = amount
            box = _locate(page, f"{int(amount):,}", page_index) if page else None
            if box:
                bboxes["결제금액"] = box

    # 서명란 감지: 텍스트 PDF에서는 "(서명 또는 인)" 문구 옆 서명 이미지 유무를
    # 판별할 수 없다. 서명이 필요한 서류(서식5)에서만 의미가 있으므로 None으로 둔다.
    return OcrResult(
        detected_doc_type=doc_type,
        confidence=_confidence(text, doc_type, issue_date),
        image_quality=1.0,  # 텍스트 PDF는 화질 개념이 없다
        issue_date=issue_date,
        fields=fields,
        bboxes=bboxes,
        tier=NAME,
        classification_evidence=type_evidence,
        classification_confidence=0.95 if doc_type is not None else 0.0,
        quality_note=viewing_copy_note(text),
    )


#: Officer-only memo for viewing copies (11-18 S3).
VIEWING_COPY_NOTE = "열람용 문서입니다(VIEWING_COPY). 발급일과 원본 여부를 담당자가 확인합니다."
#: Field set when the printed '열람용' mark is read (11-18); doc_check reviews it as VIEW_ONLY_DOCUMENT.
VIEWING_COPY_FIELD = "열람용표시"


def viewing_copy_note(text: str, current: str = "") -> str:
    """Append the viewing-copy memo when the printed '열람용' mark is present."""
    if "열람용" not in _squeeze(text or "") or VIEWING_COPY_NOTE in current:
        return current
    return f"{current} / {VIEWING_COPY_NOTE}" if current else VIEWING_COPY_NOTE


def mark_viewing_copy(result: OcrResult, text: str) -> OcrResult:
    """Officer memo and the review flag for a printed '열람용' mark (OCR paths)."""
    if "열람용" in _squeeze(text or ""):
        result.fields[VIEWING_COPY_FIELD] = "있음"
    result.quality_note = viewing_copy_note(text, result.quality_note)
    return result


def _read_pdf(path: Path) -> OcrResult | None:
    import fitz  # PyMuPDF. 지연 import — 이미지 파일만 다룰 때는 필요 없다.

    try:
        doc = fitz.open(path)
    except Exception as e:  # noqa: BLE001
        # 예외 문장에는 연 파일의 전체 경로가 들어 있다(저장소 위치·신청번호). 종류 이름만 남긴다.
        return unreadable(f"파일을 열 수 없습니다 ({type(e).__name__}).", tier=NAME)

    with doc:
        if doc.needs_pass:
            # 공고문 미비 사유 ① 파일 암호 미해제.
            return unreadable("PDF에 암호가 걸려 있어 열 수 없습니다.", tier=NAME)

        page_count = doc.page_count
        if page_count == 0:
            return unreadable("페이지가 없는 PDF입니다.", tier=NAME)

        # 첫 쪽 글자층만 읽는다(쪽표기·이력 검사 없음). 여러 쪽 초본은 LocalOcr가 먼저 맡는다: 그림 내용이 있으면 렌더링 OCR,
        # 없으면 모든 쪽 쪽표기 확인(11-27, localocr.raster_content_pages·_with_text_page_markers).
        page = doc[0]
        text = mask_rrn(page.get_text())
        if not _squeeze(text):
            # 텍스트 레이어가 없다 = 스캔 이미지 PDF. OCR은 앞 계층(LocalOcr)이 맡는다 — 여기까지 왔으면 OCR 엔진이 없거나
            # 서식을 찾지 못한 것이다(다음은 상용 스텁뿐).
            return None

        result = read_page_text(text, page, 0)
        result.page_count = page_count
        return result


def _read_image(path: Path) -> OcrResult | None:
    """이미지는 판독하지 않고, 화면 캡처 여부와 화질만 본다.

    화면 캡처는 **확정 판정을 하지 않는다.** 오탐이면 신청자가 억울해지는 항목이라
    담당자 확인 대상(NEEDS_REVIEW)으로만 보낸다.
    """
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        with Image.open(path) as im:
            width, height = im.size
            exif = im.getexif()
    except Exception as e:  # noqa: BLE001
        return unreadable(f"이미지를 열 수 없습니다 ({type(e).__name__}).", tier=NAME)

    # EXIF 0x010F Make / 0x0110 Model — 카메라로 찍었으면 보통 채워져 있다.
    has_camera = bool(exif.get(0x010F) or exif.get(0x0110))
    near_screen = any(
        abs(width - w) <= 8 and abs(height - h) <= 8 for w, h in SCREEN_RESOLUTIONS
    )
    screen_capture = near_screen and not has_camera

    # 화질은 해상도로 근사한다. A4를 200dpi로 스캔하면 짧은 변이 1600px 안팎이다.
    short_side = min(width, height)
    if short_side >= 1400:
        quality = 0.9
    elif short_side >= 1000:
        quality = 0.75
    elif short_side >= 700:
        quality = 0.55
    else:
        quality = 0.35

    return OcrResult(
        detected_doc_type=None,
        confidence=0.0,  # 판독하지 못했다 → 엔진이 NEEDS_REVIEW로 넘긴다
        image_quality=quality,
        is_screen_capture=screen_capture,
        fields={
            "해상도": f"{width}x{height}",
            "촬영정보": "있음" if has_camera else "없음",
        },
        tier=NAME,
    )


class PdfTextOcr:
    """PDF는 텍스트 레이어로 읽고, 이미지는 화면 캡처 판별만 한다."""

    name = NAME

    def read(self, file_path: str, expected: DocType | None) -> OcrResult | None:
        del expected  # Tier2는 기대값을 보지 않고 있는 그대로 읽는다
        path = Path(file_path)
        if not path.exists():
            return unreadable("파일이 존재하지 않습니다.", tier=NAME)
        if path.suffix.lower() == ".pdf":
            return _read_pdf(path)
        if path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            return _read_image(path)
        return None


def split_pdf_pages(file_path: str, out_dir: Path, stem: str) -> list[tuple[int, Path, OcrResult]]:
    """병합 PDF를 페이지 단위로 쪼개고 각 페이지를 판독한다 (R3.5).

    공고문은 "1개의 파일로 압축하여 올려야 함"을 요구한다. 신청자가 기존 방식대로
    합쳐 올린 경우에도 슬롯별로 자동 배정되게 하려면 페이지 단위로 나눠야 한다.

    운영 호출자 없음: 유일한 호출자 api/documents._upload_merged는 연결되어 있지 않다(자동·병합 업로드는 400). 각 쪽을 글자층
    판독(read_page_text)으로만 읽어 OCR·쪽표기 확인·스캔 안전장치·글자층 화면 일치·판독 격리·작업량 한도를
    모두 거치지 않는다. 다시 연결하지 말고, 필요하면 read_document 경로로 새로 만든다(capstone handoff/09 '코드 정리 후보').

    반환: [(페이지 번호, 쪼갠 파일 경로, 판독 결과), ...]
    """
    import fitz

    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[tuple[int, Path, OcrResult]] = []

    with fitz.open(file_path) as doc:
        if doc.needs_pass:
            return results
        for i in range(doc.page_count):
            page = doc[i]
            result = read_page_text(mask_rrn(page.get_text()), page, i)
            result.page_count = 1

            single = fitz.open()
            single.insert_pdf(doc, from_page=i, to_page=i)
            target = out_dir / f"{stem}_p{i + 1}.pdf"
            single.save(target)
            single.close()

            results.append((i, target, result))

    return results
