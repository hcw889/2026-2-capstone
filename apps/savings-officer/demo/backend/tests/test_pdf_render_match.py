"""A render match is fresh, local and complete, and never overrides other checks."""
from datetime import date
from types import SimpleNamespace

import pytest

from demo.backend.ocr import localocr, pdftext, read_document, render_match
from demo.backend.rules.doc_check import check_document
from demo.backend.tests.test_nonresident_text_pdf import pdf, requirement, stored
from demo.backend.tests.test_portal_uploads import client  # noqa: F401 (fixture)
from demo.backend.api.common import document_fact
from demo.backend.api.officer import _document_view
from demo.backend.engine_adapter import to_engine_documents
from engine_v2.extractors import resident_abstract
from engine_v2.pipeline.preprocess import PageSource
from engine_v2.pipeline.text_layer_trust import RENDER_MATCH, source_reason, unverified_text_reason


@pytest.mark.parametrize("birth", ["1999-1-2", "1999년 1월 2일", "1999.01.02", "19990102"])
def test_applicant_birth_preserves_component_boundaries(birth):
    assert pdftext.extract_applicant(f"신청인: 가상인 ({birth})") == ("가상인", date(1999, 1, 2))


def test_spaced_date_in_one_cell():
    assert resident_abstract._history_date("2 0 0 5 - 0 3 - 0 2") == date(2005, 3, 2)
    assert resident_abstract._history_date("2 0 0 5 - 0 2 - 3 1") is None
    assert resident_abstract._history_date("2005-03-02 2006-02-01") is None
    assert pdftext.extract_applicant("신청인: 가상인 (1999-2-29)") is None


def test_split_header_date_requires_one_complete_right_hand_date():
    def header(*tokens):
        line = [SimpleNamespace(text=t, cy=12, x0=55 + i * 5, conf=.95) for i, t in enumerate(tokens)]
        return resident_abstract._parse_header([line])["issue"]

    assert header("2026년", "03월", "03일") == date(2026, 3, 3)
    assert header("2026년", "02월", "30일") is None
    assert header("2026년", "03월", "03일", "기준") is None
    assert pdftext.extract_applicant("신청인: 가상인 (1999-01-011)") is None


def _mock_render(monkeypatch, *, change=None):
    # Feed the extractor independent OCR words, never a precomputed PASS.
    def pages(path, engine):
        if change == "error":
            raise RuntimeError("no inference")
        if change == "missing":
            return []
        reads = localocr._text_layer_pages(path)
        for page, result in reads:
            if change != "text":
                page.source = PageSource.RENDER
            result.engine = "own"
            if change == "date":
                for word in result.words:
                    word.text = word.text.replace("2026-10-01", "2026-10-02")
            if change == "low":
                for word in result.words:
                    word.confidence = .2
        return reads
    monkeypatch.setenv("ENGINE_V2_OCR", "own")
    monkeypatch.setattr(localocr, "rendered_ocr_pages", pages)


@pytest.mark.parametrize("change", [None, "missing", "date", "low", "error", "text"])
def test_match_flows_through_storage_and_reuse(change, monkeypatch, tmp_path):
    _mock_render(monkeypatch, change=change)
    ocr = read_document(str(pdf(tmp_path / "FAKE.pdf")))
    verdict = check_document(requirement(), ocr)
    matched = change is None
    assert verdict.status == ("PASS" if matched else "NEEDS_REVIEW")
    row = stored(ocr, verdict.status)
    assert (_document_view(row, {})["ocr_fallback_reason"] == RENDER_MATCH) == matched
    doc = to_engine_documents([document_fact(row)], [requirement()])[0]
    assert doc.required_evidence_review == (not matched)


def test_only_exact_render_provenance_qualifies():
    for tier, engine, reason in (("pdftext", "own", RENDER_MATCH), ("localocr", "pdftext", RENDER_MATCH),
                                 ("localocr", "own", RENDER_MATCH + " / PDF_TEXT_UNVERIFIED")):
        assert unverified_text_reason(source_reason("면접확인서", tier, engine, reason))
    assert not render_match._all_pages_read(SimpleNamespace(page_count=1), [])


@pytest.mark.parametrize("value,score,expected", [
    ("990101-1234567", .99, "990101-1******"),
    ("990102-1234567", .99, "990101"),
    ("990101-1234567", .5, "990101"),
    ("990101", .99, "990101"),
])
def test_truncated_birth_cell_needs_independent_masked_read(monkeypatch, value, score, expected):
    from demo.backend.ocr.base import BBox
    from engine_v2.pipeline.ocr import OcrWord

    box = BBox(0, 10, 10, 70, 20)
    word = OcrWord("990101", .95, (42, 42, 150, 83))
    read = SimpleNamespace(words=[word])
    monkeypatch.setattr(render_match, "_read_clip", lambda *args: (value, score))
    render_match._reread_birth_cell(None, read, box)
    assert word.text == expected
    assert word.confidence == .95


@pytest.mark.parametrize("marker,status", [
    ("", "PASS"), ("1 / 1", "PASS"), ("1 / 3", "FAIL"), ("1/", "NEEDS_REVIEW"),
])
def test_numbering_only_required_when_present(tmp_path, monkeypatch, marker, status):
    from demo.backend.tests.test_text_abstract_completeness import _one_page, _pdf, _verdict, PROGRAM_CODES

    _mock_render(monkeypatch)
    path = _pdf(tmp_path / "FAKE-pages.pdf", _one_page(marker))
    for program in PROGRAM_CODES:
        ocr, verdict = _verdict(path, program)
        assert verdict.status == status
        if not marker:
            assert "쪽표기자료" not in ocr.fields
            assert "판독검증실패" not in ocr.fields
        if status == "FAIL":
            assert "PAGES_INCOMPLETE" in {f.code for f in verdict.findings}


def test_unmarked_layer_cannot_override_a_visible_total(tmp_path, monkeypatch):
    from demo.backend.tests.test_text_abstract_completeness import _one_page, _pdf, _verdict, PROGRAM_CODES

    plain = _pdf(tmp_path / "FAKE-plain.pdf", _one_page(""))
    numbered = _pdf(tmp_path / "FAKE-numbered.pdf", _one_page("1/3"))
    _mock_render(monkeypatch)
    render = localocr.rendered_ocr_pages
    monkeypatch.setattr(localocr, "rendered_ocr_pages", lambda path, engine: render(numbered, engine))
    assert _verdict(plain, PROGRAM_CODES[0])[1].status == "NEEDS_REVIEW"


def test_repeated_birth_and_spaced_cells_must_be_read_on_each_page(monkeypatch, tmp_path):
    from demo.backend.tests.test_text_abstract_completeness import _pdf, _three_pages, _verdict, PROGRAM_CODES

    _mock_render(monkeypatch)
    path = _pdf(tmp_path / "FAKE-multi.pdf", _three_pages())
    render = localocr.rendered_ocr_pages
    cropped = []

    def first_pass(path, engine):
        pages = render(path, engine)
        for pg, read in pages:
            for word in read.words:
                if word.text.startswith("990101-"):
                    word.text = "9 9 0 1 0 1"
                elif word.text == "3/3":
                    word.text = "3 1 3"
                elif word.text == "1/3" or word.text == "2021-03-02":
                    word.confidence = .84
                elif word.text == "10" and word.bbox_px[0] < .115 * pg.pixel_size[0]:
                    word.text = "1 0"
        return pages

    def reread(page, clip):
        # The fake line recognizer gets only the actual crop, no expected value.
        value = page.get_text("text", clip=clip).strip().splitlines()[0]
        cropped.append((page.number, "".join(value.split())))
        return value, .96

    monkeypatch.setattr(localocr, "rendered_ocr_pages", first_pass)
    monkeypatch.setattr(render_match, "_read_clip", reread)
    ocr, verdict = _verdict(path, PROGRAM_CODES[0])
    assert verdict.status == "PASS"
    assert ocr.fallback_reason == RENDER_MATCH
    assert {(0, "1/3"), (2, "3/3"), (2, "10"), (1, "2021-03-02")} <= set(cropped)
    assert {page for page, value in cropped if value.startswith("990101-")} == {0, 1, 2}
    assert "990101-1234567" not in str(ocr)


