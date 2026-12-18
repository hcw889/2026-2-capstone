"""Synthetic print layers only. No applicant PDFs or OCR output fixtures."""
import json
from dataclasses import replace
from datetime import date

import pymupdf
import pytest

from demo.backend.ocr import localocr, render_match as match
from demo.backend.tests.test_pdf_render_match import _calendar
from engine_v2.extractors import payment_paging, payment_period, payment_completeness
from engine_v2.extractors import resident_abstract as ra
from engine_v2.pipeline.preprocess import PageSource
from engine_v2.tests.nhis_form_samples import coordinate_page, qualification_cells


def _pdf(tmp_path, *, ink=False):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        if ink:
            page.draw_rect(page.rect, fill=(0, 0, 0))
        doc.save(path)
    return path


def _page(cells):
    image, read = coordinate_page(cells)
    image.dpi = 300
    image.source = PageSource.RENDER
    read.engine = "own"
    return [(image, read)]


@pytest.mark.parametrize("defect", ["none", "date", "weak", "different", "no_bracket"])
def test_unverified_note_remains_unchanged(tmp_path, monkeypatch, defect):
    monkeypatch.setattr(ra, "_table_bounds", lambda _: (20, 75))
    cells = [(9, 40, "2"), (14, 40, "행정구역변경]")]
    if defect == "date":
        cells.append((65, 40, "2020.01.01"))
    original = _page(cells)
    text = {"different": "[지번변경]", "no_bracket": "행정구역변경]"}.get(defect, "[행정구역변경]")
    monkeypatch.setattr(match, "_read_clip", lambda *_: (text, .2 if defect == "weak" else .99))
    verified = match._masked_note_cells(_pdf(tmp_path), original, ra)
    assert verified[0][1].words[1].text == (text if defect == "none" else cells[1][2])
    assert original[0][1].words[1].text == cells[1][2]


@pytest.mark.parametrize("defect", ["none", "ink", "date", "member", "missing", "extra"])
def test_only_faint_isolated_watermark_digits_can_be_discarded(tmp_path, defect):
    cells = [(x, y, t) for x, y, t in qualification_cells() if t != "----------"]
    raw = [(x, y, t) for x, y, t in cells if defect != "missing" or t != "이하여백"]
    raw.append((25, 60, "가상" if defect == "extra" else "7"))
    if defect == "member":
        cells = [(x, y, "다른가족" if t == "가짜가족" else t) for x, y, t in cells]
    day = date(2026, 3, 4 if defect == "date" else 3)
    assert match._qualification_agrees(_page(raw), _page(cells), _pdf(tmp_path, ink=defect == "ink"), day) == (defect == "none")


@pytest.mark.parametrize("symbol,confidence,y,ink,expected", [
    ("·", .27, 55, False, True),
    ("○", .32, 55, False, True),
    ("·", .27, 55, True, False),
    ("·", .50, 55, False, False),
    ("·", .27, 60, False, False),
    ("가", .27, 55, False, False),
    ("A", .27, 55, False, False),
    ("A", .27, 60, False, True),
    ("A", .27, 60, True, False),
    ("A", .99, 60, False, False),
    ("··", .27, 55, False, False),
])
def test_qualification_marker_artifact_requires_a_blank_original_box(
        tmp_path, symbol, confidence, y, ink, expected):
    cells = [cell for cell in qualification_cells() if cell[2] != "----------"]
    raw = _page(cells + [(25, 59, "7"), (60, 59, "2"), (25, y, symbol)])
    raw[0][1].words[-1].confidence = confidence
    assert match._qualification_agrees(
        raw, _page(cells), _pdf(tmp_path, ink=ink), date(2026, 3, 3)) == expected


