"""Cross-check a fresh PDF read against OCR of every composited page.

Only the local reader may produce this evidence. No paths, text, images or
identity values are written to the provenance marker. On disagreement we keep
the original read and its existing review/failure policies.
"""
import json
import re
from dataclasses import dataclass, replace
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


def _complete(result, *, allow_header_date=False, viewing=False):
    return (result and MIN_CONFIDENCE <= result.confidence <= 1
            and not result.is_encrypted and not result.is_screen_capture
            and not result.fallback_reason and not result.fields.get("판독검증실패")
            and (viewing or not result.fields.get("열람용표시")) and (result.issue_date is not None or allow_header_date))


_RESIDENT_KEYS = ("applicant_name", "applicant_birth_date", "name", "birth_date", "issue_date")


class _ResidentReview(Exception):
    """Officer-only explanation. Use fixed labels and physical page numbers only."""

    def __init__(self, item, page=None):
        where = f"{page}쪽의 " if page is not None else ""
        self.note = f"초본 대조 중 {where}{item} 확인하지 못했습니다. 원본을 확인해 주세요."


def _resident_read(ra, pages, *, corroborating_scan=False):
    """Treat pagination as optional only when there is no numbering at all."""
    ex = ra.extract(pages, corroborating_scan=corroborating_scan)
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


def masked_print(path):
    """Only unrotated A4 pages with a full background and image masks."""
    import pymupdf

    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 6:
                return False
            bodies = set()
            for page in doc:
                if (page.rotation or page.first_annot or page.first_widget or page.cropbox != page.mediabox
                        or not 590 <= page.rect.width <= 600 or not 837 <= page.rect.height <= 847):
                    return False
                ops = page.get_bboxlog()
                images = page.get_images()
                if (not 2 <= len(ops) <= 32 or len(images) != len(ops)
                        or ops[0][0] != "fill-image" or images[0][4] != 8
                        or max(abs(x - y) for x, y in zip(ops[0][1], page.rect)) > 1
                        or any(k != "fill-imgmask" for k, _ in ops[1:])
                        or any(im[4] != 1 or im[5] for im in images[1:])):
                    return False
                # Check actual resolution and placement before trusting the render.
                info = page.get_image_info()
                if (len(info) != len(ops) or info[0]["bpc"] != 8
                        or any(im["bpc"] != 1 for im in info[1:])):
                    return False
                large = [im for im in info[1:] if pymupdf.Rect(im["bbox"]).get_area() > .65 * page.rect.get_area()]
                if len(large) != 1:
                    return False
                for im, dpi in ((info[0], 150), (large[0], 300)):
                    box = pymupdf.Rect(im["bbox"])
                    if (abs(im["width"] - box.width * dpi / 72) > 1
                            or abs(im["height"] - box.height * dpi / 72) > 1):
                        return False
                size = large[0]["width"], large[0]["height"]
                refs = [im[0] for im in images[1:] if im[2:4] == size]
                if len(refs) != 1 or refs[0] in bodies:
                    return False
                bodies.add(refs[0])
            return True
    except Exception:
        return False


def _print_scan(path, pages):
    """A4 print scans only. Reject mixed content, reused bodies and overlays in the table."""
    import pymupdf
    from engine_v2.pipeline.preprocess import AuxRole

    if not 1 <= len(pages) <= 6 or len({p.image_xref for p, _ in pages}) != len(pages):
        return False
    # Some issuers also print at 130 dpi. Require one consistent profile,
    # and still compare the entire visible page against the embedded body.
    if not any(all(abs((image.dpi or 0) - nominal) <= 5 for image, _ in pages)
               for nominal in (130, 250)):
        return False
    with pymupdf.open(path) as doc:
        if len(doc) != len(pages):
            return False
        for index, (image, read) in enumerate(pages):
            page = doc[index]
            width, height = page.rect.width, page.rect.height
            if (image.source != PageSource.EMBEDDED or read.engine != "own" or read.error
                    or image.page != index or not image.image_xref
                    or not 590 <= width <= 600 or not 837 <= height <= 847
                    or page.rotation or page.cropbox != page.mediabox or page.first_annot
                    or len(image.aux) not in (2, 3)
                    or sorted(a.role.value for a in image.aux) != sorted(
                        [AuxRole.FOOTER_STRIP.value] + [AuxRole.CORNER_MARK.value] * (len(image.aux) - 1))):
                return False
            # Some issuers draw the upper-right verification mark over a
            # small vector background. Reject any vector outside that mark.
            if any(kind != "fill-image" and not (
                    kind == "fill-path" and x >= width * .82 and y >= 0 and
                    right <= width and bottom <= height * .10)
                   for kind, (x, y, right, bottom) in page.get_bboxlog()):
                return False
            pictures = page.get_image_info(xrefs=True)
            if len(pictures) != 1 + len(image.aux):
                return False
            for picture in pictures:
                x, y, right, bottom = picture["bbox"]
                if picture["xref"] == image.image_xref:
                    if max(abs(x), abs(y), abs(width-right), abs(height-bottom)) > 1:
                        return False
                elif not (y >= height * .87 or (x >= width * .82 and bottom <= height * .12)):
                    return False
    return True


def _masked_note_cells(path, pages, ra):
    import pymupdf

    try:
        with pymupdf.open(path) as doc:
            return _note_cells(doc, pages, ra)
    except Exception:
        return pages  # Preserve the incomplete first read if the crop fails.


def _note_cells(doc, pages, ra):
    """Confirm a missing opening bracket in a numbered, otherwise undated notice."""
    import pymupdf
    from engine_v2.extractors import nhis_common
    from engine_v2.pipeline.layout import squash

    verified = []
    remaining = 8
    for image, read in pages:
        lines = nhis_common.page_lines(image, read)
        bounds = ra._table_bounds(lines)
        changes = {}
        for line in lines:
            if (not bounds or not bounds[0] <= line[0].cy < bounds[1] or len(line) != 2
                    or line[0].x0 >= ra.COL_NO_MAX_X or not ra.ordinal_text(line[0]).isdigit()
                    or not ra.COL_NO_MAX_X <= line[1].x0 < ra.COL_ADDR_MAX_X
                    or line[1].x1 >= ra.COL_REPORT_X[0] or remaining <= 0):
                continue
            word = line[1]
            text = squash(word.text)
            if not re.fullmatch(r"[^\[\]]+\]", text):
                continue
            remaining -= 1
            clip = pymupdf.Rect(word.px) / (image.dpi / 72) + (-2, -2, 2, 2)
            fresh, score = _read_clip(doc[image.page], clip)
            if MIN_CONFIDENCE <= score <= 1 and squash(fresh) == "[" + text:
                changes[word.px] = dict(text=fresh, confidence=score)
        words = [replace(w, **changes[w.bbox_px]) if w.bbox_px in changes else w for w in read.words]
        verified.append((image, replace(read, words=words)))
    return verified


def _section_breaks(path, original, visible):
    """Cross-check a misread military section heading before ending an address table."""
    import pymupdf
    from engine_v2.extractors import nhis_common
    from engine_v2.pipeline.layout import squash

    checked = list(visible)
    for (image, read), (full, other) in zip(original, visible):
        lines = nhis_common.page_lines(image, read)
        headers = [line[0] for line in lines if 40 <= line[0].cy < 77.5 and line[0].x0 < 12
                   and squash(line[0].text) == "병역" and line[0].conf >= MIN_CONFIDENCE]
        if len(headers) != 1:
            continue
        header = headers[0]
        target = nhis_common.page_lines(full, other)
        hits = [line[0] for line in target if abs(line[0].cy - header.cy) < .7
                and abs(line[0].x0 - header.x0) < 1 and re.fullmatch("[가-힣]{2}", squash(line[0].text))]
        if len(hits) != 1 or hits[0].text == "병역":
            continue
        with pymupdf.open(path) as doc:
            clip = pymupdf.Rect(header.px) / (image.dpi / 72)
            for padding in (0, 1, 2):
                label, score = _read_clip(doc[image.page], clip + (-padding, -padding, padding, padding))
                if squash(label) == "병역" and score >= MIN_CONFIDENCE:
                    words = [replace(w, text=label, confidence=score) if w.bbox_px == hits[0].px else w
                             for w in other.words]
                    checked[image.page] = (full, replace(other, words=words))
                    break
    return checked


def _scan_facts(ra, pages, first, *, masked=False, defer_identity=False):
    from engine_v2.pipeline.layout import group_lines, line_text, normalize, squash

    ex = _resident_read(ra, pages, corroborating_scan=True)
    _check_resident(ex, first, first.issue_date)
    if masked:
        # The applicant line may start with unrelated watermark characters.
        # Only narrow the source box if the labelled suffix alone yields both values.
        image, read = pages[0]
        lines = group_lines(normalize(read.words, image.page, image.pixel_size))
        suffixes = [line[i:] for line in lines for i, w in enumerate(line)
                    if squash(w.text).startswith("신청인")]
        if len(suffixes) == 1:
            pair = ra._parse_applicant(suffixes)
            if (pair["name"] == ex.fields["applicant_name"].value and
                    pair["birth"] == ex.fields["applicant_birth_date"].value):
                for key in _RESIDENT_KEYS[:2]:
                    ex.fields[key].bbox = ra._bbox(pair["words"], {image.page: image})
    # The full render verifies both identities. The embedded body must
    # independently confirm the subject and date and agree on the applicant.
    keys = _RESIDENT_KEYS if pages[0][0].source == PageSource.RENDER else ("name", "birth_date", "issue_date")
    if (not all(ex.page_markers) or ex.history_end != "BLANK_MARKER"
            or ex.history_end_page != len(pages) or ex.history_table_issues or ex.history_empty_page
            or {e.page for e in ex.history} != set(range(len(pages)))
            or any(not e.effective or not e.no for e in ex.history)):
        raise _ResidentReview("주소이력 순번과 날짜를")
    if not all(e.sido for e in ex.history):
        raise _ResidentReview("주소이력의 시도를")
    if localocr._number_column_ordinals(pages, ra) != set(range(1, ex.history[-1].no + 1)):
        raise _ResidentReview("주소이력 번호 칸의 순번을")
    if not defer_identity and localocr._identity_source_confidence(ex, pages, only_keys=keys) < MIN_CONFIDENCE:
        raise _ResidentReview("신청인·본인·발급일 칸의 글자를 선명하게")
    numbers = []
    for page, read in pages:
        lines = group_lines(normalize(read.words, page.page, page.pixel_size))
        numbers.append(ra._parse_header(lines)["doc_no"])
    # The last row must be followed immediately by a standalone terminal line.
    # A surviving marker across a missing row is insufficient evidence.
    last = ex.history[-1]
    ends = [line for line in lines if ra._HISTORY_END_MARKER.fullmatch(squash(line_text(line)))]
    if (len(ends) != 1 or min(w.conf for w in ends[0] if re.search("[가-힣]", w.text)) < MIN_CONFIDENCE
            or not 0 < ends[0][0].cy - max(w.cy for w in last.words if w.x0 < ra.COL_REPORT_X[1]) < 3.5):
        raise _ResidentReview("마지막 주소이력과 끝 표시를")
    history = _values(ex.fields["address_history"].value)
    for row in history:
        # Ignore a stray typographic quote only. Preserve separators in
        # building numbers, street names and apartment numbers.
        row["address"] = row["address"].replace("’", "")
    return ex, (numbers, [e.page for e in ex.history], history)