@pytest.mark.parametrize("recheck", [("3/3", .84), ("3/4", .99), ("313", .99)])
def test_unconfirmed_third_page_keeps_officer_only_reason(monkeypatch, tmp_path, recheck):
    from demo.backend.tests.test_text_abstract_completeness import _pdf, _three_pages, _verdict, PROGRAM_CODES

    _mock_render(monkeypatch)
    path = _pdf(tmp_path / "FAKE-multi.pdf", _three_pages())
    render = localocr.rendered_ocr_pages

    def first_pass(path, engine):
        pages = render(path, engine)
        for word in pages[2][1].words:
            if word.text == "3/3":
                word.text = "3 1 3"
        return pages

    monkeypatch.setattr(localocr, "rendered_ocr_pages", first_pass)
    monkeypatch.setattr(render_match, "_read_clip", lambda *args: recheck)
    ocr, verdict = _verdict(path, PROGRAM_CODES[0])
    assert verdict.status == "NEEDS_REVIEW"
    assert "3쪽" in ocr.quality_note and "쪽번호" in ocr.quality_note
    assert "누락" not in ocr.quality_note and "가상인" not in ocr.quality_note


def test_split_change_notice_is_not_part_of_previous_address(tmp_path):
    from demo.backend.tests.test_text_abstract_completeness import _pdf, _three_pages

    path = _pdf(tmp_path / "FAKE-notes.pdf", _three_pages())
    ex = resident_abstract.extract(localocr._text_layer_pages(path))
    rows = {entry.no: entry for entry in ex.history}
    assert "주소변경]" not in rows[7].address_text
    assert "변경]" not in rows[9].address_text
    assert rows[9].notes[0].endswith("주소변경]")
    assert rows[11].notes[0].endswith("변경]")


def test_page_diagnostic_is_only_returned_to_officer(client, monkeypatch, tmp_path):
    from demo.backend import models
    from demo.backend.tests.test_portal_uploads import new_app, upload
    from demo.backend.tests.test_text_abstract_completeness import _pdf, _three_pages, sample

    monkeypatch.setenv("ENGINE_V2_OCR", "own")
    pages = _three_pages()
    for word in pages[2][1].words:
        if word.text == "3 / 3":
            word.text = "3 / 4"
    path = _pdf(tmp_path / "FAKE-unclear-total.pdf", pages)
    application = new_app(client, name=sample.NAME, birth=sample.BIRTH)
    data, _ = upload(client, application, path, "resident_abstract")
    assert data["status"] == "UPLOADED"
    assert "quality_note" not in str(data) and "3쪽" not in str(data)
    with models.get_session() as session:
        row = session.get(models.Document, data["document_id"])
        view = _document_view(row, {})
    assert view["status"] == "NEEDS_REVIEW"
    note = view["ocr_quality_note"]
    assert "3쪽" in note and "쪽번호" in note
    assert sample.NAME not in note and sample.BIRTH not in note


@pytest.mark.parametrize("before,after,reason", [
    ("3/3", "3/4", "쪽번호"),
    ("2021-03-02", "2021-03-03", "주소이력"),
])
def test_valid_conflict_is_not_replaced_by_text_layer(tmp_path, monkeypatch, before, after, reason):
    from demo.backend.tests.test_text_abstract_completeness import _pdf, _three_pages, _verdict, PROGRAM_CODES

    _mock_render(monkeypatch)
    render = localocr.rendered_ocr_pages

    def disagree(path, engine):
        pages = render(path, engine)
        for _, read in pages:
            for word in read.words:
                if word.text == before:
                    word.text, word.confidence = after, .84
        return pages

    monkeypatch.setattr(localocr, "rendered_ocr_pages", disagree)
    monkeypatch.setattr(render_match, "_read_clip", lambda *args: pytest.fail("conflicting value retried"))
    path = _pdf(tmp_path / "FAKE-conflict.pdf", _three_pages())
    ocr, verdict = _verdict(path, PROGRAM_CODES[0])
    assert verdict.status == "NEEDS_REVIEW"
    assert reason in ocr.quality_note and ocr.fallback_reason != RENDER_MATCH


@pytest.mark.parametrize("retry,score,expected", [
    ("보수외", .99, "보수외"), ("보수외", .72, "본수왼"), ("보수", .99, "본수왼"),
    ("12345", .99, "본수왼"),
])
def test_scan_header_retry_only_replaces_confirmed_label(monkeypatch, retry, score, expected):
    import cv2
    import numpy as np
    from demo.backend.rules.doc_types import DocType
    from engine_v2.pipeline.ocr import own, OcrResult, OcrWord

    png = cv2.imencode(".png", np.full((200, 300), 255, np.uint8))[1].tobytes()
    page = SimpleNamespace(png=png, pixel_size=(300, 200))
    words = [OcrWord("본수왼", .76, (30, 30, 100, 55)), OcrWord("소득월액", 1, (30, 55, 100, 81)),
             OcrWord("123", .5, (30, 85, 100, 108)), OcrWord("본수왼", .5, (180, 30, 250, 55))]
    monkeypatch.setattr(own, "sessions", lambda: (None, None, None))
    monkeypatch.setattr(own, "recognize_line", lambda *args: (retry, score))
    localocr._retry_scan_labels([(page, OcrResult("own", words))], DocType.NHIS_PAYMENT)
    assert [w.text for w in words] == [expected, "소득월액", "123", "본수왼"]


def test_issuer_crop_separates_stamp_and_date(monkeypatch):
    import cv2
    import numpy as np
    from demo.backend.rules.doc_types import DocType
    from engine_v2.pipeline.ocr import own, OcrResult, OcrWord
    from engine_v2.extractors.nhis_forms import confirmation_issue_date

    png = cv2.imencode(".png", np.full((1753, 1240), 255, np.uint8))[1].tobytes()
    page = SimpleNamespace(png=png, pixel_size=(1240, 1753), page=0)
    read = OcrResult("own", [OcrWord("위와 같이 확인합니다", .99, (434, 1129, 802, 1151)),
                             OcrWord("2026 년03월 03일", .96, (528, 1174, 703, 1200)),
                             OcrWord("국민건강보험공단이사장가상", .95, (445, 1189, 871, 1297))])
    monkeypatch.setattr(own, "sessions", lambda: (None, None, None))
    monkeypatch.setattr(own, "recognize_line", lambda *args: ("국민건강보험공단이사장", .99))
    localocr._retry_scan_labels([(page, read)], DocType.NHIS_QUALIFICATION)
    assert confirmation_issue_date(page, read)[0] == date(2026, 3, 3)