@pytest.mark.parametrize("defect", ["none", "weak", "digit", "inside", "total", "identity", "amount", "unreadable"])
def test_partial_period_requires_printed_zero_and_identical_finances(tmp_path, monkeypatch, defect):
    pages = _calendar()
    page, read = pages[0]
    page.dpi, page.source, read.engine = 300, PageSource.RENDER, "own"
    label = {"inside": "10월", "total": "합계"}.get(defect, "1월")
    index = next(i for i, word in enumerate(read.words) if word.text == label) + 2
    read.words[index].text = "O"
    months = ["2025-10", "2025-11", "2025-12"]
    billed = dict(zip(months, ["0", "0", "100"]))
    period = [months[0], months[-1]]
    day = date(2026, 3, 3)
    fields = {"성명": "가상시험", "생년월일": "1999-01-01", "가입구분": "직장",
              "월별고지금액": json.dumps(billed), "발급일": day.isoformat(),
              payment_period.FIELD: json.dumps(dict(period=period, status="UNDETERMINED")),
              payment_paging.FIELD: json.dumps(payment_paging.collect(pages))}
    proof = dict(version=1, period=period, months=months, monthly_values=billed,
                 issue_date=day.isoformat(), printed_total_observed=True, arithmetic_complete=True,
                 issue_information_read=True, period_status="UNDETERMINED",
                 financial_fields={k: fields[k] for k in payment_completeness.FINANCIAL_FIELDS if k in fields})
    fields[payment_completeness.FIELD] = json.dumps(proof)
    first = match.OcrResult(match.DocType.NHIS_PAYMENT, confidence=.95, issue_date=day, fields=fields)
    candidate = replace(first, fields=fields.copy())
    if defect == "identity":
        candidate.fields["성명"] = "다른시험"
    if defect == "amount":
        candidate.fields["월별고지금액"] = "{}"
    if defect != "unreadable":
        candidate.fields[payment_period.FIELD] = json.dumps(dict(period=period, status="READABLE"))
        candidate.fields[payment_completeness.FIELD] = json.dumps(dict(proof, period_status="READABLE"))

    def extract(self, verified, *args, **kwargs):
        assert verified[0][1].words[index].text == "0"
        return candidate

    monkeypatch.setattr(localocr.LocalOcr, "_from_ocr_pages", extract)
    monkeypatch.setattr(match, "_read_clip", lambda *_: ("9" if defect == "digit" else "0",
                                                        .5 if defect == "weak" else .98))
    result = match.retry_raster_nhis(first, _pdf(tmp_path), pages)
    assert result is (candidate if defect == "none" else first)
    assert read.words[index].text == "O"


@pytest.mark.parametrize("defect", ["none", "reuse", "rotated", "extra_image", "annotation", "partial"])
def test_only_recognized_print_masks_are_eligible(monkeypatch, defect):
    from types import SimpleNamespace

    rect = pymupdf.Rect(0, 0, 595, 842)
    background = (1, 0, 1240, 1754, 8, "DeviceRGB")
    ops = [("fill-image", rect), ("fill-imgmask", rect)]
    if defect == "extra_image":
        ops.append(("fill-image", rect))

    class Document(list):
        needs_pass = False

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def page(n):
        mask = (2 if defect == "reuse" else n, 0, 2200, 900 if defect == "partial" else 3200, 1, "")
        info = [dict(width=1240, height=1754, bpc=8, bbox=rect),
                dict(width=mask[2], height=mask[3], bpc=1, bbox=(15, 10, 543, 778))]
        return SimpleNamespace(get_image_info=lambda: info, rect=rect, cropbox=rect, mediabox=rect, first_widget=None,
                               rotation=90 if defect == "rotated" else 0, first_annot=defect == "annotation",
                               get_images=lambda: [background, mask], get_bboxlog=lambda: ops)

    monkeypatch.setattr(pymupdf, "open", lambda _: Document([page(2), page(3)]))
    assert match.masked_print("synthetic.pdf") == (defect == "none")


@pytest.mark.parametrize("defect", ["none", "number", "date", "note", "separator", "province",
                                    "different_crop", "weak", "shift", "empty", "terminal"])
