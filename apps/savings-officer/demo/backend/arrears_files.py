"""적립금 납입 확인(묶음 B4, 2026-12-17)의 표 파일 읽기 — 작업 프로세스에서 돈다.

담당자가 올린 참여자 명부·입금 내역 파일을 칸 격자로 바꾼다. 업로드 파일을 여는 코드는 서버 프로세스가 아니라 작업
프로세스에서 돈다는 원칙(handoff/04 E1)을 따라 `ocr_gate.run_isolated_aside(read_table, data, seconds=...)`로 부른다.
판독(OCR)이 아니므로 판독 차례·대기 자리를 쓰지 않고, 체험 링크의 서류 판독을 막지 않는다.

- 형식은 파일 이름이 아니라 앞 바이트로 가린다. 받는 것은 xlsx와 CSV(utf-8·cp949)뿐이다.
- PDF·그림은 열지 않는다(사진·PDF 판독은 개발 중). .xls(97-2003)·암호 엑셀(OLE2)·웹 문서(HTML)도 열지 않고 사유만 돌려준다.
- 새 의존성 없이 표준 라이브러리(zipfile, xml.etree, csv)만 쓴다. 압축 해제 크기·항목 수·행·열에 한도를 두고,
  XML에 DOCTYPE·ENTITY 선언이 있으면 읽지 않는다.
- 예상한 거절은 예외가 아니라 ``{"error": 코드}``로 돌려준다(작업 프로세스의 예외는 클래스 이름만 넘어온다).
- 돌려주는 값은 기본 자료형(dict·list·str·int·float·None)뿐이다(`ocr_gate`가 작업 프로세스의 답을 복원할 때 허용하는 범위).
- 파일을 어디에도 쓰지 않는다. 바이트는 이 함수가 끝나면 버려진다.

설계: apps/savings-officer/.trellis/spec/backend/officer-arrears.md. 시험: demo/backend/tests/test_officer_arrears.py.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree

#: 한 시트(또는 CSV)에서 읽는 행 수 상한. 넘으면 일부만 읽지 않고 거절한다(대상 월 자료만 남겨 올리게 안내).
MAX_ROWS = 20_000
#: 한 행에서 읽는 열 수. 그 뒤 칸은 버린다(입금 내역·명부는 보통 열 개 안팎).
MAX_COLUMNS = 60
#: xlsx에서 읽는 시트 수.
MAX_SHEETS = 10
#: xlsx 압축 안 항목 수, 항목 하나와 전체의 압축 해제 크기 상한(머리에 적힌 크기로 읽기 전에 확인한다).
MAX_ZIP_ENTRIES = 500
MAX_PART_BYTES = 40 * 1024 * 1024
MAX_TOTAL_BYTES = 80 * 1024 * 1024

FORMAT_XLSX = "xlsx"
FORMAT_CSV = "csv"

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"

_OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_IMAGE_PREFIXES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*")
_HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1", b"avif")


class _Refused(Exception):
    """예상한 거절. ``code``가 화면 안내 문구를 고른다(api/arrears.py `FILE_ERRORS`)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def sniff(data: bytes) -> str:
    """앞 바이트로 형식을 가린다: xlsx | xls | pdf | image | html | zip | text."""
    head = data[:16]
    if head.startswith(_OLE2):
        return "xls"  # 97-2003 엑셀이나 암호를 건 xlsx(둘 다 OLE2 상자)
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(_IMAGE_PREFIXES) or (head[:4] == b"RIFF" and data[8:12] == b"WEBP") \
            or (data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS):
        return "image"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    lowered = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if lowered.startswith((b"<!doctype html", b"<html", b"<?xml")) or b"<table" in lowered or b"<html" in lowered:
        return "html"  # 은행 화면의 '엑셀 저장' 일부는 실제로 웹 문서다
    return "text"


def read_table(data: bytes) -> dict[str, Any]:
    """표 파일 바이트 → ``{"format", "encoding", "sheets": [{"name", "rows": [[행 번호, [칸, ...]], ...]}]}``.

    거절이면 ``{"error": 코드}``(empty, pdf, image, xls, html, zip_not_xlsx, encrypted, too_large, too_many_rows,
    doctype, unreadable). 행 번호는 파일에서의 줄 번호(엑셀 행 번호, CSV 줄 번호)라 담당자가 원본에서 찾을 수 있다.
    빈 행은 돌려주지 않는다. 칸 값은 글자·정수·실수·None이다.
    """
    try:
        if not data:
            raise _Refused("empty")
        kind = sniff(data)
        if kind in {"pdf", "image", "xls", "html"}:
            raise _Refused(kind)
        if kind == "zip":
            return _read_xlsx(data)
        return _read_csv(data)
    except _Refused as refused:
        return {"error": refused.code}
    except Exception:  # noqa: BLE001 - 깨진 파일은 어떤 예외로 끝나든 '읽지 못함'이다(내용·경로를 싣지 않는다).
        return {"error": "unreadable"}


# ---------------------------------------------------------------- xlsx


def _column_index(ref: str) -> int | None:
    """'C12' → 2. 글자가 없으면 None."""
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return None
    index = 0
    for ch in letters.group(0):
        index = index * 26 + (ord(ch) - 64)
    return index - 1