def test_four_insurance_rows_must_precede_footer_without_bullet():
    from engine_v2.extractors.insurance_4 import _portal_body, INSURANCE_NAMES
    rows = [[SimpleNamespace(text=name, cy=35+i*4)] for i, name in enumerate(INSURANCE_NAMES)]
    footer = [SimpleNamespace(text="위와 같이 국민연금 가입내역을 확인합니다.", cy=60)]
    assert _portal_body(rows + [footer], 30) == rows
    assert _portal_body(rows[:-1] + [footer], 30) == rows[:-1] + [footer]
    ordinary = [SimpleNamespace(text="보험료 기준 변경", cy=60)]
    assert _portal_body(rows + [ordinary], 30) == rows + [ordinary]


def _print_pages():
    from engine_v2.tests.p2_resident_samples import resident
    pages = resident()
    for page, read in pages:
        for word in read.words:
            word.confidence = .99
    return pages


@pytest.mark.parametrize("defect", ["none", "missing", "ordinal", "address", "date", "tail", "gap",
                                     "weak", "reordered", "duplicate", "source", "name", "unsupported"])
def test_embedded_print_needs_complete_matching_composite(defect, tmp_path, monkeypatch):
    from copy import deepcopy
    from demo.backend.rules.doc_types import DocType
    from demo.backend.rules.required_docs import DocRequirement
    from engine_v2.schemas.models import DocType as Type
    from engine_v2.pipeline.text_layer_trust import SCAN_MATCH
    from engine_v2.tests.p2_resident_samples import damage

    original = _print_pages()
    visible = deepcopy(original)
    for page, read in visible:
        page.source = PageSource.RENDER
    if defect == "missing":
        visible.pop()
    elif defect == "ordinal":
        damage(visible, "middle")
    elif defect == "reordered":
        visible.reverse()
    elif defect == "duplicate":
        visible[-1] = visible[0]
    elif defect == "source":
        visible[0][0].source = PageSource.TEXT_LAYER
    elif defect == "name":
        for _, read in visible:
            for w in read.words:
                w.text = w.text.replace("가상인", "가상둘")
    elif defect in ("address", "date"):
        for w in visible[0][1].words:
            w.text = (w.text.replace("효자동", "가상동") if defect == "address"
                      else w.text.replace("2015-02-20", "2015-02-21"))
    elif defect in ("weak", "tail", "gap"):
        for pages in (original, visible):
            words = pages[-1][1].words
            marker = next(w for w in words if "여백" in w.text)
            if defect == "tail":
                words.remove(marker)
            elif defect == "gap":
                x, y, right, bottom = marker.bbox_px
                marker.bbox_px = (x, y + 140, right, bottom + 140)
            else:
                marker.confidence = .4
    monkeypatch.setattr(render_match, "_print_scan", lambda path, pages: defect != "unsupported")
    monkeypatch.setattr(localocr, "rendered_ocr_pages", lambda *args, **kwargs: visible)
    first = localocr._from_resident(resident_abstract.extract(original), original, resident_abstract,
                                    Type, DocType.RESIDENT_ABSTRACT)
    first.engine = "own"
    result = render_match.corroborate_scan(first, tmp_path / "FAKE.pdf", original)
    req = DocRequirement("resident_abstract", DocType.RESIDENT_ABSTRACT, "초본", check_declared_date=False)
    verdict = check_document(req, result)
    assert first.fields["전입일"] == "불확실"
    if defect == "none":
        assert result.fallback_reason == SCAN_MATCH
        assert result.fields["전입일"] == "2023-08-30"
        assert verdict.status == "PASS"
    else:
        assert result is first and verdict.status != "PASS"
        if defect in ("missing", "address", "unsupported"):
            assert "초본 대조 중" in result.quality_note
            assert "효자동" not in result.quality_note and "가상동" not in result.quality_note
        if defect == "unsupported":
            assert "인쇄 형식" in result.quality_note


@pytest.mark.parametrize("extra,blocked", [("", False), ("123", True), ("210mmx297m", True)])
def test_paper_size_exception_excludes_no_other_hidden_text(tmp_path, extra, blocked):
    import pymupdf
    path = tmp_path / "FAKE-print.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((475, 800), "210mmx297mm", fontsize=8, color=(1, 1, 1))
        if extra:
            page.insert_text((475, 818), extra, fontsize=8, color=(1, 1, 1))
        doc.save(path)
    assert localocr.unshown_text_pages(path) == [0]
    assert bool(localocr.unshown_text_pages(path, matched_form=render_match.DocType.NHIS_PAYMENT)) is blocked


def test_raster_only_low_confidence_is_not_a_missing_pdf_source(tmp_path):
    import pymupdf
    from demo.backend.ocr.base import OcrResult
    from demo.backend.rules.doc_types import DocType
    from demo.backend.rules.ocr_trust import unverified_ocr
    from engine_v2.pipeline.text_layer_trust import mark_text_pdf, RASTER_ONLY
    path = tmp_path / "FAKE-raster.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path)
    r = OcrResult(detected_doc_type=DocType.NHIS_QUALIFICATION, engine="own", tier="localocr", confidence=.4)
    mark_text_pdf(r, path)
    assert r.fallback_reason == RASTER_ONLY
    assert unverified_ocr(r.confidence, r.fallback_reason)


def _calendar():
    from engine_v2.tests.nhis_form_samples import coordinate_page
    cells = [(5, 10, "사업장명칭 납부자번호"), (5, 16, "월별 고지금액 납부금액"),
             (10, 22, "보수외 소득월액 " * 4)]
    for n in range(1, 15):
        y = 30 + 2 * n
        label = f"{n}월" if n <= 12 else "연말정산" if n == 13 else "합계"
        cells.append((10, y, label))
        for col in range(4 if n == 13 else 8):
            value = (100 if n == 12 or n == 14 else 0) if col in (0, 4) else 0
            cells.append((20 + 9 * col, y, str(value)))
    return [coordinate_page(cells)]


@pytest.mark.parametrize("damage", ["month", "amount", "missing", "total", "settlement", "weak", "zero"])
def test_printed_calendar_checks_every_cell_and_sum(damage):
    pages = _calendar()
    words = pages[0][1].words
    first = next(i for i, w in enumerate(words) if w.text == "1월")
    if damage == "month":
        words[first].text = "2월"
    elif damage == "amount":
        words[first+1].text = "7"
    elif damage == "missing":
        words.pop(first+1)
    elif damage == "total":
        words[-1].text = "1"
    elif damage == "settlement":
        words[-10].text = "1"
    elif damage == "weak":
        words[-9+1].confidence = .4
    else:
        words[first+1].text = "O"
    assert render_match._annual_table(pages, visible=False) is None
    visible = render_match._annual_table(pages, visible=True)
    if damage == "zero":
        assert visible[0] == render_match._annual_table(_calendar(), visible=False)[0]
        assert visible[1] == {words[first+1].bbox_px}
    else:
        assert visible is None