def test_address_comparison_requires_both_sources(monkeypatch, defect):
    from types import SimpleNamespace

    left = dict(no=1, address="전북가상시가상로10-1", sido="전북", reported="2020-01-01", notes=[])
    right = dict(left, address="전북가상시다상로10-1")
    changes = {"number": dict(address="전북가상시가상로10-2"), "date": dict(reported="2020-01-02"),
               "note": dict(notes=["[변경]"]), "separator": dict(address="전북가상시가상로10.1"),
               "province": dict(sido="전남"), "terminal": dict(address=left["address"] + ".")}
    right.update(changes.get(defect, {}))
    if defect == "terminal":
        left, right = right, left

    def row(text, dx):
        w = SimpleNamespace(x0=15, px=(100 + dx, 110, 510, 155), page=0, text=text,
                            conf=.5 if defect == "weak" else .97)
        return SimpleNamespace(words=[w])

    def crop(page, box):
        if defect == "empty":
            return ""
        if defect == "different_crop" and page == "mask":
            return right["address"]
        return left["address"]

    monkeypatch.setattr(match, "_ink_line", crop)
    a = row(left["address"], 0)
    b = row(right["address"], 30 if defect == "shift" else 2)
    assert match._address_agrees(ra, a, b, left, right, ["full"], ["mask"]) == (defect in {"none", "terminal"})


@pytest.mark.parametrize("line_break", [True, False])
def test_period_between_digits_requires_distinct_lines_in_both_reads(line_break):
    from types import SimpleNamespace

    def row(punct, split):
        def word(text, top):
            return SimpleNamespace(x0=15, px=(100, top, 250, top + 30), page=0, text=text, conf=.98)
        return SimpleNamespace(words=[word("가상로10" + punct, 110), word("201호", 160 if split else 110)])

    left = {"address": "가상로10.201호"}
    right = {"address": "가상로10201호"}
    assert match._address_agrees(ra, row(".", True), row("", line_break), left, right, [], []) == line_break


@pytest.mark.parametrize("fault", ["none", "order", "number", "name", "date", "early_end", "row", "no_end"])
def test_numbered_acquisition_history_requires_matching_pages(fault):
    from engine_v2.extractors import nhis_acquisition_loss as acq
    from engine_v2.tests.nhis_form_samples import acquisition_cells

    pages = []
    for i in range(2):
        cells = []
        for x, y, value in acquisition_cells():
            if (i == 0 and y in (47, 52) and not (y == 52 and fault == "early_end")
                    or i == 1 and y in (37, 42) or y == 52 and fault == "no_end"):
                continue
            if y == 4:
                value = "1/2" if i == 0 or fault == "order" else "2/2"
            if i == 1:
                if fault == "number" and y == 8:
                    value = value[:-1] + "1"
                if fault == "name" and x == 28 and y == 22:
                    value = "다른이름"
                if fault == "date" and y == 72:
                    value = "2026.03.04"
                if fault == "row" and x == 7 and y == 47:
                    value = "4"
            cells.append((x, y, value))
        page, read = _page(cells)[0]
        page.page = i
        pages.append((page, read))
    result = acq.extract(pages)
    assert result.structure_complete == (fault == "none"), [v.name for v in result.validations if not v.passed]


@pytest.mark.parametrize("label,score,expected", [
    ("병역", .99, "병역"), ("병역", .7, "병력"), ("병력", .99, "병력"), ("", .99, "병력"),
])
def test_print_section_must_be_confirmed_on_crop(tmp_path, monkeypatch, label, score, expected):
    embedded = _page([(8, 70, "병역")])
    rendered = _page([(8, 70, "병력")])
    monkeypatch.setattr(match, "_read_clip", lambda *_: (label, score))
    result = match._section_breaks(_pdf(tmp_path), embedded, rendered)
    assert result[0][1].words[0].text == expected
    assert rendered[0][1].words[0].text == "병력"