def _number(text: str | None) -> int | float | str | None:
    if text is None or text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        return text
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def _text_of(node: ElementTree.Element | None) -> str:
    """글자 칸(si·is)의 글자. 서식 있는 글자(r/t)도 잇고, 발음 표기(rPh)는 뺀다."""
    if node is None:
        return ""
    parts: list[str] = []
    for child in node:
        if child.tag == _MAIN + "t":
            parts.append(child.text or "")
        elif child.tag == _MAIN + "r":
            parts.extend(t.text or "" for t in child.iter(_MAIN + "t"))
    return "".join(parts)


def _read_xlsx(data: bytes) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES or sum(info.file_size for info in infos) > MAX_TOTAL_BYTES:
            raise _Refused("too_large")
        by_name = {info.filename: info for info in infos}
        if "xl/workbook.xml" not in by_name:
            raise _Refused("zip_not_xlsx")
        if any(info.flag_bits & 0x1 for info in infos):
            raise _Refused("encrypted")

        def part(name: str) -> bytes | None:
            info = by_name.get(name)
            if info is None:
                return None
            if info.file_size > MAX_PART_BYTES:
                raise _Refused("too_large")
            raw = archive.read(info)
            if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                raise _Refused("doctype")
            return raw

        workbook = ElementTree.fromstring(part("xl/workbook.xml") or b"")
        rels_raw = part("xl/_rels/workbook.xml.rels")
        targets: dict[str, str] = {}
        shared_target = "xl/sharedStrings.xml"
        if rels_raw:
            for rel in ElementTree.fromstring(rels_raw).iter(_PKG_REL + "Relationship"):
                target = (rel.get("Target") or "").lstrip("/")
                target = target if target.startswith("xl/") else f"xl/{target}"
                targets[rel.get("Id") or ""] = target
                if (rel.get("Type") or "").endswith("/sharedStrings"):
                    shared_target = target
        shared_raw = part(shared_target)
        shared = [_text_of(si) for si in ElementTree.fromstring(shared_raw).iter(_MAIN + "si")] if shared_raw else []

        sheets: list[dict[str, Any]] = []
        for number, sheet in enumerate(workbook.iter(_MAIN + "sheet")):
            if number >= MAX_SHEETS:
                break
            target = targets.get(sheet.get(_REL + "id") or "") or f"xl/worksheets/sheet{number + 1}.xml"
            raw = part(target)
            if raw is None:
                continue
            sheets.append({"name": sheet.get("name") or "", "rows": _sheet_rows(raw, shared)})
    return {"format": FORMAT_XLSX, "encoding": None, "sheets": sheets}


def _sheet_rows(raw: bytes, shared: list[str]) -> list[list[Any]]:
    rows: list[list[Any]] = []
    last = 0
    for _event, element in ElementTree.iterparse(io.BytesIO(raw), events=("end",)):
        if element.tag != _MAIN + "row":
            continue
        number = int(element.get("r") or last + 1)
        last = number
        cells: dict[int, Any] = {}
        position = 0
        for cell in element.findall(_MAIN + "c"):
            column = _column_index(cell.get("r") or "")
            column = position if column is None else column
            position = column + 1
            if column >= MAX_COLUMNS:
                continue
            kind = cell.get("t")
            value_node = cell.find(_MAIN + "v")
            text = value_node.text if value_node is not None else None
            if kind == "s":
                index = _number(text)
                value: Any = shared[index] if isinstance(index, int) and 0 <= index < len(shared) else None
            elif kind == "inlineStr":
                value = _text_of(cell.find(_MAIN + "is"))
            elif kind == "b":
                value = "TRUE" if text == "1" else "FALSE" if text == "0" else None
            elif kind in ("str", "d"):
                value = text
            elif kind == "e":
                value = None
            else:
                value = _number(text)
            if isinstance(value, str):
                value = value.strip() or None
            if value is not None:
                cells[column] = value
        element.clear()
        if cells:
            if len(rows) >= MAX_ROWS:
                raise _Refused("too_many_rows")
            width = max(cells) + 1
            rows.append([number, [cells.get(i) for i in range(width)]])
    return rows


# ---------------------------------------------------------------- CSV


def _decode(data: bytes) -> tuple[str, str]:
    if b"\x00" in data[:4096]:
        raise _Refused("unreadable")  # 글자 파일이 아니다(UTF-16 저장도 여기서 거절된다)
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp949"), "cp949"
    except UnicodeDecodeError:
        raise _Refused("unreadable") from None


def _delimiter(text: str) -> str:
    """앞 30줄에서 한 줄에 가장 많이 나온 구분자(쉼표·탭·세미콜론). 제목 줄이 머리글 위에 있어도 된다."""
    lines = text.splitlines()[:30]
    best, count = ",", 0
    for candidate in (",", "\t", ";"):
        most = max((line.count(candidate) for line in lines), default=0)
        if most > count:
            best, count = candidate, most
    return best


def _read_csv(data: bytes) -> dict[str, Any]:
    text, encoding = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    rows: list[list[Any]] = []
    for number, record in enumerate(reader, start=1):
        cells = [cell.strip() or None for cell in record[:MAX_COLUMNS]]
        if not any(cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise _Refused("too_many_rows")
        rows.append([number, cells])
    return {"format": FORMAT_CSV, "encoding": encoding, "sheets": [{"name": "", "rows": rows}]}