def _ink_line(page, box):
    """Read one entire address cell using the same crop on both representations."""
    import cv2
    import numpy as np
    import pymupdf
    from engine_v2.pipeline.ocr import own

    if box.is_empty or box.get_area() > 250_000:
        return ""
    dpi = localocr.RENDER_RETRY_DPI
    pix = page.get_pixmap(dpi=dpi, clip=box / (dpi / 72), colorspace=pymupdf.csGRAY)
    gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    _, rec, chars = own.sessions()
    text, score = own.recognize_line(cv2.cvtColor(ink, cv2.COLOR_GRAY2BGR), rec, chars)
    return _values(text) if MIN_CONFIDENCE <= score <= 1 else ""


def _address_agrees(ra, original, body, left, right, full_pdf, body_pdf):
    """Never reconcile a different number, province, separator or missing cell."""
    if {**left, "address": ""} != {**right, "address": ""}:
        return False
    a, b = left["address"], right["address"]
    if a == b:
        return True

    def cells(row):
        return [w for w in row.words if ra.COL_NO_MAX_X <= w.x0 < ra.COL_ADDR_MAX_X]

    one, two = cells(original), cells(body)
    if len(one) != len(two) or not one:
        return False
    if any(_values("".join(w.text for w in ws)) != value for ws, value in ((one, a), (two, b))):
        return False
    changed = [i for i, (x, y) in enumerate(zip(one, two)) if _values(x.text) != _values(y.text)]
    if len(changed) != 1:
        return False
    index = changed[0]
    x, y = one[index], two[index]
    if (not all(MIN_CONFIDENCE <= w.conf <= 1 for w in (x, y)) or x.page != y.page
            or max(abs(i - j) for i, j in zip(x.px, y.px)) > 16):
        return False
    # Keep line breaks significant. A terminal full stop may be absent on
    # the mask. Never drop a separator inside a line or join digit groups.
    tx, ty = _values(x.text), _values(y.text)
    if tx == ty + "." and ty[-1:].isalnum():
        return index == len(one) - 1 or all(
            words[index + 1].px[1] > words[index].px[3] and
            words[index + 1].page == words[index].page for words in (one, two))
    if len(tx) != len(ty):
        return False
    diff = [(i, j) for i, j in zip(tx, ty) if i != j]
    if len(diff) != 1 or not re.fullmatch("[가-힣]{2}", "".join(diff[0])):
        return False

    import pymupdf

    box = pymupdf.Rect(x.px) | pymupdf.Rect(y.px)
    return (_ink_line(full_pdf[x.page], box) == _values(x.text)
            and _ink_line(body_pdf[y.page], box) == _values(x.text))


def _masked_comparison(path, ra, pages, first, original, facts):
    """Render the 1-bit print masks independently in memory. Never save the PDF."""
    import pymupdf
    from engine_v2.pipeline.limits import release_page_cache
    from engine_v2.pipeline.ocr import run_ocr
    from engine_v2.pipeline.preprocess import encode_png

    with pymupdf.open(path) as body, pymupdf.open(path) as full:
        visible = []
        for image, _ in pages:
            page = body[image.page]
            page.delete_image(page.get_images()[0][0])
            pix = page.get_pixmap(dpi=localocr.RENDER_RETRY_DPI, colorspace=pymupdf.csRGB)
            if image.pixel_size != (pix.width, pix.height):
                raise _ResidentReview("인쇄 본문 크기를")
            png = encode_png(pix)
            del pix
            release_page_cache()
            visible.append((image, run_ocr("own", png, image.pixel_size)))
        if not _all_pages_read(first, visible):
            raise _ResidentReview("각 쪽의 인쇄 본문을")
        other, comparison = _scan_facts(ra, _note_cells(body, visible, ra), first, masked=True)
        if (facts[:2] != comparison[:2] or len(facts[2]) != len(comparison[2])
                or sum(a != b for a, b in zip(facts[2], comparison[2])) > 8):
            raise _ResidentReview("문서번호와 쪽별 이력 구성을")
        for x, y, left, right in zip(original.history, other.history, facts[2], comparison[2]):
            if not _address_agrees(ra, x, y, left, right, full, body):
                raise _ResidentReview("주소 이력의 글자와 숫자가 일치하는지", x.page + 1)
        return other


def _historical_typo(left, right):
    """Only a single Hangul substitution in an address or a note may go to pixel comparison."""
    def lines(row):
        return [row["address"], *row["notes"]]

    if {**left, "address": "", "notes": []} != {**right, "address": "", "notes": []}:
        return False
    a, b = lines(left), lines(right)
    if len(a) != len(b) or any(len(x) != len(y) for x, y in zip(a, b)):
        return False
    diff = [i + j for x, y in zip(a, b) for i, j in zip(x, y) if i != j]
    return len(diff) == 1 and bool(re.fullmatch("[가-힣]{2}", diff[0]))


def _same_print_history(path, pages, original, other, facts, comparison):
    """At native resolution, require identical RGB pixels across the entire affected rows.

    Peripheral print marks can change OCR segmentation even with identical table pixels.
    _print_scan and both independent _scan_facts checks must already have passed.
    """
    import pymupdf

    rows, seen = facts[2], comparison[2]
    if (facts[:2] != comparison[:2] or not rows or len(rows) != len(seen)
            or rows[-1]["address"] != seen[-1]["address"] or not all(125 <= image.dpi <= 135 for image, _ in pages)):
        return False
    if len(rows) != len(original.history) or len(rows) != len(other.history):
        return False
    for left, right in zip(rows, seen):
        if left != right and not _historical_typo(left, right):
            return False
    # Notes can precede the row they annotate or cross a page boundary.
    # Compare the full table on every page, outside only the print marks.
    with pymupdf.open(path) as doc:
        for index, (image, _) in enumerate(pages):
            w, h = image.pixel_size
            top, bottom = int(h * .12) + 1, int(h * .87)
            for ex in (original, other):
                for row in ex.history:
                    if row.page == index and (not row.words or any(
                            w.page != index or not top <= w.px[1] < w.px[3] <= bottom
                            for w in row.words)):
                        return False
            page = doc[index]
            body = pymupdf.Pixmap(doc, image.image_xref)
            if body.alpha or (body.width, body.height) != (w, h):
                return False
            if body.colorspace.name != "DeviceRGB":
                body = pymupdf.Pixmap(pymupdf.csRGB, body)
            full = page.get_pixmap(matrix=pymupdf.Matrix(w / page.rect.width, h / page.rect.height))
            if (full.width, full.height, full.n) != (w, h, 3):
                return False
            band = slice(top * w * 3, bottom * w * 3)
            if body.samples_mv[band] != full.samples_mv[band]:
                return False
    return True


def _ordinal_ink(path, pages, row, ra):
    """Only corroborate an already agreed ordinal in a single isolated number box."""
    import pymupdf

    tokens = [w for w in row.words if w.x0 < ra.COL_NO_MAX_X]
    if len(tokens) != 1 or not row.no or tokens[0].page != row.page:
        return False
    w = tokens[0]
    image = pages[row.page][0]
    if (image.source != PageSource.EMBEDDED or not 245 <= (image.dpi or 0) <= 255
            or w.x1 > ra.COL_NO_MAX_X or ra.ordinal_text(w) != str(row.no)):
        return False
    with pymupdf.open(path) as doc:
        page = doc[row.page]
        clip = pymupdf.Rect(w.px) / (image.dpi / 72)
        if clip.is_empty or clip.get_area() > 500 or not page.rect.contains(clip + (-1, -1, 1, 1)):
            return False
        for box in (clip, clip + (-1, -1, 1, 1)):
            text, score = _read_clip(page, box)
            if text.strip() != str(row.no) or not MIN_CONFIDENCE <= score <= 1:
                return False
    return True


def corroborate_scan(first, path, pages, *, masked=False):
    """Compare embedded page bodies with a fresh render including the print marks."""
    date_check = (first.fields.get("판독검증실패") == "occurred_before_reported"
                  and first.issue_date is not None and not first.is_screen_capture and not first.is_encrypted
                  and not first.fallback_reason and not first.fields.get("열람용표시"))
    if (path.suffix.lower() != ".pdf" or not (_complete(first) or date_check)
            or first.fields.get("주소이력불확실사유") != "SCAN_UNVERIFIED"):
        return first
    try:
        from engine_v2.extractors import resident_abstract as ra
        from engine_v2.schemas.models import DocType as Type
        from engine_v2.pipeline.text_layer_trust import SCAN_MATCH
        if masked:
            if not 2 <= len(pages) <= 6 or not _all_pages_read(first, pages) or not masked_print(path):
                return first
        elif not _print_scan(path, pages):
            raise _ResidentReview("본문과 전체 화면을 대조할 수 있는 인쇄 형식인지")
        original, facts = _scan_facts(ra, pages, first, masked=masked)
        if masked:
            other = _masked_comparison(path, ra, pages, first, original, facts)
        else:
            applicant = localocr._identity_source_confidence(original, pages, only_keys=_RESIDENT_KEYS[:2])
            if pages[0][0].dpi and pages[0][0].dpi < 150:
                # Avoid introducing interpolation artifacts on smaller prints.
                visible = localocr.rendered_ocr_pages(path, "own", dpi=130,
                                                      native_sizes=[p.pixel_size for p, _ in pages])
            else:
                visible = localocr.rendered_ocr_pages(path, "own", dpi=300 if applicant < MIN_CONFIDENCE else 250)
            if not _all_pages_read(first, visible):
                raise _ResidentReview("전체 쪽을 다시 판독했는지")
            visible = _section_breaks(path, pages, visible)
            # A single 250 dpi composite can have a weak identity token.
            # Require agreement even from the weak read before retrying it.
            retry = len(visible) == 1 and visible[0][0].dpi == 250
            other, comparison = _scan_facts(ra, visible, first, defer_identity=retry)
            if retry and localocr._identity_source_confidence(
                    other, visible, only_keys=_RESIDENT_KEYS) < MIN_CONFIDENCE:
                if facts != comparison:
                    raise _ResidentReview("문서번호와 쪽별 주소이력이 두 판독에서 일치하는지")
                visible = localocr.rendered_ocr_pages(path, "own", dpi=300)
                if not _all_pages_read(first, visible):
                    raise _ResidentReview("전체 쪽을 다시 판독했는지")
                other, comparison = _scan_facts(ra, visible, first)
            if facts != comparison and not _same_print_history(
                    path, pages, original, other, facts, comparison):
                raise _ResidentReview("문서번호와 쪽별 주소이력이 두 판독에서 일치하는지")
        remaining = 4
        for a, b in zip(original.history, other.history):
            # Require a clear reading of each ordinal and date in addition
            # to exact agreement of both complete address histories.
            clear = [w for row in (a, b) for w in row.words if MIN_CONFIDENCE <= w.conf <= 1]
            if not any(w.x0 < ra.COL_NO_MAX_X and ra.ordinal_text(w) == str(a.no) for w in clear):
                if masked or remaining <= 0 or a.no != b.no or not _ordinal_ink(path, pages, a, ra):
                    raise _ResidentReview("주소이력 순번을 선명하게", a.page + 1)
                remaining -= 1
            for (left, right), value in ((ra.COL_REPORT_X, a.reported), (ra.COL_OCCUR_X, a.occurred)):
                if value and not any(left <= w.x0 < right and ra._history_date(w.text) == value for w in clear):
                    raise _ResidentReview("주소이력 날짜를 선명하게", a.page + 1)
        result = localocr._from_resident(original, pages, ra, Type, DocType.RESIDENT_ABSTRACT,
                                         scan_matched=True)
        if not _complete(result) or result.fields.get("주소이력상태"):
            return first
        result.engine = "own"
        result.fallback_reason = SCAN_MATCH
        if date_check:
            result.quality_note = ("과거 이력 중 발생일보다 신고일이 앞선 행이 있습니다. 두 날짜를 원문대로 읽었으며 "
                                   "같은 시도 안의 이력으로 연속 거주 시작일에 영향이 없습니다.")
        return result
    except _ResidentReview as review:
        first.quality_note = " ".join(filter(None, (first.quality_note, review.note)))
        return first
    except Exception:
        # Failure to collect additional evidence must retain the guarded read.
        return first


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