@pytest.mark.parametrize("fault", ["none", "sum", "nonzero", "crop", "period"])
def test_optional_zero_recovery_needs_original_sum_and_crop(tmp_path, monkeypatch, fault):
    pages, cleaned = _calendar(), _calendar()
    table, _ = match._annual_table(cleaned, visible=False)
    period = ["2025-10", "2025-12"]
    proof = dict(period=period, periods=[period], status="UNDETERMINED", month_rows=[])
    if fault == "sum":
        pages[0][1].words[-1].text = "1"
    if fault == "nonzero":
        table[9][2] = 1
    if fault == "period":
        proof["status"] = "CONFLICT"
    monkeypatch.setattr(match, "_read_clip", lambda *_: ("1" if fault == "crop" else "0", .99))
    assert match._verified_sum_row(_pdf(tmp_path), pages, cleaned, proof, table) == (fault == "none")


@pytest.mark.parametrize("top,text,accepted", [(30, "1/1", True), (360, "1/1", False),
                                                (30, "9999999999999", False), (30, "ABC", False)])
def test_vector_print_text_must_be_confined_to_margin(top, text, accepted):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((35, top), text)
        assert match._margin_only(page) == accepted


@pytest.mark.parametrize("digits,accepted", [(4, False), (5, True), (6, True), (7, False)])
def test_short_notice_suffix_is_bounded_on_rendered_page(digits, accepted):
    from engine_v2.extractors import nhis_qualification as qual

    cells = [(x, y, t.replace("20260301-000000", "20260301-" + "0" * digits))
             for x, y, t in qualification_cells()]
    assert bool(qual.extract(_page(cells)).document_number) == accepted
    if digits == 5:
        assert not qual.extract([coordinate_page(cells)]).document_number


@pytest.mark.parametrize("fault", ["none", "negative", "weak", "history", "initial"])
def test_single_print_retry_requires_two_agreeing_histories_and_clear_identity(tmp_path, monkeypatch, fault):
    from copy import deepcopy
    from demo.backend.tests.test_pdf_render_match import _print_pages
    from engine_v2.schemas.models import DocType as Type
    from engine_v2.pipeline.text_layer_trust import SCAN_MATCH

    sample = _print_pages()
    original = sample[:1]
    words = original[0][1].words
    next(w for w in words if w.text == "1/3").text = "1/1"
    words.append(next(w for w in sample[-1][1].words if "여백" in w.text))
    first = localocr._from_resident(ra.extract(original), original, ra, Type, match.DocType.RESIDENT_ABSTRACT)
    first.engine = "own"
    calls = []

    def render(path, engine, *, dpi):
        calls.append(dpi)
        visible = deepcopy(original)
        page, read = visible[0]
        page.dpi, page.source = dpi, PageSource.RENDER
        if fault == "history" and dpi == 300 or fault == "initial" and dpi == 250:
            for word in read.words:
                word.text = word.text.replace("효자동", "가상동")
        if fault == "negative" and dpi == 300:
            return []
        return visible

    def confidence(ex, pages, **kwargs):
        page = pages[0][0]
        return .4 if page.source == PageSource.RENDER and (page.dpi == 250 or fault == "weak") else .99

    monkeypatch.setattr(match, "_print_scan", lambda *_: True)
    monkeypatch.setattr(localocr, "rendered_ocr_pages", render)
    monkeypatch.setattr(localocr, "_identity_source_confidence", confidence)
    result = match.corroborate_scan(first, tmp_path / "synthetic.pdf", original)
    assert calls == ([250] if fault == "initial" else [250, 300]), result.quality_note
    assert (result.fallback_reason == SCAN_MATCH) == (fault == "none"), result.quality_note


@pytest.mark.parametrize("fault", ["none", "failed_ink", "different_sum", "duplicate_heading"])
def test_weak_sum_and_outside_conflict_require_both_print_proofs(tmp_path, monkeypatch, fault):
    raw, cleaned = _calendar(), _calendar()
    table, _ = match._annual_table(cleaned, visible=False)
    period = ["2025-10", "2025-12"]
    proof = dict(period=period, periods=[period], status="CONFLICT", version=1, month_rows=[
        dict(month=f"2025-{i:02d}", explicit_year=False, positive=i in (1, 12)) for i in range(1, 13)])
    words = raw[0][1].words
    words[next(i for i, w in enumerate(words) if w.text == "1월") + 1].text = "9"
    words[-1].confidence = .3
    if fault == "different_sum":
        words[-1].text = "3"
    if fault == "duplicate_heading":
        proof["periods"].append(period)
    monkeypatch.setattr(match, "_printed_zero_row", lambda *a, **kw: fault != "failed_ink")
    monkeypatch.setattr(match, "_read_clip", lambda *_: ("0", .99))
    assert match._verified_sum_row(_pdf(tmp_path), raw, cleaned, proof, table) == (fault == "none")


