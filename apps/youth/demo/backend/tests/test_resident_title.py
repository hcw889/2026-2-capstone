"""LocalOcr routes coordinate title fallback through the resident extractor."""
from dataclasses import replace

import pytest
from demo.backend.ocr import localocr, pdftext
from demo.backend.rules.doc_types import DocType
from demo.backend.rules.doc_check import check_document
from demo.backend.rules.required_docs import DocRequirement
from engine_v2.tests import observed_form_samples as s
from engine_v2.tests.nhis_form_samples import text_pdf


@pytest.mark.parametrize('kind,expected', [('초본', DocType.RESIDENT_ABSTRACT), ('등본', DocType.RESIDENT_CERTIFICATE)])
@pytest.mark.parametrize('text_layer', [False, True])
@pytest.mark.parametrize('notice', [False, True])
def test_coordinate_fallback_reaches_resident_extraction(tmp_path, monkeypatch, kind, expected, text_layer, notice):
    page, words = s.page(s.resident(kind=kind), size=(2065, 2923), image=not text_layer)
    if notice:
        from engine_v2.pipeline.ocr import OcrWord
        words.words.append(OcrWord('가족관계증명서 발급 안내', .99, (200, 2560, 1150, 2590)))
    if not text_layer:
        page = replace(page, dpi=None)  # Match real UPLOAD preprocessing; pixels have no physical DPI.
    assert pdftext.classify(words.text) == (DocType.FAMILY_RELATION_CERTIFICATE if notice else None)
    original = list(localocr._import_v2())
    if text_layer:
        # 11-29: filler lines stay on the page (a line running off the page edge is now content the reader cannot see).
        cells = [(10, 20 + 3 * i, '가상자료 ' * 10) for i in range(5)]
        if notice:
            cells.append((10, 88, '가족관계증명서 발급 안내'))
        path = text_pdf(tmp_path / 'arbitrary.pdf', cells)
        original[8] = lambda *args: [(page, words)]
    else:
        from PIL import Image
        path = tmp_path / 'arbitrary.png'
        Image.new('RGB', (50, 50), 'white').save(path)
        original[3] = lambda *args: words
        original[5] = lambda *args: [replace(page, png=b'synthetic')]
    monkeypatch.setattr(localocr, '_import_v2', lambda: tuple(original))
    monkeypatch.setattr(localocr, '_merge_image_heuristics', lambda *args: None)
    monkeypatch.setenv('ENGINE_V2_OCR', 'fake')
    result = localocr.LocalOcr().read(str(path), DocType.INSURANCE_4)
    assert result is not None
    assert result.tier == 'localocr'
    assert result.detected_doc_type == expected
    assert '좌표 제목 규칙' in result.classification_evidence
    assert '판독검증실패' in result.fields
    requirement = DocRequirement(slot_key='resident', doc_type=expected, label='가상 서류')
    # Title classification does not promote missing fields/history to PASS.
    assert check_document(requirement, result).status == 'NEEDS_REVIEW'


def test_legacy_keywords_keep_priority_over_coordinate_fallback():
    page, words = s.page(s.resident(kind='등본'), size=(2065, 2923))
    from engine_v2.pipeline.ocr import OcrWord
    words.words.append(OcrWord('주민등록초본', .99, (100, 1000, 200, 1040)))
    detected, evidence = pdftext.classify_pages_with_evidence([(page, words)])
    assert detected == DocType.RESIDENT_ABSTRACT
    assert '좌표 제목 규칙' not in evidence


def _notice_page(kind='초본', *, y=2560, height=30, **options):
    cells = s.resident(kind=kind, **options)
    cells += [s.word(200, y, 210, '가족 관계', height),
              s.word(430, y, 610, '증명서 발급에 관한 안내입니다', height)]
    return s.page(cells, size=(2065, 2923), image=True)


@pytest.mark.parametrize('kind,expected', [('초본', DocType.RESIDENT_ABSTRACT), ('등본', DocType.RESIDENT_CERTIFICATE)])
def test_resident_notices_require_agreeing_titles_on_all_pages(kind, expected):
    pages = [_notice_page(kind) for _ in range(3)]
    assert pdftext.classify(pages[0][1].text) == DocType.FAMILY_RELATION_CERTIFICATE
    detected, evidence = pdftext.classify_pages_with_evidence(pages)
    assert detected == expected
    assert '하단 안내문' in evidence


@pytest.mark.parametrize('options', [
    {'subtitle': False}, {'combined': True}, {'main': False}, {'y': 1280}, {'height': 70},
])
def test_uncertain_titles_and_non_footer_mentions_do_not_override_family_certificate(options):
    assert pdftext.classify_pages_with_evidence([_notice_page(**options)])[0] == DocType.FAMILY_RELATION_CERTIFICATE


def test_real_title_and_mixed_pages_are_not_rescued_by_a_resident_notice():
    title = s.word(420, 120, 700, '가 족 관 계 증 명 서', 75)
    family = s.page([title], size=(2065, 2923))
    collision = s.page([*s.resident(), title, s.word(200, 2560, 900, '가족관계증명서 발급 안내', 30)],
                       size=(2065, 2923))
    other = s.page([*s.resident(), s.word(200, 1200, 650, '원천징수영수증', 55)], size=(2065, 2923))
    for pages in ([family], [collision], [_notice_page(), other], [_notice_page(), family], [family, _notice_page()],
                  [_notice_page(), _notice_page('등본')]):
        assert pdftext.classify_pages_with_evidence(pages)[0] == DocType.FAMILY_RELATION_CERTIFICATE