def _inset_zero(page, box):
    """Trim horizontal table rules only after the full crop already read a literal zero."""
    if not (4 <= box.width <= 14 and 9 <= box.height <= 18):
        return "", 0.
    dx, dy = min(1., box.width * .15), min(2.5, box.height * .18)
    return _read_clip(page, box + (dx, dy, -dx, -dy))


def _reread_cells(path, pages, kind, *, raster=False):
    """Retry small payment cells and issuer labels merged with a stamp.

    Coordinates only locate the crop. Never copy a value from the PDF into OCR.
    Restrict retries to one-page forms and a fixed number of small regions.
    """
    if len(pages) != 1 or kind not in (DocType.NHIS_PAYMENT, DocType.BIZ_REG_PROOF):
        return
    import pymupdf

    payment = kind == DocType.NHIS_PAYMENT
    label = "국민건강보험공단" if payment else "세무서장"
    dpi = getattr(pages[0][0], "dpi", None) or localocr.RENDER_RETRY_DPI
    scale = pymupdf.Matrix(dpi / 72, dpi / 72)
    with pymupdf.open(path) as doc:
        page = doc[0]
        if page.rotation:
            return
        boxes = page.search_for(label)
        remaining = 64
        for word in pages[0][1].words:
            text = "".join(word.text.split())
            bounds = pymupdf.Rect(word.bbox_px if raster else tuple(map(round, word.bbox_px)))
            if bounds.is_empty:
                continue
            issuer = (("국민건강" in text if payment else "세무서" in text)
                      and not any(ch.isdigit() for ch in text))
            if issuer and len(boxes) == 1:
                clip = boxes[0]
                if (clip * scale & bounds).get_area() < .8 * (clip * scale).get_area():
                    continue
            elif payment and (text.startswith("보수") or len(text) == 1 and word.confidence < MIN_CONFIDENCE
                              or raster and text in ("O", "o")):
                clip = bounds / scale
            else:
                continue
            if remaining <= 0:
                return
            remaining -= 1
            value, score = _read_clip(page, clip)
            if raster and text in ("O", "o", "0") and value.strip() == "0" and 0 <= score < MIN_CONFIDENCE:
                value, score = _inset_zero(page, clip)
                if value.strip() != "0":
                    continue
            if raster and len(text) == 1 and value != ("0" if text in ("O", "o") else text):
                continue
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


def _embedded_payment_page(path, pages):
    """The raw image and the visible payment table must use the same page coordinates."""
    import pymupdf

    image, read = pages[0]
    if (image.source != PageSource.EMBEDDED or image.page != 0 or not image.image_xref
            or read.engine != "own" or read.error or not read.words):
        return False
    with pymupdf.open(path) as doc:
        if len(doc) != 1 or doc.needs_pass:
            return False
        page = doc[0]
        if page.rotation or page.cropbox != page.mediabox or page.first_annot or page.first_widget:
            return False
        width, height = page.rect.width, page.rect.height
        body = 0
        for picture in page.get_image_info(xrefs=True):
            x, y, right, bottom = picture["bbox"]
            if picture["xref"] == image.image_xref:
                body += 1
                a, b, c, d, _, _ = picture["transform"]
                if (a <= 0 or d <= 0 or b or c or max(abs(x), abs(y), abs(width-right), abs(height-bottom)) > 1
                        or (picture["width"], picture["height"]) != image.pixel_size):
                    return False
            elif not (y >= height * .87 or (x >= width * .8 and bottom <= height * .12)):
                return False
        return body == 1 and all(kind == "fill-image" or (kind in {"fill-path", "stroke-path"}
                                 and (box[3] <= height * .12 or box[1] >= height * .87))
                                 for kind, box in page.get_bboxlog())


def _margin_only(page):
    """Allow short numeric print marks above the form, never data in the body."""
    words = page.get_text("words")
    return (bool(words) and sum(len(w[4]) for w in words) <= 12
            and all(w[3] <= page.rect.height * .07 and not re.search("[가-힣A-Za-z]", w[4])
                    for w in words))


def vector_insurance(path, initial):
    """Only a sparse single-sheet vector print can take this bounded OCR retry."""
    import pymupdf
    from engine_v2.extractors import insurance_4
    from engine_v2.pipeline.layout import normalize

    if (len(initial) != 1 or initial[0][0].source != PageSource.RENDER
            or initial[0][1].engine != "own" or initial[0][1].error):
        return None
    with pymupdf.open(path) as doc:
        if len(doc) != 1 or doc.needs_pass:
            return None
        page = doc[0]
        if not _margin_only(page):
            return None
        if (page.rotation or page.first_widget or page.first_annot
                or sum(k == "fill-path" for k, _ in page.get_bboxlog()) < 10):
            return None
        if localocr._page_draw_kinds(path) != [{"fill-path", "stroke-path", "fill-text", "fill-image"}]:
            return None
        pages = _nhis_print(path, DocType.INSURANCE_4)
        if not pages:
            return None
        image, read = pages[0]
        if read.error or read.engine != "own":
            return None
        # Only the masked suffix may vary. Verify all visible digits on
        # their original crop, including the century marker.
        _, _, birth, words = insurance_4._portal_identity(normalize(read.words, 0, image.pixel_size))
        if not birth and len(words) == 1:
            w = words[0]
            value = w.text.strip()
            if (MIN_CONFIDENCE <= w.conf <= 1 and re.fullmatch(r"\d{6}-[1-8]\D{6}", value)
                    and sum(c in "*＊●•○◦∙·xX×✱✳Ｘ" for c in value[8:]) >= 5
                    and not re.search("[A-WYZa-wyz가-힣]", value[8:])):
                token, score = _read_clip(page, pymupdf.Rect(w.px) / (image.dpi / 72))
                if MIN_CONFIDENCE <= score <= 1 and re.fullmatch(re.escape(value[:8]) + r"\D{6}", token):
                    for word in read.words:
                        if word.bbox_px == w.px:
                            word.text = value[:8] + "******"
    result = localocr.LocalOcr()._from_ocr_pages(pages, [image], path, "own", retry=False)
    if not result or result.detected_doc_type != DocType.INSURANCE_4:
        return None
    complete = _complete(result) and result.fields.get("양식판독상태") == "완전"
    result.fallback_reason = "RENDER_RETRY:TEXT_RECLASS_DISCARD"
    if not complete:
        return result
    secondary = _nhis_print(path, DocType.INSURANCE_4, dpi=250)
    if not _all_pages_read(result, secondary):
        return result
    second, tokens = secondary[0]
    _, _, _, cells = insurance_4._portal_identity(normalize(tokens.words, 0, second.pixel_size))
    if (len(words) != 1 or len(cells) != 1 or not re.fullmatch(r"\d{6}-[1-8]\D{6}", cells[0].text)
            or cells[0].text[:8] != words[0].text[:8]):
        return result
    check = localocr.LocalOcr()._from_ocr_pages(secondary, [second], path, "own", retry=False)
    if (not check or check.detected_doc_type != result.detected_doc_type
            or set(check.fields.get("판독검증실패", "").split(", ")) - {"", "생년월일_required", "생년월일_consistent"}
            or check.issue_date != result.issue_date or check.fields.get("열람용표시")):
        return result
    # Compare all enrollment rows, dates and workplace identifiers across
    # both renders. Only masking glyphs and diagnostic counters may differ.
    left, right = _facts(result.fields), _facts(check.fields)
    for key in ("생년월일", "양식판독상태", "판독검증", "판독검증실패", "판독경고"):
        left.pop(key, None)
        right.pop(key, None)
    if left == right and not localocr.unshown_text_pages(path):
        result.fallback_reason = RENDER_MATCH
    return result


def _nhis_print(path, kind, *, dpi=300):
    """One bounded second read of a watermarked NHIS print."""
    import cv2
    import numpy as np
    from engine_v2.pipeline.ocr import run_ocr

    with localocr.render_pages(path, dpi=dpi) as (images, loaders):
        if len(images) != 1 and not (kind == DocType.NHIS_ACQUISITION_LOSS and 2 <= len(images) <= 4):
            return []
        results = []
        for page, load in zip(images, loaders):
            png, size = load()
            if size[0] * size[1] > 12_000_000:
                return []
            image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
            # Light background patterns generate spurious table rows. Keep the
            # original render for corroboration and never edit the uploaded file.
            payment = kind == DocType.NHIS_PAYMENT
            image[np.min(image, axis=2) > (155 if payment else 165)] = 255
            if not payment and len(images) == 1:
                # The red issuer seal overlaps the organization label only.
                seal = image[int(size[1] * .76):int(size[1] * .85), int(size[0] * .6):]
                seal[seal[:, :, 2].astype("int16") - seal[:, :, 0] > 40] = 255
            read = run_ocr("own", cv2.imencode(".png", image)[1].tobytes(), size)
            results.append((page, read))
        return results


_PREMIUM_COLUMNS = ("건강보험료", "장기요양보험료", "보수 외 소득월액(건강)", "보수 외 소득월액(요양)")


def _row_label(index):
    # Physical positions only, never interpolate OCR tokens or exception text.
    return f"{index + 1}월" if index < 12 else ("연말정산" if index == 12 else "합계")


def _column_label(index):
    return _PREMIUM_COLUMNS[index % 4] + (" 고지" if index < 4 else " 납부")


@dataclass
class _PaymentCheck:
    stage: str = "원본 쪽 확인"

    def hold(self, first, *, error=False):
        if first.detected_doc_type == DocType.NHIS_PAYMENT:
            reason = "처리 중 오류가 발생했습니다." if error else "확인을 마치지 못했습니다."
            first.payment_retry_note = f"납부확인서 재판독 보류 · {self.stage} 단계에서 {reason}"
        return first