def test_raster_calendar_allows_drawn_grid_but_rejects_text():
    assert match._calendar_artwork({"fill-image", "stroke-path", "fill-path"})
    assert not match._calendar_artwork({"stroke-path"})
    assert not match._calendar_artwork({"fill-image", "fill-text"})


@pytest.mark.parametrize("defect", ["none", "different", "unclear", "extra", "render", "wide"])
def test_ordinal_requires_both_crops_on_one_embedded_token(tmp_path, monkeypatch, defect):
    from types import SimpleNamespace
    pages = _page([(6, 41, "3")])
    image = pages[0][0]
    image.dpi = 250
    if defect != "render":
        image.source = PageSource.EMBEDDED
    word = SimpleNamespace(text="3", page=0, x0=6, x1=13 if defect == "wide" else 7, px=(120, 550, 144, 590))
    row = SimpleNamespace(page=0, no=3, words=[word] * (2 if defect == "extra" else 1))
    answers = iter([("3", .96), ("8" if defect == "different" else "3", .2 if defect == "unclear" else .96)])
    monkeypatch.setattr(match, "_read_clip", lambda *_: next(answers))
    assert match._ordinal_ink(_pdf(tmp_path), pages, row, ra) is (defect == "none")


_NOTICE = "이 증명서는 열람용이며 법적 효력이 없습니다."


@pytest.mark.parametrize("kind", [match.DocType.NHIS_PAYMENT, match.DocType.NHIS_ACQUISITION_LOSS,
                                   match.DocType.NHIS_QUALIFICATION])
@pytest.mark.parametrize("defect", ["none", "weak", "missing", "text"])
def test_printed_notice_cannot_erase_incomplete_fields(tmp_path, monkeypatch, kind, defect):
    pages = _page([(6, 90, "증명서 안내" if defect == "missing" else _NOTICE)])
    if defect == "weak":
        pages[0][1].words[0].confidence = .2
    if defect == "text":
        pages[0][0].source = PageSource.TEXT_LAYER
    monkeypatch.setattr(localocr, "engine_decision", lambda: ("own", ""))
    monkeypatch.setattr(localocr, "_page_draw_kinds", lambda path: [{"fill-text"}])
    monkeypatch.setattr(localocr, "rendered_ocr_pages", lambda *a, **kw: pages)
    result = match.OcrResult(kind, confidence=.4, tier="localocr", engine="pdftext",
                             fields={"판독검증실패": "nhis_single_page"})
    assert match.corroborate(result, str(_pdf(tmp_path))) is result
    assert result.fields["판독검증실패"] == "nhis_single_page"
    assert ("열람용표시" in result.fields) is (defect == "none")
    assert result.confidence == .4 and result.engine == "pdftext"