@pytest.mark.parametrize("label,char,y,allowed", [
    ("국민건강보험공단", "단", 637, True), ("가상지사장", "장", 649, True),
    ("가상지사장", "상", 649, False), ("이가상", "상", 637, False),
    ("가상사업장", "장", 637, False), ("2026.01.01", ".", 614, False),
    ("가나다라마바사아자차.", ".", 614, True), ("가나다라마바사아자차.", "차", 614, False),
    ("이사장", "장", 550, False), ("100,000", "0", 637, False),
])
def test_seal_exceptions_require_matched_form_and_issuer_position(label, char, y, allowed):
    import pymupdf
    page = SimpleNamespace(rect=pymupdf.Rect(0, 0, 595, 842), rotation=0)
    seals = [pymupdf.Rect(x, 623, x + 45, 668) for x in (112, 242, 375, 507)]
    box = pymupdf.Rect(280, y, 288, y + 11)
    span = {"chars": [{"c": c} for c in label]}
    kind = render_match.DocType.INSURANCE_4
    assert localocr._print_decoration(kind, page, span, char, box, seals) is allowed
    assert not localocr._print_decoration(None, page, span, char, box, seals)
    assert not localocr._print_decoration(kind, page, span, char, box, seals[:3])
    assert not localocr._print_decoration(kind, page, span, char, box + (35, 0, 35, 0), seals)


@pytest.mark.parametrize("defect", ["none", "complete", "name", "date", "members", "second", "weak"])
def test_qualification_retry_requires_incomplete_first_read_and_full_second_match(monkeypatch, defect):
    from dataclasses import replace
    from demo.backend.ocr.base import OcrResult
    fields = {"성명": "가상인", "가구원수": "1", "양식판독상태": "완전"}
    text = OcrResult(detected_doc_type=render_match.DocType.NHIS_QUALIFICATION, confidence=.95,
                     issue_date=date(2026, 3, 3), fields=fields)
    initial = replace(text, fields={"성명": "가상인", "양식판독상태": "불완전"})
    second = replace(text, fields=dict(fields))
    if defect == "complete":
        initial.fields["양식판독상태"] = "완전"
    elif defect == "name":
        initial.fields["성명"] = "가상둘"
    elif defect == "date":
        initial.issue_date = date(2026, 3, 4)
    elif defect == "members":
        initial.fields["가구원수"] = "3"
    elif defect == "second":
        second.fields["가구원수"] = "2"
    elif defect == "weak":
        second.confidence = .4
    pages = [(SimpleNamespace(page=0, source=PageSource.RENDER),
              SimpleNamespace(engine="own", words=[1], error=None))]
    monkeypatch.setattr(render_match, "_nhis_print", lambda *_: pages)
    monkeypatch.setattr(localocr.LocalOcr, "_from_ocr_pages", lambda *args, **kwargs: second)
    assert render_match._retry_nhis(text, None, initial) is (second if defect == "none" else None)


@pytest.mark.parametrize("defect", ["none", "boundary", "old", "different", "missing", "duplicate", "weak"])
def test_print_interior_report_requires_independent_chronology(monkeypatch, tmp_path, defect):
    from copy import deepcopy
    from engine_v2.schemas.models import DocType as Type
    from engine_v2.pipeline.text_layer_trust import SCAN_MATCH
    from engine_v2.tests.test_resident_abstract import wd

    original = _print_pages()
    # Synthetic historical row 2. The two surrounding addresses are in the
    # same province unless this is the boundary counterexample.
    if defect != "boundary":
        for w in original[0][1].words:
            w.text = w.text.replace("전라북도 전주시 완산구 효자동", "서울특별시 관악구 신림동")
    original[0][1].words.append(wd(54.3, 37.8, "2008-01-12" if defect != "old" else "2008-02-12", 1., 9))
    if defect == "duplicate":
        original[1][1].words.append(wd(54.3, 30.4, "2022-01-04", 1., 9))
    visible = deepcopy(original)
    for page, read in visible:
        page.source = PageSource.RENDER
    if defect == "missing":
        visible.pop()
    elif defect == "different":
        visible[0][1].words[-1].text = "2008-01-13"
    elif defect == "weak":
        for pages in (original, visible):
            pages[0][1].words[-1].confidence = .3
    monkeypatch.setattr(render_match, "_print_scan", lambda path, pages: True)
    monkeypatch.setattr(localocr, "rendered_ocr_pages", lambda *args, **kwargs: visible)
    first = localocr._from_resident(resident_abstract.extract(original), original, resident_abstract,
                                    Type, render_match.DocType.RESIDENT_ABSTRACT)
    assert first.fields["판독검증실패"] == "occurred_before_reported"
    result = render_match.corroborate_scan(first, tmp_path / "FAKE.pdf", original)
    if defect == "none":
        assert result.fallback_reason == SCAN_MATCH
        assert result.fields["전입일"] == "2023-08-30"
        assert "신고일" in result.quality_note
    else:
        assert result is first


@pytest.mark.parametrize("defect", ["none", "date", "employer", "document", "row"])
def test_scanned_history_must_agree_before_and_after_cleanup(defect):
    from engine_v2.tests.nhis_form_samples import coordinate_page, acquisition_cells
    original = acquisition_cells()
    if defect == "row":
        original = [c for c in original if c[1] != 47]
    else:
        changes = {"date": ((43, 72), "2026.03.02"), "employer": ((33, 37), "가짜회사"),
                   "document": ((10, 8), "발급번호 : G111111111111111111")}
        if defect in changes:
            pos, value = changes[defect]
            original = [(x, y, value if (x, y) == pos else t) for x, y, t in original]
    assert render_match._scan_acquisition_agrees(
        [coordinate_page(original)], [coordinate_page()], date(2026, 3, 3)) is (defect == "none")


@pytest.mark.parametrize("defect", ["none", "different", "missing", "folio", "changed_total", "added", "damaged"])
def test_scanned_calendar_keeps_original_values_and_all_totals(defect, monkeypatch):
    from copy import deepcopy
    import json
    from engine_v2.extractors import payment_completeness, payment_paging, payment_period

    months = [f"2025-{m:02d}" for m in range(1, 13)]
    fields = {
        payment_paging.FIELD: json.dumps({"markers": [[1, 1]], "status": "READABLE", "marker_confidences": [.97]}),
        payment_period.FIELD: json.dumps({"period": [months[0], months[-1]], "status": "READABLE"}),
        payment_completeness.FIELD: "{}",
        "월별고지금액": json.dumps({m: "100" if m == months[-1] else "0" for m in months}),
        "월별장기요양보험료": json.dumps(dict.fromkeys(months, "0")),
        "월별보수외소득월액_건강": json.dumps(dict.fromkeys(months, "0")),
    }
    first = SimpleNamespace(fields=fields, issue_date=date(2026, 3, 3))
    candidate = deepcopy(first)
    raw, clean = _calendar(), _calendar()
    if defect == "different":
        first.fields["월별고지금액"] = "{}"
    elif defect == "missing":
        clean[0][1].words.pop()
    elif defect == "folio":
        first.fields[payment_paging.FIELD] = fields[payment_paging.FIELD].replace("[1, 1]", "[1, 2]")
    elif defect == "changed_total":
        raw[0][1].words[-4].text = "999"
    elif defect == "added":
        raw[0][1].words[-4].text = "0"
    elif defect == "damaged":
        clean[0][1].words[-1].text = "O"
    monkeypatch.setattr(payment_completeness, "confirmed", lambda *args: True)
    assert render_match._scan_payment_agrees(first, candidate, raw, clean) is (defect == "none")


@pytest.mark.parametrize("proof", [None, "납부쪽표기자료", "납부표완전성자료"])
def test_no_raster_payment_retry_without_both_proofs(proof, tmp_path, monkeypatch):
    from demo.backend.ocr.base import OcrResult

    fields = {"성명": "가상인", "생년월일": "1999-01-01", "판독검증실패": "paid_total_matches"}
    if proof:
        fields[proof] = "{}"
    first = OcrResult(detected_doc_type=render_match.DocType.NHIS_PAYMENT, confidence=.4, fields=fields)
    pages = [(SimpleNamespace(page=0, source=PageSource.RENDER),
              SimpleNamespace(engine="own", words=[1], error=None))]
    monkeypatch.setattr(localocr, "_page_draw_kinds", lambda _: pytest.fail("no billing proof"))
    assert render_match.retry_raster_nhis(first, tmp_path / "FAKE.pdf", pages) is first


