"""Cross-check a fresh PDF read against OCR of every composited page.

Only the local reader may produce this evidence. No paths, text, images or
identity values are written to the provenance marker. On disagreement we keep
the original read and its existing review/failure policies.
"""
import json
import re
from dataclasses import replace
from pathlib import Path

from engine.config import OCR_CONFIDENCE_THRESHOLD as MIN_CONFIDENCE
from engine_v2.pipeline.preprocess import PageSource
from engine_v2.pipeline.text_layer_trust import RENDER_MATCH
from ..rules.doc_types import DocType
from .base import OcrResult
from . import localocr

_FORMS = {
    DocType.NHIS_QUALIFICATION, DocType.NHIS_ACQUISITION_LOSS, DocType.NHIS_PAYMENT,
    DocType.INSURANCE_4, DocType.BIZ_REG_PROOF, DocType.DAILY_WORK_RECORD,
}
_JOB = {DocType.EXAM_CONFIRMATION, DocType.EXAM_TRANSCRIPT, DocType.INTERVIEW_CONFIRMATION}


def _values(value):
    """Compare facts, retaining list order and excluding source scores only."""
    if isinstance(value, dict):
        return {k: _values(v) for k, v in value.items()
                if k not in ("confidence", "bbox") and not k.endswith(("_confidence", "신뢰도"))}
    if isinstance(value, list):
        return [_values(v) for v in value]
    if isinstance(value, str):
        return "".join(value.split())
    return value


def _facts(fields):
    facts = {}
    for key, value in fields.items():
        if key == "근로근거신뢰도":
            continue  # Use the actual rendered score for subsequent work checks.
        if isinstance(value, str) and value.startswith(("{", "[")):
            value = json.loads(value)
        facts[key] = _values(value)
    return facts


def _complete(result, *, allow_header_date=False):
    return (result and MIN_CONFIDENCE <= result.confidence <= 1
            and not result.is_encrypted and not result.is_screen_capture
            and not result.fallback_reason and not result.fields.get("판독검증실패")
            and not result.fields.get("열람용표시") and (result.issue_date is not None or allow_header_date))


_RESIDENT_KEYS = ("applicant_name", "applicant_birth_date", "name", "birth_date", "issue_date")


class _ResidentReview(Exception):
    """Officer-only explanation. Use fixed labels and physical page numbers only."""

    def __init__(self, item, page=None):
        where = f"{page}쪽의 " if page is not None else ""
        self.note = f"초본 대조 중 {where}{item} 확인하지 못했습니다. 원본을 확인해 주세요."


def _resident_read(ra, pages):
    """Treat pagination as optional only when there is no numbering at all."""
    ex = ra.extract(pages)
    n = len(pages)
    if ex.sheet_markers or not n or len(ex.page_markers) != n:
        raise _ResidentReview("전체 쪽 구성을")
    if any(ex.page_markers):
        for index, marker in enumerate(ex.page_markers, 1):
            if marker != (index, n):
                raise _ResidentReview("쪽번호와 전체 쪽 수를", index)
        if ex.page_marker_confidence < MIN_CONFIDENCE:
            raise _ResidentReview("쪽번호를 선명하게")
        return ex
    # An unreadable fragment is not evidence that pagination is optional.
    for page, read in pages:
        width, height = page.pixel_size
        if any(w.bbox_px[1] < height * ra.HEADER_MAX_Y / 100 and w.bbox_px[0] > width * .5
               and ("/" in w.text or "／" in w.text) for w in read.words):
            raise _ResidentReview("쪽번호를", page.page + 1)
    if ex.history_end != "BLANK_MARKER" or ex.history_end_page != n:
        raise _ResidentReview("주소이력 끝 표시를", n)
    # No page-count assertion was made. Retain all other validation results.
    return replace(ex, validations=[v for v in ex.validations if v.name != "pages_complete"])


