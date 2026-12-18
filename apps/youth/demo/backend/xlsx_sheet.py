"""표준 라이브러리만으로 만드는 한 시트짜리 xlsx (묶음 B3, 2026-12-15).

담당자 신청 목록 표를 엑셀 파일로 주려고 둔다. 새 의존성(openpyxl 등)을 더하지 않으려고
OOXML 최소 구성(통합 문서 1개, 시트 1개, 스타일 1개)을 `zipfile`로 직접 쓴다.

- 글자 칸은 inlineStr로 쓴다. '='로 시작해도 수식으로 해석되지 않는다.
- 수(int·float, bool 제외)는 숫자 칸으로 쓴다. None은 빈 칸이다.
- 날짜(datetime.date, 시각 없는 것)는 엑셀 날짜 칸(날짜 표시 형식)으로 쓴다(12-17, 적립금 내역 확인서 합성 견본).
- XML에 쓸 수 없는 제어 문자는 지우고, 나머지는 이스케이프한다.
- 머리글 줄은 굵게 하고 틀 고정한다. 열 너비는 글자 수로 어림한다.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime
from typing import Any, Sequence
from xml.sax.saxutils import escape

_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
    '</Types>'
)
_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    '</Relationships>'
)
_WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    '</Relationships>'
)
#: 스타일 0 = 기본, 1 = 굵게(머리글), 2 = 날짜(기본 제공 표시 형식 14).
_DATE_STYLE = 2
_EXCEL_EPOCH = date(1899, 12, 30)
_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="2"><font><sz val="11"/><name val="맑은 고딕"/></font><font><b/><sz val="11"/><name val="맑은 고딕"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>'
)


def column_letter(index: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _text(value: Any) -> str:
    return escape(_ILLEGAL.sub("", str(value)))


def _cell(ref: str, value: Any, style: int = 0) -> str:
    style_attr = f' s="{style}"' if style else ""
    if value is None or value == "":
        return f'<c r="{ref}"{style_attr}/>'
    if isinstance(value, date) and not isinstance(value, datetime):
        return f'<c r="{ref}" s="{_DATE_STYLE}"><v>{(value - _EXCEL_EPOCH).days}</v></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    return f'<c r="{ref}"{style_attr} t="inlineStr"><is><t xml:space="preserve">{_text(value)}</t></is></c>'


def _width(values: Sequence[Any]) -> float:
    # 한글은 두 칸으로 센다. 너무 넓거나 좁지 않게 8~60 사이로 둔다.
    longest = max((sum(2 if ord(ch) > 0x2E7F else 1 for ch in str(v)) for v in values if v is not None), default=0)
    return float(min(60, max(8, longest + 2)))


def build_xlsx(sheet_name: str, header: Sequence[str], rows: Sequence[Sequence[Any]], *,
               auto_filter: bool = False) -> bytes:
    """머리글 한 줄과 데이터 줄로 xlsx 바이트를 만든다. 시트 이름은 엑셀 규칙대로 31자 안으로 줄인다."""
    name = re.sub(r"[\[\]:*?/\\]", " ", sheet_name).strip()[:31] or "Sheet1"
    width = len(header)
    for row in rows:
        if len(row) != width:
            raise ValueError("every row must have as many cells as the header")
    # 필터 화살표가 짧은 열의 머리글을 가리지 않도록 여백을 둔다.
    headings = [title + "   " for title in header] if auto_filter else header
    columns = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{_width([headings[i], *(row[i] for row in rows)])}" customWidth="1"/>'
        for i in range(width)
    )
    lines = ['<row r="1">' + "".join(_cell(f"{column_letter(i)}1", title, 1) for i, title in enumerate(header)) + "</row>"]
    for number, row in enumerate(rows, start=2):
        lines.append(f'<row r="{number}">' + "".join(_cell(f"{column_letter(i)}{number}", v) for i, v in enumerate(row)) + "</row>")
    filter_xml = f'<autoFilter ref="A1:{column_letter(width - 1)}{len(rows) + 1}"/>' if auto_filter and width else ""
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{columns}</cols><sheetData>{"".join(lines)}</sheetData>{filter_xml}</worksheet>'
    ) if width else (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{_text(name)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
        archive.writestr("xl/styles.xml", _STYLES)
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buffer.getvalue()