@pytest.mark.parametrize("change", ["none", "name", "weak", "missing", "initial", "no_issue", "row_conflict"])
def test_viewing_history_matching_still_requires_review(tmp_path, monkeypatch, change):
    from demo.backend.rules.doc_check import check_document
    from demo.backend.rules.required_docs import DocRequirement
    from engine_v2.tests import p2_form_samples as sample

    path = _pdf(tmp_path)
    cells, size = sample.acquisition()
    cells.append(sample.cell(40, size[1]-60, 1400, size[1]-20, _NOTICE, .99))

    def render(path, engine, *, dpi=300):
        image, read = sample.page(cells, size=size, scale=dpi / 250)
        image.source = PageSource.RENDER
        image.dpi = dpi
        if dpi == 320 or (dpi == 300 and change == "initial"):
            if change in ("name", "initial"):
                for w in read.words:
                    if w.text == sample.NAME:
                        w.text = "홍합성"
            if change == "weak":
                read.words[-1].confidence = .3
            if change == "missing":
                return []
        return [(image, read)]

    pages = render(path, "own", dpi=250)
    text = localocr.LocalOcr()._from_ocr_pages(pages, [pages[0][0]], path, "own", retry=False)
    text.engine = "pdftext"
    text.fields.pop("열람용표시")
    text.quality_note = ""
    monkeypatch.setattr(localocr, "engine_decision", lambda: ("own", ""))
    monkeypatch.setattr(localocr, "_page_draw_kinds", lambda path: [{"fill-text"}])
    monkeypatch.setattr(localocr, "rendered_ocr_pages", render)
    original = localocr.LocalOcr._from_ocr_pages

    def read(self, pages, *args, **kwargs):
        result = original(self, pages, *args, **kwargs)
        if pages[0][0].dpi == 300 and change in ("no_issue", "row_conflict"):
            result.issue_date = None
            result.fields.pop("발급일")
            result.fields["변동내역"] = "최근 5년 확인 필요"
            if change == "row_conflict":
                history = json.loads(result.fields["자격이력자료"])
                history["rows"][0]["acquired"] = "2010-01-01"
                result.fields["자격이력자료"] = json.dumps(history)
        return result

    monkeypatch.setattr(localocr.LocalOcr, "_from_ocr_pages", read)
    checked = match.corroborate(text, str(path))
    verified = change in ("none", "no_issue")
    assert (checked.fallback_reason == match.RENDER_MATCH) is verified
    req = DocRequirement("nhis_acquisition_loss", match.DocType.NHIS_ACQUISITION_LOSS, "자격득실확인서",
                         min_issue_date=date(2026, 1, 1), check_declared_date=False)
    verdict = check_document(req, checked)
    assert "VIEW_ONLY_DOCUMENT" in verdict.codes and verdict.status == "NEEDS_REVIEW"
    assert ("PDF_TEXT_UNVERIFIED" in verdict.codes) is not verified


@pytest.mark.parametrize("defect", ["none", "total", "amount", "name", "type", "weak"])
def test_viewing_payment_note_verifies_money_but_never_infers_type(monkeypatch, tmp_path, defect):
    from copy import deepcopy
    from demo.backend.tests.test_payment_paging import pages, assess

    text, _ = assess(pages(text=True))
    text.engine = "pdftext"
    text.fields.pop("가입구분", None)
    text.fields.update({"판독검증실패": "insurance_type_found", "열람용표시": "있음"})

    def read(self, *args, **kwargs):
        candidate = deepcopy(text)
        candidate.engine = "own"
        if defect == "total":
            candidate.fields["납부총액"] = "42"
        if defect == "amount":
            candidate.fields["월별고지금액"] = "{}"
        if defect == "name":
            candidate.fields["성명"] = "김다름"
        if defect == "type":
            candidate.fields["판독검증실패"] = "monthly_amounts_numeric"
        if defect == "weak":
            candidate.confidence = .3
        return candidate

    notice = _page([(1, 91, _NOTICE)])
    monkeypatch.setattr(localocr.LocalOcr, "_from_ocr_pages", read)
    monkeypatch.setattr(localocr, "rendered_ocr_pages", lambda *a, **kw: notice)
    before = deepcopy(text.fields)
    match._viewing_payment_check(text, _pdf(tmp_path), notice)
    assert text.engine == "pdftext" and text.fields == before
    assert bool(text.payment_retry_note) is (defect == "none")