def _annual_table(pages, *, visible, check=None, placeholder_period=None):
    """Bound the legacy 12-month, eight-column form, including its zero placeholders."""
    from engine_v2.extractors import nhis_common as common
    from engine_v2.pipeline.layout import line_text, squash

    check = check or _PaymentCheck()
    check.stage = "월별 표 시작 위치 확인"
    lines = common.page_lines(*pages[0])
    starts = [i for i, row in enumerate(lines) if squash(row[0].text) in ("1월", "01월")]
    if len(starts) != 1:
        return None
    start = starts[0]
    check.stage = "고지·납부 열 머리글 확인"
    header = squash("".join(line_text(row) for row in lines[:start]))
    if (header.count("보수외") < 4 or header.count("소득월액") < 4 or
            not all(key in header for key in ("고지금액", "납부금액", "월별", "사업장명칭", "납부자번호"))):
        return None
    check.stage = "월별 표와 합계 행 구성 확인"
    body = lines[start:start + 14]
    if len(body) != 14 or sum(squash(row[0].text) == "합계" for row in lines) != 1:
        return None
    values, zeros = [], set()
    for i, row in enumerate(body, 1):
        check.stage = f"{_row_label(i - 1)} 행 구성 확인"
        key = squash(row[0].text)
        labels = {f"{i}월", f"{i:02d}월"} if i <= 12 else {"연말정산" if i == 13 else "합계"}
        if (key not in labels or len(row) != (5 if i == 13 else 9)
                or not MIN_CONFIDENCE <= row[0].conf <= 1):
            return None
        amounts = []
        for col, w in enumerate(row[1:]):
            if i != 13:
                check.stage = f"{_row_label(i - 1)} {_column_label(col)} 금액 판독"
            token = squash(w.text)
            # An OCR O is a possible zero only when the other read has a
            # literal zero in that exact cell and every column balances.
            if visible and token in ("O", "o"):
                if placeholder_period:
                    start_month, end_month = placeholder_period
                    if i > 12 or start_month <= i <= end_month:
                        return None
                zeros.add(w.px)
                token = "0"
            if (not re.fullmatch(r"0|[1-9]\d{0,2}(?:,\d{3})*|[1-9]\d*", token)
                    or token != "0" and not MIN_CONFIDENCE <= w.conf <= 1):
                return None
            amounts.append(int(token.replace(",", "")))
        if placeholder_period and i <= 12 and not placeholder_period[0] <= i <= placeholder_period[1]:
            if any(amounts):
                return None
        if i == 13:
            if any(amounts):
                return None
        else:
            values.append(amounts)
    for index, col in enumerate(zip(*values)):
        if sum(col[:-1]) != col[-1]:
            check.stage = f"{_column_label(index)} 합계 대조"
            return None
    return values, zeros


def _legacy_payment_match(text, path, pages):
    """Compare the entire calendar and the independently extracted eligibility fields."""
    from engine_v2.extractors import payment_completeness, payment_paging, payment_period

    layers = localocr._text_layer_pages(path)
    check = _PaymentCheck()
    printed = _annual_table(layers, visible=False, check=check)
    if not printed:
        check.stage = "PDF 글자층 " + check.stage
        check.hold(text)
        return None
    visible = _annual_table(pages, visible=True, check=check)
    if not visible or printed[0] != visible[0]:
        check.stage = "PDF 화면 " + check.stage if not visible else "PDF 화면과 글자층의 월별 금액 대조"
        check.hold(text)
        return None
    # Zero recognition on the visible copy has now been independently checked.
    table, zeros = visible
    for w in pages[0][1].words:
        if w.text in ("O", "o") and w.bbox_px in zeros:
            w.text = "0"
    result = localocr.LocalOcr()._from_ocr_pages(pages, [pages[0][0]], path, "own", retry=False)
    if (not _complete(result) or result.detected_doc_type != text.detected_doc_type
            or result.issue_date != text.issue_date or not result.fields.get("성명")):
        return None
    left, right = _facts(text.fields), _facts(result.fields)
    for data in (left, right):
        paging = data[payment_paging.FIELD]
        scores = paging.pop("marker_confidences")
        if (paging["status"] != "READABLE" or paging["markers"] != [[1, 1]]
                or len(scores) != 1 or not MIN_CONFIDENCE <= scores[0] <= 1
                or data[payment_period.FIELD]["status"] != "READABLE"):
            return None
        proof = data[payment_completeness.FIELD]
        # Sum-row visibility is established by the complete cell comparison.
        # The duplicated snapshot uses the extractor's optional column names.
        proof.pop("printed_total_observed")
        proof.pop("financial_fields")
        if not proof["arithmetic_complete"] or not proof["issue_information_read"]:
            return None
        # Some PDF writers split the 보수외 heading. Its optional amounts
        # can be absent from the extraction only for an all-zero column.
        if not any(row[2] for row in table):
            if str(data.pop("보수외소득월액_건강", "0")) != "0" or any(
                    str(v) != "0" for v in data.pop("월별보수외소득월액_건강", {}).values()):
                return None
    if left != right:
        return None
    return result


def _printed_zero(page, raw, clean, col, *, require_glyph, paired_care_missing, row_verified=False):
    """Check a single cell in the unmodified PDF, never infer a zero from sums."""
    import pymupdf
    from engine_v2.pipeline.layout import squash

    previous, cell, following = clean[col:col + 3]
    if (squash(cell.text) != "0" or not MIN_CONFIDENCE <= cell.conf <= 1
            or not MIN_CONFIDENCE <= raw[0].conf <= 1
            or not previous.x1 < cell.x0 < cell.x1 < following.x0):
        return False
    left = (previous.x1 + cell.x0) / 2
    right = (cell.x1 + following.x0) / 2
    if require_glyph:
        # A missing care amount also suppresses the billed amount in the
        # extractor. Accept its literal zero only when both cells are rechecked.
        hits = [w for w in raw[1:] if w.x1 > left and w.x0 < right]
        if len(hits) != 1:
            return False
        hit = hits[0]
        literal = (col == 0 and paired_care_missing and squash(hit.text) == "0"
                   and MIN_CONFIDENCE <= hit.conf <= 1)
        if ((not literal and squash(hit.text) not in ("O", "o"))
                or abs(hit.x0 - cell.x0) >= 1 or abs(hit.cy - cell.cy) >= .5):
            return False
    if not row_verified and any(w.x0 < right and (not col or w.x1 > left) and re.search(r"[1-9]", w.text)
                                for w in raw[1:]):
        return False
    box = pymupdf.Rect(cell.px) / (localocr.RENDER_RETRY_DPI / 72)
    token, score = _read_clip(page, box)
    # A tight detector box can clip the edge of the zero. Retry only a
    # weak literal zero, never a conflicting digit, letter or empty cell.
    if token.strip() == "0" and 0 <= score < MIN_CONFIDENCE:
        padded = box + (-.5, -.5, .5, .5)
        if padded.x0 <= previous.px[2] * 72 / localocr.RENDER_RETRY_DPI or (
                padded.x1 >= following.px[0] * 72 / localocr.RENDER_RETRY_DPI):
            return False
        token, score = _read_clip(page, padded)
        if token.strip() == "0" and 0 <= score < MIN_CONFIDENCE:
            token, score = _inset_zero(page, box)
    return token.strip() == "0" and MIN_CONFIDENCE <= score <= 1