@pytest.mark.parametrize("defect", [
    "none", "embedded_zero", "paid_ok", "two_missing", "nonzero", "conflict", "weak_cell", "weak_crop",
    "padded_zero", "crop_letter",
    "crop_nonzero", "crop_error", "different_name", "missing_row", "month_label", "changed_care",
    "low_amount_guard", "wrong_period", "extra_failure", "header", "strong_digit", "weak_digit",
    "multi_letters", "multi_blank", "multi_digit", "multi_crop", "multi_shift", "multi_limit",
    "multi_care", "multi_outside", "multi_outside_conflict", "retry_failed", "bad_paid_cell",
])
def test_recover_one_billing_zero_only_after_both_reads_agree(defect, monkeypatch, tmp_path):
    import json
    import pymupdf
    from dataclasses import replace
    from demo.backend.ocr.base import OcrResult
    from engine_v2.extractors import payment_completeness, payment_paging, payment_period

    path = tmp_path / "FAKE-payment.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.draw_rect(pymupdf.Rect(20, 30, 100, 60))
        pdf.save(path)
    months = [f"2025-{n:02d}" for n in range(1, 13)]
    billed = {m: "100" if m == months[-1] else "0" for m in months}
    fields = {
        "성명": "가상시험", "생년월일": "1999-01-01", "가입구분": "직장",
        "월별고지금액": json.dumps(billed),
        "월별장기요양보험료": json.dumps(dict.fromkeys(months, "0")),
        "월별보수외소득월액_건강": json.dumps(dict.fromkeys(months, "0")),
        payment_paging.FIELD: json.dumps({"markers": [[1, 1]], "status": "READABLE", "marker_confidences": [.96]}),
        payment_period.FIELD: json.dumps({"period": [months[0], months[-1]], "status": "READABLE"}),
        payment_completeness.FIELD: "{}",
    }
    result = OcrResult(render_match.DocType.NHIS_PAYMENT, confidence=.9, issue_date=date(2026, 3, 3),
                       fields=fields, tier="localocr", engine="own")
    billed.pop(months[-1] if defect == "nonzero" else months[0])
    if defect.startswith("multi_"):
        for month in months[1:7 if defect == "multi_limit" else 6]:
            billed.pop(month)
    if defect == "two_missing":
        billed.pop(months[1])
    if defect == "conflict":
        billed[months[1]] = "50"
    failed = "monthly_amounts_numeric, monthly_total_matches, paid_total_matches"
    if defect == "paid_ok":
        failed = "monthly_amounts_numeric, monthly_total_matches"
    first = replace(result, confidence=.4, fields={**fields, "판독검증실패": failed,
                                                 "월별고지금액": json.dumps(billed)})
    original, cleaned = _calendar(), _calendar()
    for page, read in (original[0], cleaned[0]):
        page.source, read.engine = PageSource.RENDER, "own"
    if defect == "embedded_zero":
        original[0][0].source = PageSource.EMBEDDED
        monkeypatch.setattr(render_match, "_embedded_payment_page", lambda *_: True)
    index = next(i for i, w in enumerate(original[0][1].words) if w.text == "1월")
    words = original[0][1].words
    words[index+1].text = "o"
    if defect.startswith("multi_"):
        for n in range(1, 7 if defect == "multi_limit" else 6):
            words[index + n * 9 + 1].text = "O"
        target = words[index+10]
        if defect == "multi_blank":
            words.remove(target)
        if defect == "multi_digit":
            target.text, target.confidence = "2", .3
        if defect == "multi_shift":
            x, y, right, bottom = target.bbox_px
            target.bbox_px = (x+20, y, right+20, bottom)
        if defect in ("multi_care", "multi_outside", "multi_outside_conflict"):
            care = defect == "multi_care"
            key = "월별장기요양보험료" if care else "월별보수외소득월액_건강"
            first.fields[key] = json.dumps(dict.fromkeys(months[1:], "0"))
            words[index + (2 if care else 3)].text = "7" if defect == "multi_outside_conflict" else "o"
    if defect == "weak_cell":
        cleaned[0][1].words[index+1].confidence = .4
    elif defect == "different_name":
        result.fields["성명"] = "가상둘"
    elif defect == "missing_row":
        del words[index:index+9]
    elif defect == "month_label":
        words[index].confidence = .4
    elif defect == "changed_care":
        first.fields["월별장기요양보험료"] = "{}"
    elif defect == "low_amount_guard":
        first.fields["월별고지금액상태"] = "불확실"
    elif defect == "wrong_period":
        first.fields[payment_period.FIELD] = fields[payment_period.FIELD].replace("2025-01", "2025-02")
    elif defect == "extra_failure":
        first.fields["판독검증실패"] += ", page_names_match"
    elif defect == "retry_failed":
        result.fields["판독검증실패"] = "paid_total_matches, PRIVATE_EXCEPTION_TEXT"
    elif defect == "bad_paid_cell":
        cleaned[0][1].words[index+9*4+6].text = "PRIVATE_CELL_TEXT"
    elif defect == "header":
        cleaned[0][1].words[2].text = "보수"
    elif defect in ("strong_digit", "weak_digit"):
        words[index+1].text = "9"
        words[index+1].confidence = .95 if defect == "strong_digit" else .3

    crops = []

    def crop(page, box):
        assert page.number == 0 and not box.is_empty
        crops.append(box)
        if defect == "multi_crop" and len(crops) == 6:
            return "9", .99
        if defect == "padded_zero":
            return ("0", .7) if len(crops) == 1 else ("0", .99)
        if defect == "crop_error":
            raise ValueError("PRIVATE_EXCEPTION_TEXT /storage/private.pdf")
        return {"weak_crop": ("0", .7), "crop_letter": ("O", .99),
                "crop_nonzero": ("1", .99)}.get(defect, ("0", .99))

    monkeypatch.setattr(localocr, "_page_draw_kinds", lambda _: [{"fill-image"}])
    monkeypatch.setattr(render_match, "_nhis_print", lambda *_: cleaned)
    monkeypatch.setattr(render_match, "_reread_cells", lambda *_, **kwargs: None)
    monkeypatch.setattr(localocr.LocalOcr, "_from_ocr_pages", lambda *args, **kwargs: result)
    monkeypatch.setattr(render_match, "_read_clip", crop)
    monkeypatch.setattr(payment_completeness, "confirmed", lambda *args: True)
    before = dict(first.fields)
    checked = render_match.retry_raster_nhis(first, path, original)
    assert first.fields == before
    recovered = defect in {"none", "padded_zero", "embedded_zero", "paid_ok",
                           "multi_letters", "multi_care", "multi_outside"}
    if recovered and defect.startswith("multi_"):
        assert len(crops) == (6 if defect == "multi_letters" else 7)
    assert checked is (result if recovered else first)
    assert len(json.loads(first.fields["월별고지금액"])) < 12
    assert ("0원" in checked.quality_note) is recovered
    note = checked.payment_retry_note
    assert bool(note) is not recovered
    assert not any(raw in note for raw in ("가상", "1999", "PRIVATE_", "storage", "FAKE", "100", "2025"))
    expected = {
        "crop_error": "1월 건강보험료 고지 칸 원본 대조 단계에서 처리 중 오류",
        "multi_crop": "6월 건강보험료 고지 칸 원본 대조",
        "different_name": "발급일·가입자 정보 대조",
        "wrong_period": "쪽 표기와 조회기간 대조",
        "header": "고지·납부 열 머리글 확인",
        "retry_failed": "재판독한 납부금액 합계 검증",
        "bad_paid_cell": "5월 장기요양보험료 납부 금액 판독",
        "multi_limit": "첫 판독의 월별 고지금액과 월 수 확인",
    }
    if defect in expected:
        assert expected[defect] in note
    if defect == "crop_error":
        from demo.backend.api.common import document_dict
        from demo.backend.officer_summary import summary_payload

        doc = stored(checked, "NEEDS_REVIEW")
        doc.doc_type = doc.expected_doc_type = str(checked.detected_doc_type)
        view = _document_view(doc, {})
        assert view["payment_retry_note"] == note
        assert note not in str(document_dict(doc))
        assert note not in str(summary_payload({"documents": [view]}))
        del doc.ocr_json["payment_retry_note"]
        assert _document_view(doc, {})["payment_retry_note"] is None
    if defect == "padded_zero":
        assert len(crops) == 2 and crops[1].contains(crops[0])
    if defect in ("crop_letter", "crop_nonzero"):
        assert len(crops) == 1