def _check_resident(ex, text, issue_date):
    from engine_v2.schemas.models import DocType as Type

    if ex.detected_type != Type.RESIDENT_ABSTRACT or ex.type_confidence < MIN_CONFIDENCE:
        raise _ResidentReview("서류 종류를")
    if ex.history_numbers != "CONTIGUOUS" or len(ex.history) < 2:
        raise _ResidentReview("주소이력 순번이 연속되는지")
    if ex.history_end not in ("BLANK_MARKER", "NEXT_SECTION"):
        raise _ResidentReview("주소이력 끝 표시를")
    f = ex.fields
    failed = {v.name for v in ex.validations if not v.passed}
    if ("issue_date" not in f or f["issue_date"].confidence < MIN_CONFIDENCE
            or f["issue_date"].value != issue_date or "issue_date_consistent" in failed):
        raise _ResidentReview("발급일을")
    if (any(key not in f or f[key].confidence < MIN_CONFIDENCE for key in _RESIDENT_KEYS)
            or not (f["name"].value == f["applicant_name"].value == text.fields.get("초본신청인성명"))
            or f["birth_date"].value != f["applicant_birth_date"].value
            or f["birth_date"].value.isoformat() != text.fields.get("초본신청인생년월일")
            or failed & {"birth_consistent", "name_consistent"}):
        raise _ResidentReview("신청인과 본인의 성명·생년월일을")
    if "doc_no_consistent" in failed:
        raise _ResidentReview("각 쪽의 문서확인번호가 일치하는지")
    if failed:
        raise _ResidentReview("서류의 필수 항목을")


def _resident(text, path, pages):
    from engine_v2.extractors import resident_abstract as ra
    from engine_v2.schemas.models import DocType as Type
    from .pdftext import classify_pages_with_evidence, has_address_history

    layers = localocr._text_layer_pages(path)
    original = _resident_read(ra, layers)
    if len(layers) != text.page_count:
        raise _ResidentReview("전체 쪽 수를")
    issue_date = text.issue_date
    if issue_date is None:
        # PdfText accepts only labeled dates. A standard top-right date can
        # qualify if independently extracted on both sides. Never substitute
        # a header for a malformed explicit issue label.
        if "issue_date" not in original.fields or any(
                label in "".join(read.text.split()) for _, read in layers
                for label in ("발급일", "발행일", "발급년월일", "교부일자")):
            raise _ResidentReview("발급일을")
        issue_date = original.fields["issue_date"].value
    _check_resident(original, text, issue_date)
    if pages is None:
        pages = localocr.rendered_ocr_pages(path, "own")
    if not _all_pages_read(text, pages) or classify_pages_with_evidence(pages)[0] != DocType.RESIDENT_ABSTRACT:
        raise _ResidentReview("모든 쪽의 화면 판독 결과를")
    _reread_resident_cells(path, layers, pages, ra)
    visible = _resident_read(ra, pages)
    if original.page_markers != visible.page_markers:
        raise _ResidentReview("쪽번호와 전체 쪽 수를")
    _check_resident(visible, text, issue_date)
    for pg, read in pages:
        if has_address_history(read.text) is False:
            raise _ResidentReview("주소변동 내역을", pg.page + 1)
    if original.history_end != visible.history_end or original.history_end_page != visible.history_end_page:
        raise _ResidentReview("주소이력 끝 표시를")
    original_rows = original.fields["address_history"].value
    visible_rows = visible.fields["address_history"].value
    if len(original_rows) != len(visible_rows):
        raise _ResidentReview("주소이력 건수를")
    for index, row in enumerate(visible_rows):
        if _values(row) != _values(original_rows[index]):
            raise _ResidentReview("주소이력과 변동 내역이 일치하는지", visible.history[index].page + 1)
    for row in visible.history:
        for word in row.words:
            if word.conf < MIN_CONFIDENCE:
                item = "주소이력 날짜를" if ra._history_date(word.text) else "주소이력의 내용을"
                raise _ResidentReview(item, word.page + 1)
    if localocr._identity_source_confidence(visible, pages, only_keys=_RESIDENT_KEYS) < MIN_CONFIDENCE:
        raise _ResidentReview("성명·생년월일·발급일을 선명하게")
    # Use the complete structural read, never the first-page-only address hint.
    result = localocr._from_resident(original, layers, ra, Type, DocType.RESIDENT_ABSTRACT)
    scan = localocr._from_resident(visible, pages, ra, Type, DocType.RESIDENT_ABSTRACT)
    if (scan.fields.get("주소이력불확실사유") != "SCAN_UNVERIFIED"
            or not _complete(scan) or not _complete(result) or result.fields.get("주소이력불확실사유")
            or text.fields.get("주소변동내역") == "미포함"
            or (text.fields.get("전입일") and text.fields["전입일"] != result.fields.get("전입일"))):
        raise _ResidentReview("주소이력과 전입일을")
    if not any(original.page_markers):
        # Match the unnumbered PdfText contract after both reads confirmed it.
        result.fields.pop("쪽표기자료", None)
    return result