def _detached_watermark(page, word, cells):
    """A single detached OCR digit can be part of a broad, pale background stroke.

    Use page-relative coordinates because the first read can be an embedded
    image. Require positive evidence of a continuous wash across all four
    edges. Neither a blank crop nor a standalone faint digit is sufficient.
    """
    import cv2
    import numpy as np
    import pymupdf

    if not re.fullmatch(r"[1-9]", word.text) or not MIN_CONFIDENCE <= word.conf <= 1:
        return False
    if any(word.x0 < cell.x1 and word.x1 > cell.x0 for cell in cells):
        return False
    centers = [(c.x0 + c.x1) / 2 for c in cells]
    pitch = (centers[-1] - centers[0]) / 7
    if not (0 < pitch and centers[0] < word.x0 < word.x1 < centers[-1]
            and .05 * pitch <= word.x1 - word.x0 <= .3 * pitch
            and min(abs(x - edge) for x in centers for edge in (word.x0, word.x1)) >= .1 * pitch):
        return False
    sx, sy = page.rect.width / 100, page.rect.height / 100
    mid = float(np.median([c.cy for c in cells]))
    if not (.07 * pitch * sx <= (word.y1 - word.y0) * sy <= .25 * pitch * sx
            and abs(word.cy - mid) * sy <= .1 * pitch * sx):
        return False
    box = pymupdf.Rect(word.x0 * sx, word.y0 * sy, word.x1 * sx, word.y1 * sy)
    if not page.rect.contains(box):
        return False
    # The false box may enclose part of a pale letter with a hole. Check
    # that its stroke continues outside the box and is larger than a table
    # digit. Keep the entire original crop, including any darker marks.
    dpi = localocr.RENDER_RETRY_DPI
    margin = .08 * pitch * sx
    patch = box + (-margin, -margin, margin, margin)
    if not page.rect.contains(patch):
        return False
    pix = page.get_pixmap(clip=patch, dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    rect = (box * (dpi / 72)).irect
    x, y = rect.x0 - pix.x, rect.y0 - pix.y
    right, bottom = x + rect.width, y + rect.height
    center = gray[y:bottom, x:right]
    # A large seal can fill the box and its surrounding margin completely.
    # Require a flat, nonwhite patch extending on all sides. Even a faint
    # local stroke must fall through to the separate shape checks below.
    if (center.size and 200 <= gray.min() <= gray.max() <= 235
            and int(gray.max()) - int(gray.min()) <= 2
            and x > 0 and y > 0 and right < pix.width and bottom < pix.height):
        return True
    if not center.size or center.min() <= 215 or not .5 <= (center <= 242).mean() <= .9:
        return False
    mask = ((gray > 215) & (gray <= 242)).astype(np.uint8)
    _, labels, components, _ = cv2.connectedComponentsWithStats(mask)
    inside = labels[y:bottom, x:right]
    areas = np.bincount(inside.ravel())
    largest = 1 + int(areas[1:].argmax())
    left, top, width, height, _ = components[largest]
    return (areas[largest] >= .5 * center.size
            and left < x and top < y and left + width > right and top + height > bottom
            and min(width, height) >= .18 * pitch * sx * dpi / 72
            and all(np.count_nonzero(edge == largest) >= .25 * edge.size
                    for edge in (inside[0], inside[-1], inside[:, 0], inside[:, -1])))


def _printed_zero_row(page, raw, clean, *, text_zeros=False, check=None, month=None):
    """Verify eight printed zero glyphs when a watermark split or merged OCR boxes.

    Inspect a complete horizontal strip of the original, including the spaces
    before each right-aligned amount. Reject blanks, extra digits and marks.
    """
    import cv2
    import numpy as np
    import pymupdf
    from engine_v2.pipeline.layout import squash

    def stage(label):
        if check is not None and month is not None:
            check.stage = f"조회기간 밖 {month}월 {label}"

    stage("월 표시와 0원 여덟 칸의 위치 대조")
    cells = clean[1:]
    if (len(cells) != 8 or not MIN_CONFIDENCE <= raw[0].conf <= 1
            or abs(raw[0].cy - clean[0].cy) >= .5
            or any(squash(w.text) != "0" for w in cells)
            or not text_zeros and any(not MIN_CONFIDENCE <= w.conf <= 1 for w in cells)):
        return False
    # Any aligned conflict is decisive. Check at most one confident
    # off-grid detection, and only after confirming the full row below.
    stage("원본과 재판독의 숫자 충돌 확인")
    detached = None
    for w in raw[1:]:
        if not re.search(r"[1-9]", w.text):
            continue
        if not 0 <= w.conf <= 1 or any(
                abs(w.x0 - c.x0) < 1 and abs(w.x1 - c.x1) < 1 for c in cells):
            return False
        if w.conf >= MIN_CONFIDENCE:
            # A text-layer match is not proof that a detached mark is
            # harmless. Require the same wash test as for an image-only PDF.
            if detached is not None:
                return False
            detached = w
    stage("금액 열 간격과 행 정렬 확인")
    xs = np.array([(w.px[0] + w.px[2]) / 2 for w in cells])
    ys = np.array([(w.px[1] + w.px[3]) / 2 for w in cells])
    pitch = float(np.median(np.diff(xs)))
    mid = float(np.median(ys))
    if (not 120 <= pitch <= 300 or max(abs(np.diff(xs) - pitch)) > .06 * pitch
            or max(abs(ys - mid)) > .03 * pitch):
        return False
    # At 300 dpi, inspect the amount band between the horizontal rules.
    # Include the leading space of the first cell and the final right margin.
    dpi = localocr.RENDER_RETRY_DPI
    clip = pymupdf.Rect(xs[0] - .97 * pitch, mid - .12 * pitch,
                        xs[-1] + .18 * pitch, mid + .12 * pitch) / (dpi / 72)
    if not page.rect.contains(clip):
        return False
    pix = page.get_pixmap(clip=clip, dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    ink = (gray <= 155).astype(np.uint8)
    _, _, components, _ = cv2.connectedComponentsWithStats(ink)
    # A zero is one compact component with a single large enclosed hole.
    stage("원본의 0원 숫자 모양 확인")
    glyphs = []
    for x, y, width, height, area in components[1:]:
        # Antialiased vertical grid lines can break into thin gray segments.
        # Keep all dark marks and any stroke wider than one pixel.
        if text_zeros and width == 1 and gray[y:y+height, x].min() > 110:
            continue
        if height == pix.height and width <= 4:  # vertical grid rule
            continue
        if (not .05 * pitch <= width <= .11 * pitch or not .10 * pitch <= height <= .16 * pitch
                or not .48 <= width / height <= .8 or not .23 < area / (width * height) < .6):
            return False
        glyph = ink[y:y+height, x:x+width]
        contours, hierarchy = cv2.findContours(glyph, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if (len(contours) != 2 or hierarchy[0, 1, 3] != 0
                or cv2.contourArea(contours[1]) < width * height * .25):
            return False
        glyphs.append((pix.x + x + width / 2, pix.y + y + height / 2))
    if len(glyphs) != 8 or not all(
            abs(x - cx) <= .035 * pitch and abs(y - cy) <= .035 * pitch
            for (x, y), cx, cy in zip(sorted(glyphs), xs, ys)):
        return False
    stage("숫자와 배경 무늬 구분")
    return detached is None or _detached_watermark(page, detached, cells)


def _scan_payment_agrees(first, result, original, cleaned, *, path=None, check=None):
    """Legacy raster calendar: require the complete 8-column table and all original billing facts."""
    from engine_v2.extractors import nhis_common, payment_paging, payment_period, payment_completeness
    from engine_v2.pipeline.layout import squash

    check = check or _PaymentCheck()
    table = _annual_table(cleaned, visible=False, check=check)
    if not table:
        return False
    check.stage = "발급일 대조"
    if first.issue_date != result.issue_date:
        return False
    check.stage = "쪽 표기와 조회기간 대조"
    left, right = _facts(first.fields), _facts(result.fields)
    for data in (left, right):
        paging = data[payment_paging.FIELD]
        if (paging["status"] != "READABLE" or paging["markers"] != [[1, 1]]
                or len(paging["marker_confidences"]) != 1
                or not MIN_CONFIDENCE <= paging["marker_confidences"][0] <= 1
                or data[payment_period.FIELD]["status"] != "READABLE"):
            return False
    if left[payment_period.FIELD]["period"] != right[payment_period.FIELD]["period"]:
        return False
    check.stage = "납부 내역 완전성 검증"
    proof = json.loads(result.fields[payment_completeness.FIELD])
    if not payment_completeness.confirmed(proof, result.fields, result.issue_date, []):
        return False
    check.stage = "월별 고지 내역 12개월 확인"
    months = sorted(right["월별고지금액"])
    if len(months) != 12 or months != [f"{months[0][:4]}-{i:02}" for i in range(1, 13)]:
        return False
    # Keep every original amount. Missing values need direct evidence from
    # the exact same cells. Never repair a missing row or a partial year.
    missing = []
    for col, key in enumerate(("월별고지금액", "월별장기요양보험료", "월별보수외소득월액_건강")):
        check.stage = f"{_column_label(col)} 내역 대조"
        observed = left.get(key)
        if (not isinstance(observed, dict) or not observed or set(right[key]) != set(months)
                or not observed.items() <= right[key].items()
                or any(int(right[key][m]) != row[col] for m, row in zip(months, table[0]))):
            return False
        missing.append(set(months) - observed.keys())
    check.stage = "첫 판독에서 빠진 월 확인"
    failed = "monthly_amounts_numeric" in first.fields.get("판독검증실패", "")
    if bool(missing[0]) != failed or len(missing[0]) > 6 or (not failed and any(missing)):
        return False
    multiple = sum(map(len, missing)) > 1
    checks = []
    # Reject a changed or removed legible payment, including a conflicting
    # printed total. Watermark fragments need not be present on both reads.
    check.stage = "원본 월별 표 시작 위치 대조"
    rows = [nhis_common.page_lines(*p[0]) for p in (original, cleaned)]
    starts = [[i for i, row in enumerate(lines) if squash(row[0].text) in ("1월", "01월")] for lines in rows]
    if any(len(s) != 1 for s in starts):
        return False

    def nonzero(line):
        return [w for w in line[1:] if (multiple or w.conf >= MIN_CONFIDENCE) and re.search(r"[1-9]", squash(w.text))]

    for n in range(14):
        check.stage = f"{_row_label(n)} 행 위치 대조"
        raw, clean = [lines[s[0] + n] for lines, s in zip(rows, starts)]
        if squash(raw[0].text) != squash(clean[0].text):
            return False
        check.stage = f"{_row_label(n)} 행 금액 대조"
        before, after = nonzero(raw), nonzero(clean)
        conflict = len(before) != len(after) or any(
            abs(w.x0 - v.x0) >= 1 or squash(w.text) != squash(v.text) for w, v in zip(before, after))
        cols = [col for col, absent in enumerate(missing) if months[n] in absent] if n < 12 else []
        zero_row = 0 in cols and not any(table[0][n])
        if (0 in cols and not zero_row) or (conflict and not (multiple and zero_row)):
            return False
        if cols:
            checks.append((n, raw, clean, cols, zero_row, conflict))
    if not checks:
        return True
    check.stage = "원본 PDF 쪽수와 방향 확인"
    if path is None:
        return False
    import pymupdf

    with pymupdf.open(path) as doc:
        if len(doc) != 1 or doc[0].rotation:
            return False
        page = doc[0]
        for n, raw, clean, cols, zero_row, conflict in checks:
            check.stage = f"{_row_label(n)} 원본 행의 숫자 모양 대조"
            row_verified = multiple and zero_row and _printed_zero_row(page, raw, clean)
            if conflict and not row_verified:
                return False
            for col in cols:
                check.stage = f"{_row_label(n)} {_column_label(col)} 칸 원본 대조"
                if not _printed_zero(page, raw, clean, col, require_glyph=multiple and not row_verified,
                                     paired_care_missing=1 in cols, row_verified=row_verified):
                    return False
        return True


def _scan_acquisition_agrees(original, cleaned, issue_date):
    """Require the same numbered rows and a date visible before background removal."""
    from engine_v2.extractors import nhis_acquisition_loss as acq, nhis_common

    a, b = (acq.extract(pages) for pages in (original, cleaned))
    if (not a.document_number or a.document_number != b.document_number or not b.structure_complete
            or not a.history or len(a.history) != len(b.history)):
        return False
    for x, y in zip(a.history, b.history):
        if (x.number, x.category, x.acquired, x.lost) != (y.number, y.category, y.acquired, y.lost):
            return False
        if x.employer != y.employer:
            # A completed historical job may have detached watermark
            # fragments after the exact employer name. Never trim current jobs.
            tail = x.employer.removeprefix(y.employer).split()
            if (not x.lost or not y.employer or not x.employer.startswith(y.employer + " ")
                    or not 1 <= len(tail) <= 2 or any(len(t) > 3 or re.search("[가-힣0-9]", t)
                    or not any(w.text == t and w.conf < MIN_CONFIDENCE for w in x.words) for t in tail)):
                return False
    lines = nhis_common.page_lines(*original[0])
    return _printed_issue_agrees(lines, issue_date)


def _printed_issue_agrees(lines, issue_date):
    from engine_v2.extractors import nhis_common
    from engine_v2.pipeline.layout import line_text, squash

    confirmation = [i for i, line in enumerate(lines) if "확인합니다" in squash(line_text(line))]
    if len(confirmation) != 1:
        return False
    dates = [day for line in lines[confirmation[0]+1:confirmation[0]+3]
             for day, words in nhis_common.dates_in_line(line) if all(w.conf >= MIN_CONFIDENCE for w in words)]
    return dates == [issue_date]


def _qualification_agrees(original, cleaned, path, issue_date):
    """An extra member, a dark mark or a different date must survive as a hold."""
    import unicodedata
    import pymupdf
    from engine_v2.extractors import nhis_qualification as qual, nhis_common
    from engine_v2.pipeline.layout import line_text, squash

    a, b = (qual.extract(pages) for pages in (original, cleaned))
    if not a.structure_complete and b.structure_complete and len(a.members) >= len(b.members):
        # An isolated, weak token on a pale watermark is not a member.
        # Reparse the original without only those boxes proven free of ink.
        image, read = original[0]
        stray = [w for m in a.members for w in m.words
                 if len(w.text.strip()) == 1 and 0 <= w.conf < MIN_CONFIDENCE]
        if 1 <= len(stray) <= 6 and image.dpi == localocr.RENDER_RETRY_DPI:
            with pymupdf.open(path) as doc:
                page = doc[0]
                blank = set()
                for w in stray:
                    clip = pymupdf.Rect(w.px) / (image.dpi / 72)
                    if (page.rect.contains(clip) and 0 < clip.get_area() <= 500
                            and min(page.get_pixmap(clip=clip, dpi=image.dpi, colorspace=pymupdf.csGRAY).samples) > 180):
                        blank.add(tuple(w.px))
                if blank:
                    words = [w for w in read.words if tuple(w.bbox_px) not in blank]
                    a = qual.extract([(image, replace(read, words=words))])
    if (not a.document_number or a.document_number != b.document_number or a.form_kind != b.form_kind
            or not b.structure_complete or not a.members or len(a.members) != len(b.members)
            or a.request_date != b.request_date or a.valid_until != b.valid_until):
        return False
    for x, y in zip(a.members, b.members):
        if (not x.complete or not y.complete or
                (x.name, x.birth, x.acquired, x.lost) != (y.name, y.birth, y.acquired, y.lost)):
            return False
    lines = nhis_common.page_lines(*original[0])
    markers = [i for i, line in enumerate(lines) if "이하여백" in squash(line_text(line))]
    if len(markers) != 1 or not _printed_issue_agrees(lines, issue_date):
        return False
    start = markers[0]
    end = next(i for i, line in enumerate(lines) if "확인합니다" in squash(line_text(line)))
    if end <= start or original[0][0].dpi != localocr.RENDER_RETRY_DPI:
        return False
    # Keep the full marker. A watermark can produce isolated digits and
    # one weak punctuation/symbol token next to it. Every such box must
    # also be free of foreground ink in the original rendering below.
    extras = []
    marker = []
    symbol_seen = False
    for index in range(start, end):
        for w in lines[index]:
            token = w.text.strip()
            if re.fullmatch(r"[0-9]", token):
                extras.append(w)
            elif (index > start and not symbol_seen and re.fullmatch("[A-Z]", token)
                  and 0 <= w.conf < MIN_CONFIDENCE):
                # A single pale letter from a background seal below the marker.
                # Like stray digits it must have no foreground ink in its box.
                symbol_seen = True
                extras.append(w)
            elif index != start:
                return False
            elif (not symbol_seen and len(token) == 1 and 0 <= w.conf < .5
                  and unicodedata.category(token)[0] in {"P", "S"}):
                symbol_seen = True
                extras.append(w)
            else:
                marker.append(squash(token))
    if "".join(marker) != "이하여백":
        return False
    if len(extras) > 8:
        return False
    with pymupdf.open(path) as doc:
        page = doc[0]
        if page.rotation or page.first_annot or page.first_widget:
            return False
        for w in extras:
            clip = pymupdf.Rect(w.px) / (localocr.RENDER_RETRY_DPI / 72)
            if not page.rect.contains(clip) or clip.is_empty or clip.get_area() > 500:
                return False
            pix = page.get_pixmap(clip=clip, dpi=localocr.RENDER_RETRY_DPI, colorspace=pymupdf.csGRAY)
            if min(pix.samples) <= 180:
                return False
    return True


def _verified_sum_row(path, pages, cleaned, period, table):
    """Require the same printed totals and prove optional zero cells independently."""
    import pymupdf
    from engine_v2.extractors import nhis_common
    from engine_v2.pipeline.layout import squash

    start, end = period["period"]
    if period.get("periods") != [[start, end]] or any(row["explicit_year"] for row in period["month_rows"]):
        return False
    if period["status"] == "CONFLICT":
        # A weak total and an apparent nonzero placeholder can coexist.
        # Prove every conflict from the original ink before checking the sum.
        if not _outside_zero_rows(path, pages, cleaned, period, text_zeros=False):
            return False
    elif period["status"] != "UNDETERMINED" or any(
            row["positive"] and not start <= row["month"] <= end for row in period["month_rows"]):
        return False
    # The original sum row can have a low-confidence zero. All eight
    # tokens must still be present and match the independently balanced table.
    raw, clean = [nhis_common.page_lines(*ps[0]) for ps in (pages, cleaned)]
    totals = [line for line in raw if squash(line[0].text) == "합계"]
    printed = [line for line in clean if squash(line[0].text) == "합계"]
    if (len(totals) != 1 or len(printed) != 1 or len(totals[0]) != 9 or len(printed[0]) != 9
            or len(table[-1]) != 8 or any(row[2] for row in table)):
        return False
    with pymupdf.open(path) as doc:
        page = doc[0]
        if page.rotation or page.first_annot or page.first_widget:
            return False
        for raw_cell, cell, want in zip(totals[0], printed[0], ["합계", *map(str, table[-1])]):
            token = squash(raw_cell.text).replace(",", "")
            if token != want and not (want == "0" and token in ("O", "o")):
                return False
            if not 0 <= raw_cell.conf <= 1 or squash(cell.text).replace(",", "") != want:
                return False
            if token == want and (want == "0" or raw_cell.conf >= MIN_CONFIDENCE):
                continue
            # A weak label, non-zero amount or letter O requires a third
            # literal read from the corresponding original print cell.
            if (abs(raw_cell.cy - cell.cy) > .45 or abs(raw_cell.x1 - cell.x1) > 1
                    or not MIN_CONFIDENCE <= cell.conf <= 1):
                return False
            box = pymupdf.Rect(cell.px) / (localocr.RENDER_RETRY_DPI / 72)
            if box.is_empty or not page.rect.contains(box):
                return False
            value, score = _read_clip(page, box)
            if squash(value).replace(",", "") != want or not MIN_CONFIDENCE <= score <= 1:
                return False
        for month in range(int(start[-2:]), int(end[-2:]) + 1):
            labels = {f"{month}월", f"{month:02d}월"}
            before, after = [[line for line in ls if squash(line[0].text) in labels] for ls in (raw, clean)]
            if (len(before) != 1 or len(after) != 1 or not _printed_zero(
                    page, before[0], after[0], 2, require_glyph=False, paired_care_missing=False)):
                return False
    return True


def _calendar_artwork(kinds):
    # Some raster bills also draw the grid as paths. Read the composite
    # including those paths, never the embedded image by itself.
    return (not kinds - {"fill-image", "fill-imgmask"}
            or "fill-image" in kinds and not kinds - {"fill-image", "fill-path", "stroke-path"})


def _retry_calendar_zeros(first, path, pages, check):
    """Verify OCR O/o in the unused rows of a partial-year, eight-column calendar."""
    import pymupdf
    from engine_v2.extractors import payment_period, payment_completeness, payment_paging
    from engine_v2.pipeline.layout import squash

    period = json.loads(first.fields.get(payment_period.FIELD, "{}"))
    table = json.loads(first.fields.get(payment_completeness.FIELD, "{}"))
    if (period.get("status") not in ("UNDETERMINED", "CONFLICT") or not period.get("period")
            or not _complete(first) or len(pages) != 1 or first.page_count != 1
            or not all(table.get(k) for k in ("arithmetic_complete", "issue_information_read"))
            or not payment_paging.fallback_allowed(json.loads(first.fields[payment_paging.FIELD]), 1)):
        return first
    check.stage = "조회기간과 원본 표 위치 확인"
    image, read = pages[0]
    weak_sum = not table.get("printed_total_observed")
    # The first OCR pass can be the embedded full-page image. Only the
    # weak-sum branch uses normalized coordinates against a fresh composite.
    if _all_pages_read(first, pages):
        if image.dpi != localocr.RENDER_RETRY_DPI:
            return check.hold(first)
    elif not weak_sum or not _embedded_payment_page(path, pages):
        return check.hold(first)
    start, end = period["period"]
    if (not all(re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", m) for m in (start, end))
            or start > end or start[:4] != end[:4]):
        return first
    if period["status"] == "CONFLICT" or weak_sum:
        # Require a full composited read including any image masks.
        check.stage = "납부표 PDF 인쇄 구성 확인"
        kinds = localocr._page_draw_kinds(path)
        if (len(kinds) != 1 or "fill-image" not in kinds[0] or not _calendar_artwork(kinds[0])
                or ("fill-imgmask" in kinds[0] and not masked_print(path))):
            return check.hold(first)
        check.stage = "납부표 전체 화면 재판독"
        cleaned = _nhis_print(path, DocType.NHIS_PAYMENT)
        if not _all_pages_read(first, cleaned) or cleaned[0][0].dpi != localocr.RENDER_RETRY_DPI:
            return check.hold(first)
        _reread_cells(path, cleaned, DocType.NHIS_PAYMENT, raster=True)
        calendar = _annual_table(cleaned, visible=False, check=check,
                                 placeholder_period=(int(start[-2:]), int(end[-2:])))
        if not calendar:
            return check.hold(first)
        if weak_sum:
            check.stage = "합계 행과 조회기간 원본 대조"
            if not _verified_sum_row(path, pages, cleaned, period, calendar[0]):
                return check.hold(first)
            return _confirmed_calendar(first, path, cleaned, period, check, optional_zeros=True)
        if not _outside_zero_rows(path, pages, cleaned, period, text_zeros=False, check=check):
            return check.hold(first)
        return _confirmed_calendar(first, path, cleaned, period, check)
    calendar = _annual_table(pages, visible=True, check=check,
                             placeholder_period=(int(start[-2:]), int(end[-2:])))
    if not calendar or not 1 <= len(calendar[1]) <= 12:
        return first
    check.stage = "조회기간 밖 0원 칸 원본 대조"
    words = []
    with pymupdf.open(path) as doc:
        page = doc[0]
        if (page.rotation or page.first_annot or page.first_widget or len(doc) != 1
                or not _calendar_artwork({kind for kind, _ in page.get_bboxlog()})):
            return check.hold(first)
        for word in read.words:
            if word.bbox_px not in calendar[1]:
                words.append(word)
                continue
            clip = pymupdf.Rect(word.bbox_px) / (image.dpi / 72)
            if squash(word.text) not in ("O", "o") or not page.rect.contains(clip):
                return check.hold(first)
            text, score = _read_clip(page, clip)
            if squash(text) != "0" or not MIN_CONFIDENCE <= score <= 1:
                return check.hold(first)
            words.append(replace(word, text="0", confidence=score))
    verified = [(image, replace(read, words=words))]
    return _confirmed_calendar(first, path, verified, period, check)


def _confirmed_calendar(first, path, verified, period, check, *, optional_zeros=False):
    from engine_v2.extractors import payment_period, payment_completeness

    check.stage = "재판독한 월별 금액·조회기간과 최초 판독 대조"
    candidate = localocr.LocalOcr()._from_ocr_pages(verified, [verified[0][0]], path, "own", retry=False)
    keys = set(payment_completeness.FINANCIAL_FIELDS)
    if optional_zeros and candidate:
        for fields in (first.fields, candidate.fields):
            if (fields.get("보수외소득월액_건강", "0") != "0" or any(str(value) != "0"
                    for value in json.loads(fields.get("월별보수외소득월액_건강", "{}")).values())):
                return first
        keys -= {"보수외소득월액_건강", "월별보수외소득월액_건강"}
    if (not _complete(candidate) or candidate.detected_doc_type != first.detected_doc_type
            or first.issue_date != candidate.issue_date
            or any(first.fields.get(k) != candidate.fields.get(k) for k in
                   ("성명", "생년월일", "가입구분", *keys))
            or not payment_completeness.confirmed(json.loads(candidate.fields[payment_completeness.FIELD]),
                                                  candidate.fields, candidate.issue_date, [])
            or json.loads(candidate.fields[payment_period.FIELD])["period"] != period["period"]):
        return check.hold(first)
    candidate.image_quality = min(first.image_quality, candidate.image_quality)
    candidate.quality_note = "원본의 0원 칸을 다시 읽고 월별 금액과 합계를 대조했습니다."
    return candidate


def _retry_numbered(first, path, pages):
    """Corroborate a complete numbered history against the original print."""
    from engine_v2.extractors import nhis_acquisition_loss as acq, nhis_common

    if (path.suffix.lower() != ".pdf" or first.is_encrypted or first.is_screen_capture
            or first.fallback_reason or first.fields.get("열람용표시") or not first.issue_date
            or not first.fields.get("판독검증실패") or not _all_pages_read(first, pages)):
        return first
    kinds = localocr._page_draw_kinds(path)
    if len(kinds) != len(pages) or any("fill-image" not in k or k - {
            "fill-image", "fill-path", "stroke-path"} for k in kinds):
        return first
    raw = acq.extract(pages)
    if not any(v.name == "nhis_numbered_pages" and v.passed for v in raw.validations):
        return first
    cleaned = _nhis_print(path, first.detected_doc_type)
    if not _all_pages_read(first, cleaned):
        return first
    parsed = acq.extract(cleaned)
    if not parsed.structure_complete or raw.document_number != parsed.document_number:
        return first
    # The eligibility history contains category and dates. Compare every
    # numbered row on the same page, reserving date tokens before parsing
    # optional employer text. Reject extra rows except an isolated weak
    # fragment in the middle of the table, away from either date column.
    observed = []
    for row in raw.history:
        if row.number is None:
            if (len(row.words) == 1 and 25 <= row.words[0].x0 < 65
                    and len(row.words[0].text.strip()) == 1 and row.words[0].conf < .75):
                continue
            return first
        hits = nhis_common.dates_in_line(row.words)
        if any(w.conf < MIN_CONFIDENCE for _, words in hits for w in words):
            return first
        dates = [day for day, _ in hits]
        observed.append((row.page, row.number, row.category, dates))
    if observed != [(row.page, row.number, row.category,
                     [row.acquired] + ([row.lost] if row.lost else [])) for row in parsed.history]:
        return first
    candidate = localocr.LocalOcr()._from_ocr_pages(cleaned, [p for p, _ in cleaned], path, "own", retry=False)
    if (not _complete(candidate) or candidate.detected_doc_type != first.detected_doc_type
            or candidate.issue_date != first.issue_date
            or any(not first.fields.get(k) or first.fields[k] != candidate.fields.get(k)
                   for k in ("성명", "생년월일"))):
        return first
    candidate.image_quality = min(first.image_quality, candidate.image_quality)
    candidate.quality_note = "모든 쪽의 발급 정보와 자격 이력을 원본 화면과 대조했습니다."
    return candidate


def retry_raster_nhis(first, path, pages):
    """Check an incomplete raster-only PDF once. Keep any unresolved discrepancy on hold."""
    kind = first.detected_doc_type
    if kind == DocType.NHIS_ACQUISITION_LOSS and 2 <= len(pages) <= 4:
        try:
            return _retry_numbered(first, path, pages)
        except Exception:
            return first
    if (kind not in (DocType.NHIS_PAYMENT, DocType.NHIS_ACQUISITION_LOSS, DocType.NHIS_QUALIFICATION)
            or path.suffix.lower() != ".pdf" or len(pages) != 1 or first.page_count != 1
            or first.is_encrypted or first.is_screen_capture or first.fallback_reason
            or first.fields.get("열람용표시") or not first.fields.get("성명") or not first.fields.get("생년월일")):
        return first
    check = _PaymentCheck()
    payment = kind == DocType.NHIS_PAYMENT
    qualification = kind == DocType.NHIS_QUALIFICATION
    failures = set(first.fields.get("판독검증실패", "").split(", "))
    if payment:
        # Only the savings reader supplies independent folio and table proof.
        if not {"납부쪽표기자료", "납부표완전성자료"} <= first.fields.keys():
            return first
        if not first.fields.get("판독검증실패") and "양식판독상태" not in first.fields:
            try:
                return _retry_calendar_zeros(first, path, pages, check)
            except Exception:
                return check.hold(first, error=True)
        missing_amount = {"monthly_amounts_numeric", "monthly_total_matches", "paid_total_matches"}
        if "양식판독상태" in first.fields or failures not in (
                {"paid_total_matches"}, missing_amount, missing_amount - {"paid_total_matches"}):
            if missing_amount & failures:
                check.stage = "첫 판독의 양식·검증 항목 확인"
                return check.hold(first)
            return first
        if "monthly_amounts_numeric" in failures:
            check.stage = "첫 판독의 월별 고지금액과 월 수 확인"
            if first.fields.get("월별고지금액상태") == "불확실":
                return check.hold(first)
            try:
                billed = json.loads(first.fields.get("월별고지금액", ""))
            except (TypeError, ValueError):
                return check.hold(first)
            if not isinstance(billed, dict) or not 6 <= len(billed) <= 11:
                return check.hold(first)
    elif qualification:
        if (first.fields.get("양식판독상태") != "불완전" or not failures <= {
                "발급일_consistent", "nhis_issue_location_unique", "nhis_blank_marker", "발급일_required",
                "household_rows_read", "subscriber_matches_first_member"}):
            return first
    elif (first.fields.get("양식판독상태") != "불완전" or not failures <= {
            "발급일_consistent", "nhis_issue_location_unique", "nhis_history_cells_read", "nhis_blank_marker",
            "recent_five_years_covered", "발급일_required"}):
        return first
    check.stage = "원본 쪽 확인"
    try:
        if not _all_pages_read(first, pages) and not (payment and _embedded_payment_page(path, pages)):
            return check.hold(first)
        check.stage = "PDF 이미지 구성 확인"
        kinds = localocr._page_draw_kinds(path)
        allowed = {"fill-image", "fill-path", "stroke-path"}
        if qualification and kinds == [{"fill-image", "fill-imgmask"}]:
            allowed = kinds[0]
        if len(kinds) != 1 or "fill-image" not in kinds[0] or kinds[0] - allowed:
            return check.hold(first)
        check.stage = "배경 무늬 제거 후 쪽 판독"
        cleaned = _nhis_print(path, kind)
        if not _all_pages_read(first, cleaned):
            return check.hold(first)
        if payment:
            check.stage = "표의 작은 글자 재판독"
            _reread_cells(path, cleaned, kind, raster=True)
        check.stage = "재판독 결과 검증"
        candidate = localocr.LocalOcr()._from_ocr_pages(cleaned, [cleaned[0][0]], path, "own", retry=False)
        if not candidate or candidate.detected_doc_type != kind:
            check.stage = "재판독 서류 종류 확인"
            return check.hold(first)
        if not _complete(candidate):
            failed = candidate.fields.get("판독검증실패", "").split(", ")
            if "monthly_amounts_numeric" in failed:
                check.stage = "재판독한 월별 금액의 숫자 확인"
            elif "monthly_total_matches" in failed:
                check.stage = "재판독한 고지금액 합계 검증"
            elif "paid_total_matches" in failed:
                check.stage = "재판독한 납부금액 합계 검증"
            return check.hold(first)
        check.stage = "발급일·가입자 정보 대조"
        if ((first.issue_date and first.issue_date != candidate.issue_date)
                or any(first.fields.get(k) != candidate.fields.get(k) for k in ("성명", "생년월일", "가입구분"))):
            return check.hold(first)
        if payment:
            if not _scan_payment_agrees(first, candidate, pages, cleaned, path=path, check=check):
                return check.hold(first)
        elif qualification:
            if not _qualification_agrees(pages, cleaned, path, candidate.issue_date):
                return first
        elif not _scan_acquisition_agrees(pages, cleaned, candidate.issue_date):
            return first
        check.stage = "재판독 결과 반영"
        candidate.quality_note = "배경 무늬를 줄여 다시 읽고 원래 화면의 판독값과 대조했습니다."
        if payment and "monthly_amounts_numeric" in failures:
            candidate.quality_note += " 첫 판독에서 빠진 금액은 각 칸을 원본과 월별 표에서 대조해 0원으로 확인했습니다."
        candidate.image_quality = min(first.image_quality, candidate.image_quality)
        return candidate
    except Exception:
        return check.hold(first, error=True)


def _outside_zero_rows(path, raw_pages, pages, period, *, text_zeros=True, check=None):
    """Verify disputed zero rows outside a single query period against the original print."""
    import pymupdf
    from engine_v2.extractors import nhis_common
    from engine_v2.pipeline.layout import squash

    start, end = period["period"]
    year = start[:4]
    rows = period["month_rows"]
    if (period.get("version") != 1 or period["status"] != "CONFLICT"
            or period.get("periods") != [[start, end]] or year != end[:4] or start > end
            or [r["month"] for r in rows] != [f"{year}-{n:02}" for n in range(1, 13)]
            or any(r["explicit_year"] for r in rows)):
        return False
    conflicts = [i for i, row in enumerate(rows)
                 if row["positive"] and not start <= row["month"] <= end]
    if not conflicts:
        return False
    tables = []
    for source in (raw_pages, pages):
        lines = nhis_common.page_lines(*source[0])
        table = []
        for line in lines:
            label = squash(line[0].text)
            match = re.fullmatch(r"(0?[1-9]|1[0-2])월\.?", label)
            if match and line[0].x0 <= 25:
                table.append((int(match[1]), line))
        if [month for month, _ in table] != list(range(1, 13)):
            return False
        tables.append([line for _, line in table])
    with pymupdf.open(path) as doc:
        page = doc[0]
        if page.rotation or page.first_annot or page.first_widget:
            return False
        for i in conflicts:
            raw, clean = (table[i] for table in tables)
            if check is not None:
                check.stage = f"조회기간 밖 {i + 1}월 원본 행 확인"
            if (not any(re.search("[1-9]", w.text) for w in raw[1:])
                    or not _printed_zero_row(page, raw, clean, text_zeros=text_zeros, check=check, month=i + 1)):
                return False
    return True


def _partial_payment_period(text, original):
    """Only missing cells may reach the second read. Never fill them from PDF text."""
    from engine_v2.extractors import payment_completeness, payment_period

    if (text.detected_doc_type != DocType.NHIS_PAYMENT or "양식판독상태" in text.fields
            or "양식판독상태" in original.fields or payment_completeness.FIELD not in text.fields
            or "monthly_amounts_numeric" not in original.fields.get("판독검증실패", "").split(", ")):
        return None
    left, right = _facts(text.fields), _facts(original.fields)
    period = left.get(payment_period.FIELD)
    other_period = right.get(payment_period.FIELD)
    if (not isinstance(period, dict) or not isinstance(other_period, dict)
            or period.get("status") != "READABLE" or not period.get("period")
            or other_period.get("period") != period["period"]
            or other_period.get("status") not in ("READABLE", "CONFLICT")):
        return None
    if right.get("가입구분") and right["가입구분"] != left.get("가입구분"):
        return None
    billed = left.get("월별고지금액")
    observed = right.get("월별고지금액")
    if not (isinstance(billed, dict) and isinstance(observed, dict) and observed
            and observed.items() < billed.items()):
        return None
    for name in ("월별장기요양보험료", "월별보수외소득월액_건강"):
        values = right.get(name, {})
        expected = left.get(name, {})
        if not isinstance(values, dict) or not isinstance(expected, dict):
            return None
        # The legacy text extractor sometimes omits the all-zero outside column.
        # _legacy_payment_match still compares all 8 physical columns and totals.
        if name == "월별보수외소득월액_건강" and not expected:
            expected = dict.fromkeys(billed, "0")
        if not values.items() <= expected.items():
            return None
    return other_period


def _retry_nhis(text, path, original, *, raw_pages=None):
    if (text.page_count != 1 or text.detected_doc_type not in
            (DocType.NHIS_PAYMENT, DocType.NHIS_ACQUISITION_LOSS, DocType.NHIS_QUALIFICATION)):
        return None
    # A conflicting complete read is never an invitation to try again.
    if original and original.fields.get("양식판독상태") == "완전":
        return None
    if (not original or original.detected_doc_type != text.detected_doc_type
            or original.fields.get("열람용표시") or original.is_screen_capture or original.is_encrypted
            or original.issue_date and original.issue_date != text.issue_date
            or any(original.fields.get(k) and original.fields[k] != text.fields.get(k)
                   for k in ("성명", "생년월일", "발급일", "취득일", "가구원목록", "가구원수"))):
        return None
    period = None
    if original.fields.get("월별고지금액") and original.fields["월별고지금액"] != text.fields.get("월별고지금액"):
        period = _partial_payment_period(text, original)
        if not period or (period["status"] == "CONFLICT" and not raw_pages):
            if text.detected_doc_type == DocType.NHIS_PAYMENT:
                text.payment_retry_note = "납부확인서 재판독 보류 · PDF 화면과 글자층의 월별 금액 또는 조회기간을 대조하지 못했습니다."
            return None
    pages = _nhis_print(path, text.detected_doc_type)
    if not _all_pages_read(text, pages):
        return None
    if text.detected_doc_type == DocType.NHIS_PAYMENT:
        if "양식판독상태" in text.fields or "납부표완전성자료" not in text.fields:
            return None
        _reread_cells(path, pages, text.detected_doc_type)
        candidate = _legacy_payment_match(text, path, pages)
        if candidate and period and period["status"] == "CONFLICT":
            # Only after all eight columns and totals match the visible page
            # and the text layer, inspect the original ink in disputed rows.
            check = _PaymentCheck("조회기간 밖 월 표시와 표 순서 대조")
            if not _outside_zero_rows(path, raw_pages, pages, period, check=check):
                check.hold(text)
                return None
        return candidate
    result = localocr.LocalOcr()._from_ocr_pages(pages, [pages[0][0]], path, "own", retry=False)
    if (_complete(result) and result.detected_doc_type == text.detected_doc_type
            and result.issue_date == text.issue_date and result.fields.get("성명")
            and result.fields.get("양식판독상태") == "완전" and _facts(text.fields) == _facts(result.fields)):
        return result
    return None


def _same_form_fields(text, visible):
    """Keep diagnostics on the OCR result, compare independently verified financial facts."""
    left, right = _facts(text.fields), _facts(visible.fields)
    if left == right:
        return True
    if (text.detected_doc_type != DocType.NHIS_PAYMENT or text.page_count != 1
            or any("납부표완전성자료" not in data for data in (left, right))):
        return False
    # Only the savings government-form reader supplies the full eight-column proof.
    from engine_v2.extractors import payment_paging, payment_completeness

    for result, data in ((text, left), (visible, right)):
        paging = data.get(payment_paging.FIELD)
        if (data.get("양식판독상태") != "완전" or not data.get("성명") or not data.get("생년월일")
                or len(data.get("월별납부내역", [])) != 12 or len(data.get("합계자료", [])) != 8
                or not payment_paging.fallback_allowed(paging, result.page_count)
                or (payment_paging.assess(paging) != "COMPLETE" and paging["status"] != "ABSENT")
                or not payment_completeness.confirmed(json.loads(result.fields[payment_completeness.FIELD]),
                                                      result.fields, result.issue_date, [])):
            return False
        # The marker values, months, every billed and paid cell, totals and the
        # underlying proof still have to match. Never trust a correction in the text layer.
        paging.pop("marker_confidences")
    if "숫자형식교정" in left:
        return False
    right.pop("숫자형식교정", None)
    return left == right


def _viewing_notice(text, pages):
    """A visible NHIS viewing-only notice is a hold even when absent in the text layer."""
    from . import pdftext

    mark = getattr(pdftext, "mark_viewing_copy", None)
    if (not mark or text.detected_doc_type not in (DocType.NHIS_ACQUISITION_LOSS,
            DocType.NHIS_QUALIFICATION, DocType.NHIS_PAYMENT) or not _all_pages_read(text, pages)):
        return False
    for _, read in pages:
        for word in read.words:
            label = "".join(word.text.split())
            if (MIN_CONFIDENCE <= word.confidence <= 1 and "증명" in label
                    and re.search(r"열람용이.{0,12}법적.{0,4}효력.{0,4}없", label)):
                mark(text, "열람용")
                return True
    return False


def _viewing_payment_check(text, path, pages):
    """Compare amounts for an officer without inferring a missing membership type."""
    from engine_v2.extractors import payment_completeness as table

    if (text.detected_doc_type != DocType.NHIS_PAYMENT
            or text.fields.get("판독검증실패") != "insurance_type_found"
            or text.fields.get("가입구분") or not text.fields.get("성명") or not text.fields.get("생년월일")
            or not MIN_CONFIDENCE <= text.confidence <= 1 or text.fallback_reason
            or not table.confirmed(json.loads(text.fields.get(table.FIELD, "null")), text.fields, text.issue_date, [])):
        return
    for dpi in (250, 320):
        if dpi != 250:
            pages = localocr.rendered_ocr_pages(path, "own", dpi=dpi)
        if not _viewing_notice(text, pages):
            return
        visible = localocr.LocalOcr()._from_ocr_pages(pages, [pages[0][0]], path, "own", retry=False)
        if (not visible or visible.detected_doc_type != text.detected_doc_type
                or not MIN_CONFIDENCE <= visible.confidence <= 1 or visible.fallback_reason
                or visible.issue_date != text.issue_date or visible.page_count != 1
                or visible.is_encrypted or visible.is_screen_capture
                or visible.fields.get("판독검증실패") != "insurance_type_found"
                or not table.confirmed(json.loads(visible.fields.get(table.FIELD, "null")),
                                       visible.fields, visible.issue_date, [])):
            return
        for key in ("성명", "생년월일", "발급일", *table.FINANCIAL_FIELDS):
            if visible.fields.get(key) != text.fields.get(key):
                return
    text.payment_retry_note = ("열람용 납부확인서의 월별 금액과 합계는 두 번의 화면 판독과 글자층에서 일치합니다. "
                               "직장·지역 가입 구분과 제출용 원본을 확인해 주세요.")


def _viewing_history(text, path, initial):
    """Verify printed history separately from the viewing-only review decision."""
    if text.detected_doc_type != DocType.NHIS_ACQUISITION_LOSS or text.page_count != 1:
        return None
    # The first pass may have missed the issue stamp, but a conflicting
    # identity or history must never trigger a search for a better match.
    first = localocr.LocalOcr()._from_ocr_pages(initial, [initial[0][0]], path, "own", retry=False)
    if (not first or first.detected_doc_type != text.detected_doc_type
            or first.is_encrypted or first.is_screen_capture or first.fallback_reason
            or (first.issue_date and first.issue_date != text.issue_date)
            or any(first.fields.get(key) and first.fields[key] != text.fields.get(key)
                   for key in ("성명", "생년월일", "발급일", "취득일", "가입구분"))):
        return None
    # Coverage is derived from the issue date. Compare the actual rows
    # instead of an unknown coverage status when that date was unreadable.
    raw = _facts(first.fields).get("자격이력자료", {})
    expected = _facts(text.fields).get("자격이력자료", {})
    if (not raw.get("rows") or raw["rows"] != expected.get("rows")
            or raw.get("period") != expected.get("period")):
        return None
    for dpi in (250, 320):
        pages = localocr.rendered_ocr_pages(path, "own", dpi=dpi)
        if not _viewing_notice(text, pages):
            return None
        visible = localocr.LocalOcr()._from_ocr_pages(pages, [pages[0][0]], path, "own", retry=False)
        if (not _complete(visible, viewing=True) or visible.detected_doc_type != text.detected_doc_type
                or visible.page_count != 1 or visible.issue_date != text.issue_date
                or visible.fields.get("열람용표시") != "있음" or not visible.fields.get("성명")
                or visible.fields.get("양식판독상태") != "완전" or not _same_form_fields(text, visible)):
            return None
    return visible


def _match_form(text, path):
    pages = localocr.rendered_ocr_pages(path, "own")
    if not _all_pages_read(text, pages):
        return None
    if _viewing_notice(text, pages):
        return _viewing_history(text, path, pages)
    _reread_cells(path, pages, text.detected_doc_type)
    result = localocr.LocalOcr()._from_ocr_pages(pages, [p for p, _ in pages], path, "own", retry=False)
    if (not _complete(result) or result.detected_doc_type != text.detected_doc_type
            or result.issue_date != text.issue_date or result.page_count != text.page_count
            or not result.fields.get("성명")
            or (text.detected_doc_type in _FORMS and result.fields.get("양식판독상태") != "완전")
            or not _same_form_fields(text, result)):
        return _retry_nhis(text, path, result, raw_pages=pages)
    return result


def corroborate(text: OcrResult, file_path: str, *, rendered=None) -> OcrResult:
    """A check failure cannot erase an existing finding or fall through to PASS."""
    from engine_v2.pipeline.limits import MAX_OCR_PAGES
    path = Path(file_path)
    if (text.engine != "pdftext" or not 1 <= text.page_count <= MAX_OCR_PAGES
            or path.suffix.lower() != ".pdf" or not path.is_file()
            or text.detected_doc_type not in _FORMS | _JOB | {DocType.RESIDENT_ABSTRACT}):
        return text
    try:
        if localocr.engine_decision()[0] != "own":
            return text
        if any(kinds & {"ignore-text", localocr._CLIPPED_TEXT} or "fill-text" not in kinds
               for kinds in localocr._page_draw_kinds(path)):
            return text
        if not _complete(text, allow_header_date=text.detected_doc_type == DocType.RESIDENT_ABSTRACT):
            from . import pdftext
            # Officer diagnostics only. Never promote an incomplete form.
            if (text.page_count == 1 and text.detected_doc_type in (
                    DocType.NHIS_PAYMENT, DocType.NHIS_ACQUISITION_LOSS, DocType.NHIS_QUALIFICATION)
                    and hasattr(pdftext, "mark_viewing_copy")
                    and not text.fields.get("열람용표시") and not text.is_encrypted
                    and not text.is_screen_capture and text.fields.get("판독검증실패")):
                pages = localocr.rendered_ocr_pages(path, "own", dpi=250)
                if _viewing_notice(text, pages):
                    _viewing_payment_check(text, path, pages)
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