@pytest.mark.parametrize("marker", [None, "1/1"])
@pytest.mark.parametrize("change", ["diagnostics", "identity", "month", "proof", "folio", "weak", "text_edit"])
def test_payment_match_ignores_only_verified_diagnostics(marker, change):
    from copy import deepcopy
    import json
    from demo.backend.tests.test_payment_paging import pages, assess
    from engine_v2.extractors import payment_paging, payment_completeness

    text, _ = assess(pages(marker, text=True))
    visible = deepcopy(text)
    visible.fields["숫자형식교정"] = json.dumps([{"row": "3월", "column": 5, "categories": ["digit_lookalike"]}])
    paging = json.loads(visible.fields[payment_paging.FIELD])
    if marker:
        paging["marker_confidences"] = [.99]
    if change == "identity":
        visible.fields["성명"] = "가상다름"
    if change == "month":
        rows = json.loads(visible.fields["월별납부내역"])
        rows[2]["고지"]["건강"] = "1"
        visible.fields["월별납부내역"] = json.dumps(rows)
    if change == "proof":
        proof = json.loads(visible.fields[payment_completeness.FIELD])
        proof["arithmetic_complete"] = False
        visible.fields[payment_completeness.FIELD] = json.dumps(proof)
    if change == "folio":
        paging["markers"] = [[1, 2]]
    if change == "weak":
        paging["marker_confidences"] = [.4]
    if change == "text_edit":
        text.fields["숫자형식교정"] = "unverified"
    visible.fields[payment_paging.FIELD] = json.dumps(paging)
    before = deepcopy(visible.fields)
    assert render_match._same_form_fields(text, visible) is (change == "diagnostics")
    assert visible.fields == before


@pytest.mark.parametrize("change", ["none", "shifted", "overlay", "rotated", "text", "different_image"])
def test_only_aligned_embedded_payment_page_can_retry(tmp_path, change):
    import pymupdf
    from engine_v2.pipeline.preprocess import preprocess

    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=300)
        pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 600), False)
        pixels.clear_with(220)
        page.insert_image(page.rect + (3, 0, 3, 0) if change == "shifted" else page.rect, pixmap=pixels)
        if change == "overlay":
            page.draw_rect((30, 90, 90, 110), fill=(1, 1, 1))
        if change == "rotated":
            page.set_rotation(180)
        if change == "text":
            page.insert_text((50, 99), "0")
        pdf.save(path)
    image = preprocess(path)[0]
    assert image.source == PageSource.EMBEDDED
    if change == "different_image":
        image.image_xref += 100
    pages = [(image, SimpleNamespace(engine="own", error=None, words=[1]))]
    assert render_match._embedded_payment_page(path, pages) is (change == "none")


@pytest.mark.parametrize("first, second, expected", [
    ("0", "0", "0"), ("0", "8", "o"), ("O", "0", "o"), ("", "0", "o"), ("6", "0", "o"),
])
def test_raster_inset_only_rechecks_weak_literal_zero(tmp_path, monkeypatch, first, second, expected):
    import pymupdf

    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(path)
    word = SimpleNamespace(text="o", confidence=.6, bbox_px=(100, 100, 134, 150))
    clips = []

    def read(page, box):
        clips.append(box)
        return (first, .65) if len(clips) == 1 else (second, .98)

    monkeypatch.setattr(render_match, "_read_clip", read)
    pages = [(None, SimpleNamespace(words=[word]))]
    render_match._reread_cells(path, pages, render_match.DocType.NHIS_PAYMENT, raster=True)
    assert word.text == expected
    if first == "0":
        assert len(clips) == 2 and clips[0].contains(clips[1])
    else:
        assert len(clips) == 1


def _watermarked_calendar(path, original, cleaned, defect):
    """Synthesize the original pixels independently from the two OCR readings."""
    import cv2
    import numpy as np
    import pymupdf
    from engine_v2.pipeline.ocr import OcrWord

    image = np.full((3500, 2500), 255, dtype=np.uint8)
    for pages in (original, cleaned):
        page, read = pages[0]
        page.pixel_size = (2500, 3500)
        for word in read.words:
            word.bbox_px = tuple(x * 2.5 for x in word.bbox_px)
    words = original[0][1].words
    for n in range(3, 7):
        start = next(i for i, w in enumerate(words) if w.text == f"{n}월")
        y = int(words[start].bbox_px[1] + 14)
        cv2.line(image, (300, y + 15), (2120, y - 15), 218, 9)
        for col in range(8):
            x = 510 + 225 * col
            cv2.line(image, (x + 18, y - 34), (x + 18, y + 34), 0, 1)
            if n == 5 and col == 5:
                if defect == "blank":
                    continue
                if defect == "extra":
                    cv2.line(image, (x - 30, y - 12), (x - 30, y + 12), 0, 3)
                if defect == "shift":
                    x -= 25
                if defect == "eight":
                    for dy in (-7, 7):
                        cv2.ellipse(image, (x, y + dy), (7, 7), 0, 0, 360, 0, 2)
                    continue
            cv2.ellipse(image, (x, y), (7, 12), 0, 0, 360, 0, 2)
        if n == 3 and defect.startswith("wash"):
            # The first read finds a detached digit between two amounts.
            # Simulate a broad light stroke spanning its entire detector box.
            x = 510 + 225 * 3 - 95
            box = (x - 18, y - 18, x + 18, y + 18)
            image[y-20:y+21, x-20:x+21] = 255
            if defect not in ("wash_blank", "wash_faint_digit"):
                cv2.line(image, (x-18, y-18), (x+18, y+18), 226, 21)
            if defect.startswith("wash_seal"):
                # A wide light-gray seal spans several unused rows and
                # overlaps the zeros. Preserve the printed grid and digits.
                region = image[y-135:y+135, x-305:x+305]
                yy, xx = np.ogrid[-135:135, -305:305]
                region[((xx / 295)**2 + (yy / 120)**2 < 1) & (region > 180)] = 210
                if defect == "wash_seal_digit":
                    cv2.putText(image, "7", (x-9, y+10), cv2.FONT_HERSHEY_SIMPLEX, .9, 203, 3)
            if defect == "wash_faint_digit":
                cv2.putText(image, "7", (x-9, y+10), cv2.FONT_HERSHEY_SIMPLEX, .9, 221, 3)
            if defect == "wash_contained":
                # Even a broad pale mark must extend past the detector box.
                image[y-24:y+25, x-24:x+25] = 255
                cv2.circle(image, (x, y), 17, 226, -1)
                cv2.circle(image, (x, y), 6, 255, -1)
            if defect == "wash_ink":
                cv2.line(image, (x, y-8), (x, y+8), 183, 2)
            if defect == "wash_aligned":
                box = words[start + 4].bbox_px
            if defect == "wash_second":
                words.append(OcrWord("2", .98, (x+225-18, y-18, x+225+18, y+18)))
            words.append(OcrWord("41" if defect == "wash_multi" else "4", .99, box))
        if n in (3, 4):
            words.pop(start + 2)  # no box detected for the care cell
        elif n == 5:
            x = 510 + 225 * 5
            # A faint, detached watermark fragment between columns.
            words.append(OcrWord("7", .97 if defect == "strong" else .3, (x - 120, y - 12, x - 90, y + 12)))
            if defect == "aligned":
                words[start + 6].text, words[start + 6].confidence = "4", .3
        else:
            # The watermark and a zero were recognized as one long token.
            w = words[start + 6]
            a, b, c, d = w.bbox_px
            w.text, w.confidence, w.bbox_px = "70", .4, (a - 75, b, c, d)
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=840)
        page.insert_image(page.rect, stream=cv2.imencode(".png", image)[1].tobytes())
        pdf.save(path)