def _read_clip(page, clip):
    import numpy as np
    import pymupdf
    from engine_v2.pipeline.ocr import own

    dpi = localocr.RENDER_RETRY_DPI
    if clip.is_empty or clip.get_area() * (dpi / 72) ** 2 > 250_000:
        return "", 0.
    pix = page.get_pixmap(clip=clip, dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    if not pix.width or not pix.height:
        return "", 0.
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    _, rec, chars = own.sessions()
    return own.recognize_line(image[:, :, ::-1], rec, chars)


def _reread_resident_cells(path, layers, pages, ra):
    """Use per-page positions only. Never replace a conflicting valid reading."""
    import pymupdf
    from engine_v2.pipeline.layout import group_lines, normalize

    scale = localocr.RENDER_RETRY_DPI / 72
    remaining = 48
    with pymupdf.open(path) as doc:
        for (pg, layer), (_, read) in zip(layers, pages):
            page = doc[pg.page]
            if page.rotation:
                continue
            lines = group_lines(normalize(layer.words, pg.page, pg.pixel_size))
            header = ra._parse_header(lines)
            box = ra._bbox(header["birth_words"], {pg.page: pg})
            if box:
                _reread_birth_cell(page, read, box)
            width, height = pg.pixel_size
            for src in layer.words:
                x, y = src.bbox_px[0] * 100 / width, src.bbox_px[1] * 100 / height
                marker = x > 70 and y < ra.HEADER_MAX_Y and ra.PAGE_NO.fullmatch(src.text)
                ordinal = x < ra.COL_NO_MAX_X and re.fullmatch(r"[0-9]{2,3}", src.text)
                date = ra.COL_OCCUR_X[0] <= x < ra.COL_REPORT_X[1] and ra._history_date(src.text)
                if not (marker or ordinal or date):
                    continue
                bounds = pymupdf.Rect(src.bbox_px)
                candidates = [w for w in read.words if bounds.intersects(pymupdf.Rect(w.bbox_px))]
                if len(candidates) != 1:
                    continue
                word = candidates[0]
                value = "".join(word.text.split())
                if marker:
                    if ra.PAGE_NO.fullmatch(value) and (word.confidence >= MIN_CONFIDENCE or value != src.text):
                        continue
                    if not re.fullmatch(r"[0-9 /]+", word.text):
                        continue
                elif ordinal:
                    if word.text.strip() == value or value != src.text:
                        continue
                elif word.confidence >= MIN_CONFIDENCE or ra._history_date(value) != date:
                    continue
                if remaining <= 0:
                    return
                remaining -= 1
                clip = bounds * (1 / scale) + (-2, -2, 2, 2)
                fresh, score = _read_clip(page, clip)
                if not MIN_CONFIDENCE <= score <= 1:
                    continue
                # Only retry a weak or malformed cell. No number inferred from order.
                if "".join(fresh.split()) == src.text:
                    word.text = "".join(fresh.split())
                    word.confidence = score


def _reread_birth_cell(page, read, box):
    """Read a truncated birth cell once. Retain only the masked OCR value.

    A six-digit prefix cannot establish the century. Use the text-layer box
    only to locate the cell. Never infer a century from the applicant.
    """
    import pymupdf

    clip = pymupdf.Rect(box.x0, box.y0, box.x1, box.y1)
    bounds = clip * (localocr.RENDER_RETRY_DPI / 72)
    words = [w for w in read.words if bounds.intersects(pymupdf.Rect(w.bbox_px))]
    if len(words) != 1:
        return
    word = words[0]
    prefix = "".join(word.text.split())
    if not re.fullmatch(r"[0-9]{6}", prefix) or word.confidence < MIN_CONFIDENCE:
        return
    value, score = _read_clip(page, clip)
    number = re.fullmatch(r"([0-9]{6})-([0-9])[0-9*]{6}", "".join(value.split()))
    if number and number[1] == prefix and MIN_CONFIDENCE <= score <= 1:
        word.text = f"{prefix}-{number[2]}******"
        word.confidence = min(score, word.confidence)
        word.bbox_px = tuple(bounds)


def _reread_cells(path, pages, kind):
    """Retry small payment cells and issuer labels merged with a stamp.

    Coordinates only locate the crop. Never copy a value from the PDF into OCR.
    Restrict retries to one-page forms and a fixed number of small regions.
    """
    if len(pages) != 1 or kind not in (DocType.NHIS_PAYMENT, DocType.BIZ_REG_PROOF):
        return
    import pymupdf

    payment = kind == DocType.NHIS_PAYMENT
    label = "국민건강보험공단" if payment else "세무서장"
    dpi = localocr.RENDER_RETRY_DPI
    scale = pymupdf.Matrix(dpi / 72, dpi / 72)
    with pymupdf.open(path) as doc:
        page = doc[0]
        if page.rotation:
            return
        boxes = page.search_for(label)
        remaining = 64
        for word in pages[0][1].words:
            text = "".join(word.text.split())
            bounds = pymupdf.Rect(tuple(map(round, word.bbox_px)))
            if bounds.is_empty:
                continue
            issuer = (("국민건강" in text if payment else "세무서" in text)
                      and not any(ch.isdigit() for ch in text))
            if issuer and len(boxes) == 1:
                clip = boxes[0]
                if (clip * scale & bounds).get_area() < .8 * (clip * scale).get_area():
                    continue
            elif payment and (text.startswith("보수") or len(text) == 1 and word.confidence < MIN_CONFIDENCE):
                clip = bounds / scale
            else:
                continue
            if remaining <= 0:
                return
            remaining -= 1
            value, score = _read_clip(page, clip)
            if not max(MIN_CONFIDENCE, word.confidence) <= score <= 1 or not value.strip():
                continue
            if issuer:
                if value != label:
                    continue
                word.bbox_px = tuple(clip * scale)
            elif not (value == "보수외" and text.startswith("보수") or
                      len(text) == 1 and len(value) == 1 and value.isdecimal()):
                continue
            word.text, word.confidence = value, score


def _all_pages_read(text, pages):
    return (len(pages) == text.page_count and
            all(p.page == i and p.source == PageSource.RENDER and not r.error and r.engine == "own" and r.words
                for i, (p, r) in enumerate(pages)))


def _match_form(text, path):
    pages = localocr.rendered_ocr_pages(path, "own")
    if not _all_pages_read(text, pages):
        return None
    _reread_cells(path, pages, text.detected_doc_type)
    result = localocr.LocalOcr()._from_ocr_pages(pages, [p for p, _ in pages], path, "own", retry=False)
    if (not _complete(result) or result.detected_doc_type != text.detected_doc_type
            or result.issue_date != text.issue_date or result.page_count != text.page_count
            or not result.fields.get("성명")
            or (text.detected_doc_type in _FORMS and result.fields.get("양식판독상태") != "완전")
            or _facts(text.fields) != _facts(result.fields)):
        return None
    return result


def corroborate(text: OcrResult, file_path: str, *, rendered=None) -> OcrResult:
    """A check failure cannot erase an existing finding or fall through to PASS."""
    from engine_v2.pipeline.limits import MAX_OCR_PAGES
    path = Path(file_path)
    if (text.engine != "pdftext" or not 1 <= text.page_count <= MAX_OCR_PAGES
            or path.suffix.lower() != ".pdf" or not path.is_file()
            or not _complete(text, allow_header_date=text.detected_doc_type == DocType.RESIDENT_ABSTRACT)
            or text.detected_doc_type not in _FORMS | _JOB | {DocType.RESIDENT_ABSTRACT}):
        return text
    try:
        if localocr.engine_decision()[0] != "own":
            return text
        if any(kinds & {"ignore-text", localocr._CLIPPED_TEXT} or "fill-text" not in kinds
               for kinds in localocr._page_draw_kinds(path)):
            return text
        if text.detected_doc_type == DocType.RESIDENT_ABSTRACT:
            result = _resident(text, path, rendered)
        else:
            result = _match_form(text, path)
        if result is not None:
            result.engine = "own"
            result.confidence = min(text.confidence, result.confidence)
            result.image_quality = min(text.image_quality, result.image_quality)
            result.fallback_reason = RENDER_MATCH
            return result
    except _ResidentReview as review:
        text.quality_note = " ".join(filter(None, (text.quality_note, review.note)))
    except Exception:  # Model, rendering, resource limits or malformed evidence.
        return text
    return text