def test_missing_qualification_counter_is_distinct_from_a_table_failure():
    from demo.backend.review_reasons import describe
    from demo.backend.rules.doc_check import check_document
    from demo.backend.rules.required_docs import DocRequirement

    kind = match.DocType.NHIS_QUALIFICATION
    req = DocRequirement("nhis_qualification", kind, "자격확인서", check_declared_date=False)
    fields = {"판독검증실패": "nhis_single_page", "열람용표시": "있음", "양식판독상태": "불완전",
              "성명": "김가상", "발급일": "2026-03-03", "생년월일": "1990-01-01"}
    result = match.OcrResult(kind, confidence=.4, tier="localocr", engine="pdftext", fields=fields)
    verdict = check_document(req, result)
    assert verdict.status == "NEEDS_REVIEW" and "VIEW_ONLY_DOCUMENT" in verdict.codes
    assert "전체 쪽수" in verdict.findings[0].message
    assert "전체 쪽수" in describe(verdict.codes[0], result.fields)["title"]
    result.fields["판독검증실패"] += ", form_recognized"
    assert "표 구조" in check_document(req, result).findings[0].message


@pytest.mark.parametrize("source, defect", [
    ("embedded", "none"), ("mask", "none"), ("embedded", "misaligned"), ("mask", "invalid"),
    ("mask", "overlay"), ("embedded", "missing_total"), ("mask", "conflict"), ("mask", "crop"),
])
def test_weak_sum_retry_requires_aligned_source_and_complete_render(tmp_path, monkeypatch, source, defect):
    from demo.backend.tests.test_payment_paging import assess, pages

    raw, cleaned = _calendar(), _calendar()
    for group in (raw, cleaned):
        image, read = group[0]
        image.source, image.dpi, read.engine = PageSource.RENDER, 300, "own"
    kinds = {"fill-image"}
    if source == "embedded":
        raw[0][0].source, raw[0][0].dpi = PageSource.EMBEDDED, 250
    else:
        kinds.add("fill-imgmask")
    if defect == "overlay":
        kinds.add("fill-text")
    if defect == "conflict":
        raw[0][1].words[-1].text = "3"
    if defect == "missing_total":
        cleaned[0][1].words.pop()
    raw[0][1].words[-1].confidence = .3
    first, _ = assess(pages())
    first.fields.pop("양식판독상태", None)
    first.fields.pop("판독검증실패", None)
    period = ["2025-10", "2025-12"]
    first.fields[payment_period.FIELD] = json.dumps(dict(period=period, periods=[period],
        status="UNDETERMINED", month_rows=[]))
    first.fields[payment_completeness.FIELD] = json.dumps(dict(arithmetic_complete=True,
        issue_information_read=True, printed_total_observed=False))
    monkeypatch.setattr(match, "_embedded_payment_page", lambda *_: defect != "misaligned")
    monkeypatch.setattr(match, "masked_print", lambda _: defect != "invalid")
    monkeypatch.setattr(localocr, "_page_draw_kinds", lambda _: [kinds])
    monkeypatch.setattr(match, "_nhis_print", lambda *_: cleaned)
    monkeypatch.setattr(match, "_reread_cells", lambda *a, **kw: None)
    monkeypatch.setattr(match, "_read_clip", lambda *_: ("8" if defect == "crop" else "0", .99))
    verified = object()
    monkeypatch.setattr(match, "_confirmed_calendar", lambda *a, **kw: verified)
    out = match._retry_calendar_zeros(first, _pdf(tmp_path), raw, match._PaymentCheck())
    if defect == "none":
        assert out is verified
    else:
        assert out is first and first.payment_retry_note.startswith("납부확인서 재판독 보류")


@pytest.mark.parametrize("index, value, accept", [
    (-9, "합계", True), (-9, "소계", False), (-8, "100", True), (-8, "101", False),
    (-1, "0", True), (-1, "O", False), (-1, "", False),
])
def test_ambiguous_total_needs_matching_ink(tmp_path, monkeypatch, index, value, accept):
    raw, cleaned = _calendar(), _calendar()
    table, _ = match._annual_table(cleaned, visible=False)
    period = ["2025-10", "2025-12"]
    proof = dict(period=period, periods=[period], status="UNDETERMINED", month_rows=[])
    word = raw[0][1].words[index]
    word.confidence = .3
    if index == -1:
        word.text = "O"
    answers = iter([value, "0", "0", "0"])
    monkeypatch.setattr(match, "_read_clip", lambda *_: (next(answers), .99))
    assert match._verified_sum_row(_pdf(tmp_path), raw, cleaned, proof, table) is accept