@pytest.mark.parametrize("defect", [
    "none", "letters", "weak", "unpaired", "blank", "different", "bad_crop",
    "grid_wash", "grid_wash_blank", "grid_wash_ink", "grid_wash_contained", "grid_wash_faint_digit", "grid_wash_multi",
    "grid_wash_aligned", "grid_wash_second", "grid_wash_bad_crop",
    "grid_ok", "grid_blank", "grid_extra", "grid_eight", "grid_shift", "grid_aligned", "grid_strong", "grid_bad_crop",
])
def test_care_omission_can_suppress_a_legible_zero_in_the_same_month(tmp_path, monkeypatch, defect):
    import json
    import pymupdf
    from engine_v2.extractors import payment_completeness, payment_paging, payment_period

    path = tmp_path / "synthetic.pdf"
    months = [f"2025-{m:02}" for m in range(1, 13)]
    fields = {
        payment_paging.FIELD: json.dumps({"markers": [[1, 1]], "status": "READABLE", "marker_confidences": [.97]}),
        payment_period.FIELD: json.dumps({"period": [months[0], months[-1]], "status": "READABLE"}),
        payment_completeness.FIELD: "{}",
    }
    original, cleaned = _calendar(), _calendar()
    words = original[0][1].words
    original_fields = dict(fields, 판독검증실패="monthly_amounts_numeric, monthly_total_matches, paid_total_matches")
    gaps = [("월별고지금액", {3, 4, 5, 6}), ("월별장기요양보험료", {3, 4, 6}), ("월별보수외소득월액_건강", {5})]
    for col, (key, missing) in enumerate(gaps, 1):
        amounts = {m: "100" if col == 1 and i == 12 else "0" for i, m in enumerate(months, 1)}
        fields[key] = json.dumps(amounts)
        for month in missing:
            del amounts[months[month - 1]]
            index = next(i for i, w in enumerate(words) if w.text == f"{month}월")
            if col != 1 or month == 5 or defect == "letters":
                words[index + col].text = "o"
        original_fields[key] = json.dumps(amounts)
    march = next(i for i, w in enumerate(words) if w.text == "3월")
    if defect == "weak":
        words[march + 1].confidence = .4
    if defect == "unpaired":
        words[next(i for i, w in enumerate(words) if w.text == "5월") + 1].text = "0"
    if defect == "blank":
        words.pop(march + 2)
    if defect == "different":
        words[march + 1].text = "4"
    if defect.startswith("grid_"):
        _watermarked_calendar(path, original, cleaned, defect.removeprefix("grid_"))
    else:
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.save(path)
    crops = []

    def crop(page, box):
        crops.append(box)
        return ("3" if defect.endswith("bad_crop") and len(crops) == 2 else "0", .99)

    monkeypatch.setattr(payment_completeness, "confirmed", lambda *_: True)
    monkeypatch.setattr(render_match, "_read_clip", crop)
    first = SimpleNamespace(fields=original_fields, issue_date=date(2026, 3, 3))
    candidate = SimpleNamespace(fields=fields, issue_date=first.issue_date)
    check = render_match._PaymentCheck()
    recovered = render_match._scan_payment_agrees(first, candidate, original, cleaned, path=path, check=check)
    if defect.endswith("bad_crop"):
        assert check.stage == "3월 장기요양보험료 고지 칸 원본 대조"
    if defect == "grid_strong":
        assert check.stage == "5월 원본 행의 숫자 모양 대조"
    if defect.startswith("grid_wash_") and defect != "grid_wash_bad_crop":
        assert check.stage == "3월 원본 행의 숫자 모양 대조"
    assert recovered is (defect in ("none", "letters", "grid_ok", "grid_wash"))
    if recovered:
        assert len(crops) == 8


def test_text_payment_calendar_hold_names_stage_without_values(monkeypatch, tmp_path):
    from demo.backend.ocr.base import OcrResult
    from demo.backend.rules.doc_types import DocType

    text = OcrResult(detected_doc_type=DocType.NHIS_PAYMENT, tier="localocr", engine="pdftext",
                     fields={"성명": "FAKE-NAME"}, confidence=.99, image_quality=1.)
    monkeypatch.setattr(localocr, "_text_layer_pages", lambda _: _calendar())
    visible = _calendar()
    words = visible[0][1].words
    words[next(i for i, w in enumerate(words) if w.text == "5월") + 1].text = "FAKE-SECRET"
    assert render_match._legacy_payment_match(text, tmp_path / "FAKE.pdf", visible) is None
    assert "PDF 화면" in text.payment_retry_note and "5월" in text.payment_retry_note
    assert "FAKE" not in text.payment_retry_note


def test_native_render_uses_bounded_print_size(tmp_path):
    import pymupdf
    path = tmp_path / "FAKE-scan.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=595, height=842)
        doc.save(path)
    with localocr.render_pages(path, dpi=130, native_sizes=[(1074, 1520)]) as (_, loaders):
        assert loaders[0]()[1] == (1074, 1520)
    with pytest.raises(ValueError, match="UNEXPECTED_PRINT_SIZE"):
        with localocr.render_pages(path, dpi=130, native_sizes=[(9999, 9999)]):
            pytest.fail("unexpected size should be rejected before rendering")


@pytest.mark.parametrize("change", [
    "missing", "complete", "conflict", "extra", "care", "outside", "type", "period", "empty", "weak_second",
    "ink", "ink_missing", "ink_bad_table", "ink_conflicting_value", "ink_different_period", "ink_no_source",
])
def test_partial_payment_may_only_retry_missing_months(monkeypatch, change):
    import json
    from dataclasses import replace
    from demo.backend.ocr.base import OcrResult
    from engine_v2.extractors import payment_completeness, payment_period

    months = ["2025-04", "2025-05", "2025-06"]
    fields = {
        "성명": "가상인", "생년월일": "2000-01-01", "가입구분": "직장",
        "월별고지금액": json.dumps(dict.fromkeys(months, "125")),
        "월별장기요양보험료": json.dumps(dict.fromkeys(months, "12")),
        payment_period.FIELD: json.dumps({"status": "READABLE", "period": [months[0], months[-1]]}),
        payment_completeness.FIELD: "{}",
    }
    text = OcrResult(detected_doc_type=render_match.DocType.NHIS_PAYMENT, confidence=.99,
                     issue_date=date(2026, 3, 3), fields=fields)
    partial = {**fields, "판독검증실패": "monthly_amounts_numeric, monthly_total_matches",
               "월별고지금액": json.dumps({months[0]: "125", months[2]: "125"})}
    if change == "complete":
        partial.pop("판독검증실패")
    if change == "conflict":
        partial["월별고지금액"] = json.dumps({months[0]: "123"})
    if change == "extra":
        partial["월별고지금액"] = json.dumps({"2025-03": "0"})
    if change == "care":
        partial["월별장기요양보험료"] = json.dumps({months[0]: "11"})
    if change == "outside":
        partial["월별보수외소득월액_건강"] = json.dumps({months[0]: "1"})
    if change == "type":
        partial["가입구분"] = "지역"
    if change == "period":
        partial[payment_period.FIELD] = "{}"
    if change == "empty":
        partial["월별고지금액"] = "{}"
    if change.startswith("ink"):
        partial[payment_period.FIELD] = json.dumps({
            "status": "CONFLICT", "period": [months[0], months[1] if change == "ink_different_period" else months[-1]],
        })
        if change == "ink_conflicting_value":
            partial["월별고지금액"] = json.dumps({months[0]: "123"})
    first = replace(text, fields=partial, confidence=.4)
    second = replace(text, fields=dict(fields))
    pages = [(SimpleNamespace(page=0, source=PageSource.RENDER),
              SimpleNamespace(engine="own", words=[1], error=None))]
    calls = []
    monkeypatch.setattr(render_match, "_nhis_print", lambda *_: pages)
    monkeypatch.setattr(render_match, "_reread_cells", lambda *_: None)

    def verify(*args):
        calls.append("table")
        return second if change not in ("weak_second", "ink_bad_table") else None

    def verify_ink(path, raw, cleaned, period, *, check):
        assert raw is pages and period["status"] == "CONFLICT"
        calls.append("ink")
        return change == "ink"

    monkeypatch.setattr(render_match, "_legacy_payment_match", verify)
    monkeypatch.setattr(render_match, "_outside_zero_rows", verify_ink)
    raw = None if change == "ink_no_source" else pages
    retried = render_match._retry_nhis(text, None, first, raw_pages=raw)
    assert retried is (second if change in ("missing", "ink") else None)
    if change in ("ink", "ink_missing"):
        assert calls == ["table", "ink"]
    else:
        assert calls == (["table"] if change in ("missing", "weak_second", "ink_bad_table") else [])
    assert months[1] not in json.loads(first.fields["월별고지금액"])


@pytest.mark.parametrize("difference", [
    "note", "historical", "digit", "two_letters", "latest", "date", "ordinal",
    "different_pixels", "page", "uncovered", "wrong_dpi",
])
def test_native_print_history_requires_identical_table_pixels(tmp_path, difference):
    import pymupdf
    from copy import deepcopy

    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=300)
        pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 200, 300), False)
        pix.clear_with(255)
        pix.set_rect((20, 60, 120, 65), (0, 0, 0))
        xref = page.insert_image(page.rect, pixmap=pix)
        if difference == "different_pixels":
            page.draw_rect((25, 60, 26, 61), color=(1, 1, 1))
        doc.save(path)
    image = SimpleNamespace(dpi=250 if difference == "wrong_dpi" else 130,
                            pixel_size=(200, 300), image_xref=xref)
    rows = [{"address": "가상동12", "notes": ["[이동]"], "no": n, "reported": "2000-01-01"}
            for n in (1, 2)]
    facts = (["synthetic"], [0, 0], rows)
    seen = deepcopy(facts)
    if difference == "note":
        seen[2][1]["notes"] = ["[이등]"]
    elif difference == "latest":
        seen[2][1]["address"] = "가산동12"
    else:
        seen[2][0]["address"] = {"digit": "가상동11", "two_letters": "가산읍12"}.get(difference, "가산동12")
    if difference == "date":
        seen[2][0]["reported"] = "2000-01-02"
    if difference == "ordinal":
        seen[2][0]["no"] = 3
    if difference == "page":
        seen[1][0] = 1
    word = SimpleNamespace(page=0, px=(20, 5 if difference == "uncovered" else 60, 120, 65))
    ex = SimpleNamespace(history=[SimpleNamespace(page=0, words=[word]) for _ in rows])
    assert render_match._same_print_history(path, [(image, None)], ex, ex, facts, seen) is (
        difference in {"historical", "note"})


@pytest.mark.parametrize("defect", ["ok", "blank", "extra", "eight", "shift", "aligned", "strong",
                                     "explicit", "several", "wrong_period", "order", "header", "positive"])
def test_partial_calendar_proves_outside_zero_rows_from_ink(tmp_path, defect):
    path = tmp_path / "synthetic.pdf"
    original, cleaned = _calendar(), _calendar()
    _watermarked_calendar(path, original, cleaned, defect)
    months = [f"2025-{n:02}" for n in range(1, 13)]
    query = months[9], months[11]
    rows = [{"month": m, "positive": i == 4, "explicit_year": False} for i, m in enumerate(months)]
    period = {"version": 1, "status": "CONFLICT", "period": list(query),
              "periods": [list(query)], "month_rows": rows}
    if defect == "explicit":
        rows[4]["explicit_year"] = True
    elif defect == "several":
        period["periods"].append(list(query))
    elif defect == "wrong_period":
        period["periods"][0][1] = months[10]
    elif defect == "order":
        rows.reverse()
    elif defect == "header":
        period["status"] = "UNDETERMINED"
    elif defect == "positive":
        words = cleaned[0][1].words
        words[next(i for i, w in enumerate(words) if w.text == "5월") + 1].text = "7"
    assert render_match._outside_zero_rows(path, original, cleaned, period) is (defect == "ok")


@pytest.mark.parametrize("defect", [
    "wash", "wash_blank", "wash_faint_digit", "wash_ink", "wash_contained",
    "wash_multi", "wash_second", "wash_aligned", "wash_seal", "wash_seal_digit",
])
def test_text_calendar_requires_positive_wash_proof(tmp_path, defect):
    path = tmp_path / "synthetic.pdf"
    original, cleaned = _calendar(), _calendar()
    _watermarked_calendar(path, original, cleaned, defect)
    months = [f"2025-{n:02}" for n in range(1, 13)]
    query = [months[9], months[11]]
    period = {"version": 1, "status": "CONFLICT", "period": query, "periods": [query],
              "month_rows": [{"month": m, "positive": i == 2, "explicit_year": False}
                             for i, m in enumerate(months)]}
    check = render_match._PaymentCheck()
    expected = defect in ("wash", "wash_seal")
    assert render_match._outside_zero_rows(path, original, cleaned, period, check=check) is expected
    if not expected:
        assert check.stage in {"조회기간 밖 3월 원본과 재판독의 숫자 충돌 확인", "조회기간 밖 3월 숫자와 배경 무늬 구분"}
