"""Synthetic officer arrears check (bundle B4): roster × deposit file matching, file reading, API scope and no storage.

Every value here is synthetic (fictional names, 999- account numbers). The check never writes to the DB or storage,
never reads PDFs or images (in development) and only city/province roles may use it.
"""
import base64
import csv
import io
import zipfile
from xml.etree import ElementTree

import pytest
from sqlalchemy import inspect, text

from demo.backend import models, ocr_gate
from demo.backend.api import arrears as arrears_api
from demo.backend.api import common
from demo.backend.arrears_files import MAX_ROWS, read_table, sniff
from demo.backend.rules import arrears as rules
from demo.backend.tests.test_access_control import login, security  # noqa: F401  (pytest fixture)
from demo.backend.xlsx_sheet import build_xlsx

PATH = "/api/officer/arrears/check"
MONTH = "2026-12"

ROSTER_ROWS = [
    ["적립금 참여자 명부(가상 자료)"],
    ["신청번호", "성명", "생년월일", "시군", "읍면동", "적립계좌번호", "휴대전화"],
    ["R-01", "김하늘", "1998-06-15", "전주시", "효자동", "999-0001-0001-01", "010-0000-0001"],
    ["R-02", "이바다", "1997-01-02", "전주", "삼천동", "999-0001-0002-01", "010-0000-0002"],
    ["R-03", "박구름", "990304", "군산시", "나운동", "999-0002-0003-01", "010-0000-0003"],
    ["R-04", "최노을", "2000.05.06", "군산시", "수송동", "999-0002-0004-01", "010-0000-0004"],
    ["R-05", "김하늘", "1996-07-08", "익산시", "영등동", "999-0003-0005-01", "010-0000-0005"],
    ["R-06", "정새벽", "1995-09-10", "익산시", "모현동", "999-0003-0006-01", "010-0000-0006"],
    ["R-07", "강들판", "2001-11-12", "전주시", "송천동", "999-0001-0007-01", "010-0000-0007"],
    ["R-08", "조시내", "1994-12-13", "전주시", "인후동", "999-0001-0008-01", "010-0000-0008"],
]
DEPOSIT_ROWS = [
    ["적립계좌 입금 내역(가상 자료)"],
    ["조회기간 2026.12.01 ~ 2026.12.15"],
    ["거래일자", "적립계좌번호", "입금자명", "입금금액(원)", "출금금액(원)", "적요"],
    ["2026.12.03", "999-0001-0001-01", "김하늘", "100,000", "", "타행이체"],
    ["2026.12.05", "999-0002-0003-01", "박구름", "50,000", "", "타행이체"],
    ["2026.12.06", "999-0003-0005-01", "김하늘", "150,000", "", "무통장입금"],
    ["2026.12.02", "999-0003-0006-01", "정새벽", "50,000", "", "타행이체"],
    ["2026.12.09", "999-0003-0006-01", "정새벽", "50,000", "", "타행이체"],
    ["2026.12.07", "999-0001-0007-01", "강부모", "100,000", "", "타행이체"],
    ["2026.12.17", "999-0001-0008-01", "조시내", "100,000", "", "타행이체"],
    ["2026.12.04", "999-9999-9999-99", "홍길동", "100,000", "", "타행이체"],
    ["2026.12.04", "", "", "", "30,000", "출금"],
    ["합계", "", "", "550,000", "30,000", ""],
]


def grid(rows, fmt="csv"):
    return {"format": fmt, "encoding": "utf-8", "sheets": [{"name": "", "rows": [[i, r] for i, r in enumerate(rows, start=1)]}]}


def run(roster_rows=ROSTER_ROWS, deposit_rows=DEPOSIT_ROWS, *, region=None, due_day=15, month=MONTH):
    return rules.check(rules.find_table(grid(roster_rows), "roster"), rules.find_table(grid(deposit_rows), "deposits"),
                       month=month, due_day=due_day, region=region)


def by_no(result):
    return {item["roster_no"]: item for item in result["participants"]}


def csv_bytes(rows, encoding="utf-8-sig", delimiter=","):
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n").writerows(rows)
    return buffer.getvalue().encode(encoding)


def xlsx_bytes(rows):
    width = max(len(r) for r in rows)
    padded = [list(r) + [""] * (width - len(r)) for r in rows]
    return build_xlsx("명부", padded[0], padded[1:])


def shared_string_xlsx(rows):
    """Excel-like workbook: shared strings, numbers, a date serial and a stray empty row."""
    strings: list[str] = []

    def cell(ref, value):
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"><v>{value}</v></c>'
        strings.append(str(value))
        return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'

    body = []
    for number, row in enumerate(rows, start=1):
        cells = "".join(cell(f"{chr(65 + i)}{number + 1}", v) for i, v in enumerate(row) if v != "")
        body.append(f'<row r="{number + 1}">{cells}</row>')
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData><row r="1"/>{"".join(body)}</sheetData></worksheet>')
    shared = ('<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              + "".join(f"<si><r><t>{s[:1]}</t></r><r><t>{s[1:]}</t></r></si>" for s in strings) + "</sst>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<sheets><sheet name="입금" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Type="x/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", shared)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buffer.getvalue()


# ---------------------------------------------------------------- values


def test_value_parsing_is_conservative():
    assert rules.parse_amount("100,000원") == (100000, True)
    assert rules.parse_amount("₩ 50,000") == (50000, True)
    assert rules.parse_amount(100000.0) == (100000, True)
    assert rules.parse_amount("") == (None, True)
    assert rules.parse_amount("십만원") == (None, False)
    assert rules.parse_amount(1000.5) == (None, False)
    assert rules.parse_date("2026.12.03 10:21:33")[0].isoformat() == "2026-12-03"
    assert rules.parse_date("20261203")[0].isoformat() == "2026-12-03"
    assert rules.parse_date("2026년 12월 3일")[0].isoformat() == "2026-12-03"
    assert rules.parse_date(46359)[0].isoformat() == "2026-12-03"  # Excel serial
    assert rules.parse_date("12/03") == (None, False)
    assert rules.parse_date("2026-13-40") == (None, False)
    assert rules.normalize_birth("990304") == "1999-03-04"
    assert rules.normalize_birth("010203") == "2001-02-03"
    assert rules.normalize_birth("2000.5.6") == "2000-05-06"
    assert rules.normalize_birth("1999-02-30") is None
    assert rules.normalize_account("999-0001-0001-01") == "9990001000101"
    assert rules.normalize_account("123") is None
    assert rules.accounts_match("999000100****", "9990001000101")
    assert not rules.accounts_match("9990001000101", "9990001000102")
    assert rules.accounts_match("999*******101", "9990001000101")  # six visible digits agree
    assert not rules.accounts_match("99********101", "9990001000101")  # five visible digits are too few
    assert rules.name_key(" 김 하늘 (12월) ") == "김하늘"
    assert rules.normalize_region("전주") == "전주시"
    assert rules.normalize_region("전북특별자치도 군산시") == "군산시"
    assert rules.normalize_region("서울시") is None
    assert rules.header_key("입금금액(원)") == "입금금액" and rules.header_key("시·군") == "시군"


# ---------------------------------------------------------------- rules


def test_account_file_province_scope():
    result = run()
    assert result["summary"] == {"unpaid": 3, "amount_mismatch": 2, "needs_review": 0, "paid": 3,
                                 "unmatched_deposits": 1, "total": 8}
    people = by_no(result)
    assert people["R-01"]["status"] == "paid" and people["R-01"]["match_label"] == "계좌번호 일치(…0101)"
    assert people["R-03"]["status"] == "amount_mismatch" and people["R-03"]["notes"][0] == "부족 50,000원"
    assert people["R-05"]["status"] == "amount_mismatch" and people["R-05"]["notes"][0] == "초과 50,000원"
    assert people["R-06"]["status"] == "paid" and "2번에 나눠 입금(합계 100,000원)" in people["R-06"]["notes"]
    assert people["R-07"]["status"] == "paid" and "입금자명이 명부 성명과 다름(가족 명의 입금 등)" in people["R-07"]["notes"]
    late = people["R-08"]
    assert late["status"] == "unpaid" and late["paid"] == 0 and late["difference"] == -100000
    assert any(note.startswith("기준일(15일) 뒤 입금 100,000원(12월 17일)") for note in late["notes"])
    assert any("누구 것인지 모르는 입금 1건" in note for note in people["R-02"]["notes"])
    assert [p["status"] for p in result["participants"]][:3] == ["unpaid"] * 3  # 미납 first
    assert result["unmatched"] == [{"row": 11, "date": "2026-12-04", "amount": 100000, "name": "홍길동",
                                    "account_tail": "…9999", "reason": "계좌번호가 명부에 없음"}]
    deposits = result["deposits"]
    assert (deposits["withdrawals"], deposits["summary_rows"], deposits["after_due"], deposits["header_row"]) == (1, 1, 1, 3)
    assert deposits["columns"]["amount"] == "입금금액(원)" and result["roster"]["columns"]["account"] == "적립계좌번호"
    assert any("명단과 맞지 않은 입금이 1건" in w for w in result["warnings"])
    blob = repr(result)
    assert "010-0000" not in blob and "9990001000101" not in blob  # no contacts, no full account numbers


def test_city_scope_keeps_only_that_region():
    result = run(region="전주시")
    assert [p["roster_no"] for p in result["participants"]] == ["R-02", "R-08", "R-07", "R-01"]
    assert result["summary"]["total"] == 4 and result["roster"]["in_scope"] == 4 and result["roster"]["rows"] == 8
    assert result["deposits"]["out_of_scope"] == 4  # other regions' deposits are counted, not shown
    assert result["summary"]["unmatched_deposits"] == 1  # an unattributable deposit is shown to every scope


def test_name_only_file_marks_name_matches_and_homonyms():
    deposit_rows = [["거래일자", "의뢰인", "입금액", "출금액", "거래후잔액"],
                    ["2026-12-01", "김하늘", "100000", "", "100000"],
                    ["2026-12-02", "이바다(12월)", "100000", "", "200000"],
                    ["2026-12-03", "박구름", "100000", "", "300000"],
                    ["2026-12-04", "모르는이름", "100000", "", "400000"]]
    result = run(deposit_rows=deposit_rows)
    people = by_no(result)
    assert people["R-01"]["status"] == people["R-05"]["status"] == "needs_review"
    assert people["R-01"]["notes"][0].startswith("동명이인(명부 2명)")
    assert people["R-02"]["status"] == "paid" and people["R-02"]["match_label"] == "성명만 일치"
    assert people["R-03"]["status"] == "paid"
    assert {u["reason"] for u in result["unmatched"]} == {"동명이인(명부 2명)", "명부에 없는 이름"}
    assert any("성명만으로 맞춘 사람이 2명" in w for w in result["warnings"])


def test_birth_column_tightens_name_matches():
    deposit_rows = [["입금일", "입금자명", "생년월일", "입금액"],
                    ["2026-12-01", "김하늘", "980615", "100,000"],
                    ["2026-12-01", "이바다", "1999-01-01", "100,000"]]
    result = run(deposit_rows=deposit_rows)
    people = by_no(result)
    assert people["R-01"]["status"] == "paid" and people["R-01"]["match_label"] == "성명·생년월일 일치"
    assert people["R-05"]["status"] == "unpaid"
    assert people["R-02"]["status"] == "needs_review"
    assert people["R-02"]["notes"][0].startswith("생년월일이 명부와 다름")


def test_account_mismatch_with_known_name_needs_review():
    deposit_rows = [["거래일자", "계좌번호", "입금자명", "입금액"], ["2026-12-01", "999-0001-0002-99", "이바다", "100,000"]]
    people = by_no(run(deposit_rows=deposit_rows))
    assert people["R-02"]["status"] == "needs_review"
    assert people["R-02"]["notes"][0].startswith("계좌번호가 명부와 다름(성명은 명부에 있음)")


def test_unreadable_rows_never_count_and_flag_the_person():
    deposit_rows = [["거래일자", "입금자명", "입금액"],
                    ["2026-12-01", "이바다", "십만원"],
                    ["", "박구름", "100,000"],
                    ["2026-12-02", "", "100,000"]]
    result = run(deposit_rows=deposit_rows)
    people = by_no(result)
    assert people["R-02"]["status"] == people["R-03"]["status"] == "needs_review"
    assert "읽지 못한 입금 줄 있음(행 2: 금액을 읽을 수 없음)" in people["R-02"]["notes"]
    assert result["deposits"]["unreadable"] == 3 and result["deposits"]["counted"] == 0
    assert {u["reason"] for u in result["unmatched"]} == {"금액을 읽을 수 없음", "날짜를 읽을 수 없음", "입금자를 알 수 없음"}


def test_due_day_twenty_counts_the_late_deposit_and_other_months_never_count():
    deposit_rows = [["거래일자", "적립계좌번호", "입금자명", "입금액"],
                    ["2026.12.17", "999-0001-0008-01", "조시내", "100,000"],
                    ["2026.11.30", "999-0001-0002-01", "이바다", "100,000"]]
    people = by_no(run(deposit_rows=deposit_rows, due_day=20))
    assert people["R-08"]["status"] == "paid"
    assert people["R-02"]["status"] == "unpaid"
    assert any(note.startswith("대상 월 밖 입금 100,000원(2026-11-30)") for note in people["R-02"]["notes"])


def test_missing_date_column_is_stated_as_an_assumption():
    result = run(deposit_rows=[["성명", "입금액"], ["이바다", "100,000"]])
    assert by_no(result)["R-02"]["status"] == "paid"
    assert any("날짜 열이 없어" in a for a in result["assumptions"])


def test_roster_duplicates_and_region_column_rules():
    roster = ROSTER_ROWS[:3] + [["R-09", "김하늘", "1998-06-15", "전주시", "효자동", "999-0001-0001-01", ""]]
    result = run(roster_rows=roster, deposit_rows=[["거래일자", "적립계좌번호", "입금자명", "입금액"],
                                                   ["2026-12-01", "999-0001-0001-01", "김하늘", "100,000"]])
    people = by_no(result)
    assert people["R-01"]["status"] == people["R-09"]["status"] == "needs_review"
    assert any("같은 성명·생년월일" in w for w in result["warnings"])
    no_region = [["성명", "적립계좌번호"], ["김하늘", "999-0001-0001-01"]]
    with pytest.raises(rules.ArrearsInputError, match="시군' 열이 없어"):
        run(roster_rows=no_region, region="전주시")
    assert run(roster_rows=no_region)["summary"]["total"] == 1


def test_header_not_found_and_swapped_files_are_explained():
    with pytest.raises(rules.ArrearsInputError, match="'성명' 열을 찾지 못했습니다"):
        rules.find_table(grid([["가", "나"], ["1", "2"]]), "roster")
    with pytest.raises(rules.ArrearsInputError, match="입금액"):
        rules.find_table(grid([["거래일자", "적요"], ["2026-12-01", "x"]]), "deposits")
    swapped = [["성명", "입금액"], ["김하늘", "100,000"]]
    result = run(roster_rows=swapped, deposit_rows=[["성명", "입금액"], ["김하늘", "100,000"]])
    assert any("바꿔 올리지 않았는지" in w for w in result["warnings"])


def test_sheet_rows_follow_the_header_without_contacts_or_accounts():
    result = run()
    rows = rules.sheet_rows(result)
    assert len(rows) == 8 and all(len(row) == len(rules.SHEET_HEADER) for row in rows)
    assert rules.SHEET_HEADER == ("상태", "성명", "생년월일", "시군", "읍면동", "명부 번호", "대상 월", "기준일까지 입금액",
                                  "월 납입액과 차이", "맞춘 근거", "확인할 점")
    assert not any(word in "".join(rules.SHEET_HEADER) for word in ("연락", "전화", "계좌번호", "휴대"))
    assert rows[0][:3] == ["미납", "이바다", "1997-01-02"]


# ---------------------------------------------------------------- files


def test_xlsx_shared_strings_numbers_and_title_rows():
    data = shared_string_xlsx([["거래내역(가상)"], ["거래일자", "입금자명", "입금액"], [46359, "김하늘", 100000],
                               ["2026-12-04", "이바다", 50000.0]])
    raw = read_table(data)
    assert raw["format"] == "xlsx" and raw["sheets"][0]["name"] == "입금"
    rows = raw["sheets"][0]["rows"]
    assert rows[0] == [2, ["거래내역(가상)"]]
    assert rows[2] == [4, [46359, "김하늘", 100000]]
    table = rules.find_table(raw, "deposits")
    assert table.header_row == 3 and table.columns == {"date": 0, "name": 1, "amount": 2}


def test_xlsx_written_by_the_project_writer_round_trips():
    raw = read_table(xlsx_bytes(ROSTER_ROWS))
    assert raw["format"] == "xlsx"
    assert raw["sheets"][0]["rows"][1][1][:3] == ["신청번호", "성명", "생년월일"]


def test_csv_encodings_and_delimiters():
    for encoding in ("utf-8-sig", "utf-8", "cp949"):
        raw = read_table(csv_bytes(DEPOSIT_ROWS, encoding))
        assert raw["format"] == "csv" and raw["sheets"][0]["rows"][2][1][2] == "입금자명"
    assert read_table(csv_bytes(DEPOSIT_ROWS, "cp949"))["encoding"] == "cp949"
    tabbed = read_table(csv_bytes(DEPOSIT_ROWS, delimiter="\t"))
    assert tabbed["sheets"][0]["rows"][2][1][:2] == ["거래일자", "적립계좌번호"]
    quoted = read_table('성명,입금액\n"김하늘","100,000"\n'.encode())
    assert quoted["sheets"][0]["rows"][1] == [2, ["김하늘", "100,000"]]


@pytest.mark.parametrize("data,code", [
    (b"%PDF-1.7\n...", "pdf"),
    (b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image"),
    (b"\xff\xd8\xff\xe0" + b"0" * 20, "image"),
    (b"\x00\x00\x00\x18ftypheic" + b"0" * 20, "image"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 20, "xls"),
    (b"<html><table><tr><td>1</td></tr></table></html>", "html"),
    (b"", "empty"),
    (b"\x00\x01\x02binary", "unreadable"),
])
def test_refused_formats_are_never_opened(data, code):
    assert read_table(data) == {"error": code}


def test_zip_without_workbook_doctype_and_row_limits():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("a.txt", "x")
    assert read_table(buffer.getvalue()) == {"error": "zip_not_xlsx"}
    source = zipfile.ZipFile(io.BytesIO(xlsx_bytes(ROSTER_ROWS)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for item in source.infolist():
            content = source.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                content = content.replace(b"?>", b'?><!DOCTYPE x [<!ENTITY a "aaaa">]>', 1)
            z.writestr(item.filename, content)
    assert read_table(buffer.getvalue()) == {"error": "doctype"}
    many = "성명\n" + "\n".join(f"사람{i}" for i in range(MAX_ROWS + 1))
    assert read_table(many.encode()) == {"error": "too_many_rows"}
    assert sniff(b"PK\x03\x04rest") == "zip"


# ---------------------------------------------------------------- API


def officer(client):
    assert login(client).status_code == 200
    return client


def post(client, roster=None, deposits=None, *, role="province", region=None, month=MONTH, due_day="15"):
    params = {"role": role}
    if region:
        params["region"] = region
    files = {
        "roster": ("명부.xlsx", roster if roster is not None else xlsx_bytes(ROSTER_ROWS)),
        "deposits": ("입금.csv", deposits if deposits is not None else csv_bytes(DEPOSIT_ROWS, "cp949")),
    }
    return client.post(PATH, params=params, data={"month": month, "due_day": due_day}, files=files)


def table_counts():
    with models.engine.connect() as connection:
        names = inspect(connection).get_table_names()
        return {name: connection.execute(text(f'select count(*) from "{name}"')).scalar() for name in names}


def storage_files():
    root = common.STORAGE
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()) if root.exists() else []


def test_requires_an_officer_session(security):
    assert post(security).status_code == 401
    assert security.get("/api/officer/arrears/rules").status_code == 401


def test_roles_regions_and_inputs_are_checked(security):
    client = officer(security)
    assert post(client, role="town").status_code == 403
    assert post(client, role="nobody").status_code == 400
    assert post(client, role="city").status_code == 400
    assert post(client, role="city", region="서울시").status_code == 400
    assert post(client, month="2026-13").status_code == 400
    assert post(client, due_day="16").status_code == 400
    rules_view = client.get("/api/officer/arrears/rules", params={"role": "city"}).json()
    assert rules_view["monthly_amount"] == 100000 and rules_view["accepted"] == ["xlsx", "csv"]
    assert [d["day"] for d in rules_view["due_days"]] == [15, 20] and len(rules_view["regions"]) == 14
    assert client.get("/api/officer/arrears/rules", params={"role": "town"}).status_code == 403


@pytest.mark.parametrize("data,message", [
    (b"%PDF-1.4 synthetic", "PDF 입금 내역 판독은 개발 중입니다"),
    (b"\x89PNG\r\n\x1a\nsynthetic", "사진 입금 내역 판독은 개발 중입니다"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1synthetic", "엑셀 97-2003 형식(.xls)"),
])
def test_pdf_photo_and_xls_get_guidance(security, data, message):
    response = post(officer(security), deposits=data)
    assert response.status_code == 400 and message in response.json()["detail"]
    assert response.json()["detail"].startswith("입금 내역:")


def test_check_returns_result_and_sheet_without_storing_anything(security):
    client = officer(security)
    before_tables, before_files = table_counts(), storage_files()
    response = post(client)
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    assert "content-disposition" not in response.headers
    body = response.json()
    assert body["summary"] == {"unpaid": 3, "amount_mismatch": 2, "needs_review": 0, "paid": 3,
                               "unmatched_deposits": 1, "total": 8}
    assert body["scope"] == {"role": "province", "role_name": "도·청년허브센터", "region": None}
    assert body["roster"]["format"] == "xlsx" and body["deposits"]["format"] == "csv"
    assert body["deposits"]["encoding"] == "cp949"
    assert "010-0000" not in response.text and "9990001000101" not in response.text
    sheet = body["sheet"]
    assert sheet["filename"].startswith("적립금_납입확인_2026-12_전체_") and sheet["filename"].endswith(".xlsx")
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(sheet["xlsx_base64"]))) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    first = ElementTree.fromstring(xml).find("m:sheetData", ns)[0]
    assert [c.find("m:is/m:t", ns).text for c in first] == list(rules.SHEET_HEADER)
    assert "010-0000" not in xml and "9990001000101" not in xml
    assert table_counts() == before_tables and storage_files() == before_files

    city = post(client, role="city", region="군산시").json()
    assert [p["roster_no"] for p in city["participants"]] == ["R-04", "R-03"]
    assert city["sheet"]["filename"].startswith("적립금_납입확인_2026-12_군산시_")


def test_a_busy_file_worker_is_503_and_a_stopped_read_is_400(security, monkeypatch):
    client = officer(security)

    def busy(*_args, **_kwargs):
        raise ocr_gate.ReadStopped("READ_BUSY")

    monkeypatch.setattr(arrears_api.ocr_gate, "run_isolated_aside", busy)
    response = post(client)
    assert response.status_code == 503 and response.headers["retry-after"] == "10"

    def timed_out(*_args, **_kwargs):
        raise ocr_gate.ReadStopped("READ_TIMEOUT")

    monkeypatch.setattr(arrears_api.ocr_gate, "run_isolated_aside", timed_out)
    assert post(client).status_code == 400


def test_p4_source_scan_allows_only_the_arrears_save_button():
    from demo.backend.tests.run_p4_scenarios import DEMO_ROOT, OFFICER_ARREARS_ALLOWLIST, _scan
    assert set(OFFICER_ARREARS_ALLOWLIST) == {"frontend/src/pages/officer/ArrearsSheetButton.tsx"}
    for relative in OFFICER_ARREARS_ALLOWLIST:
        assert (DEMO_ROOT / relative).is_file()
    for relative in ("backend/api/arrears.py", "backend/arrears_files.py", "backend/rules/arrears.py"):
        source = (DEMO_ROOT / relative).read_text(encoding="utf-8").lower()
        assert "attachment" not in source and "download" not in source
    assert _scan(DEMO_ROOT) == []


# ---------------------------------------------------------------- 적립금 내역 확인서(12-17 도청 예시 배치, 사람마다 한 줄)

CONFIRMATION_HEADER = ["선정연도", "시군", "이름", "청년납입계좌", "납입횟수", "최종납입일", "납입금액"]
CONFIRMATION_ROWS = [
    CONFIRMATION_HEADER,
    [2026, "전주시", "김하늘", "999-0001-0001-01", 8, 46371, 100000],        # 12-15 엑셀 날짜 수 → 납입
    [2026, "전주시", "이바다", "999-0001-0002-01", 7, "2026.12.10", 100000],  # 납입, 횟수 1회 적음 메모
    [2026, "군산시", "박구름", "999-0002-0003-01", 7, "2026-11-14", 100000],  # 지난달 → 미납
    [2026, "군산시", "최노을", "999-0002-0004-01", 8, 46368, "50,000"],       # 12-12, 5만 원 → 금액 차이
    [2026, "익산시", "김하늘", "999-0003-0005-01", 8, 46373, 100000],        # 12-17 기준일 뒤 → 미납(20일 기준 납입)
    [2026, "익산시", "정새벽", "999-0003-0006-01", 8, 46362, 800000],        # 8회 × 10만 원 = 누계 → 납입(메모)
    [2026, "전주시", "강들판", "999-0001-0007-01", 0, "", ""],               # 기록 없음 → 미납
    [2026, "전주시", "조시내", "999-0001-0008-01", 8, 46391, 100000],        # 2027-01-04 → 대상 월 뒤, 확인 필요
]


def confirm(rows=CONFIRMATION_ROWS, roster_rows=None, *, region=None, due_day=15, month=MONTH):
    roster = rules.find_table(grid(roster_rows), "roster") if roster_rows is not None else None
    return rules.check(roster, rules.find_table(grid(rows), "deposits"), month=month, due_day=due_day, region=region)


def by_row(result):
    return {item["row"]: item for item in result["participants"]}


def test_confirmation_layout_is_read_without_a_roster():
    table = rules.find_table(grid(CONFIRMATION_ROWS), "deposits")
    assert rules.deposit_kind(table) == rules.KIND_CONFIRMATION
    assert table.columns == {"cohort": 0, "region": 1, "name": 2, "account": 3, "count": 4, "last_date": 5, "amount": 6}
    result = confirm()
    assert result["kind"] == "confirmation" and result["roster"] is None and result["deposits"]["kind"] == "confirmation"
    assert result["summary"] == {"unpaid": 3, "amount_mismatch": 1, "needs_review": 1, "paid": 3,
                                 "unmatched_deposits": 0, "total": 8}
    people = by_row(result)
    assert people[2]["status"] == "paid" and people[2]["last_date"] == "2026-12-15" and people[2]["count"] == 8
    assert people[2]["match_label"] == "확인서 기준(…0101)" and people[2]["deposits"][0]["counted"] is True
    assert people[3]["status"] == "paid"
    assert people[3]["notes"] == ["납입횟수 7회 — 선정연도 2026 최다 8회보다 1회 적음(이전 달 미납 의심)"]
    assert people[4]["status"] == "unpaid" and people[4]["notes"][0] == "최종납입일 2026-11-14 — 대상 월 납입 없음"
    assert people[5]["status"] == "amount_mismatch" and people[5]["notes"][0] == "부족 50,000원" and people[5]["paid"] == 50000
    assert people[6]["status"] == "unpaid" and people[6]["notes"][0].startswith("기준일(15일) 뒤 납입(12월 17일)")
    assert people[7]["status"] == "paid" and "누계" in people[7]["notes"][0] and people[7]["paid"] == 100000
    assert people[8]["status"] == "unpaid" and people[8]["notes"] == ["납입 기록 없음(최종납입일 빈 칸)"]
    assert people[9]["status"] == "needs_review" and "대상 월 뒤" in people[9]["notes"][0]
    assert [p["status"] for p in result["participants"]][:3] == ["unpaid", "unpaid", "unpaid"]
    assert any("이전 달 미납 의심" in w for w in result["warnings"])
    assert any("대상 월을 맞게 골랐는지" in w for w in result["warnings"])
    assert any("명부를 함께 올리면" in a for a in result["assumptions"])
    assert "9990001000101" not in repr(result)

    late = by_row(confirm(due_day=20))
    assert late[6]["status"] == "paid"
    january = confirm(month="2027-01")
    assert by_row(january)[2]["status"] == "unpaid" and by_row(january)[9]["status"] == "paid"  # 2027-01-04 납입


def test_confirmation_sheet_has_its_own_columns_without_contacts_or_accounts():
    result = confirm()
    header = rules.sheet_header(result)
    assert header == rules.SHEET_HEADER_CONFIRMATION
    assert header == ("상태", "성명", "생년월일", "시군", "읍면동", "명부 번호", "선정연도", "대상 월", "납입횟수", "최종납입일",
                      "납입금액", "월 납입액과 차이", "맞춘 근거", "확인할 점")
    assert not any(word in "".join(header) for word in ("연락", "전화", "계좌번호", "휴대"))
    rows = rules.sheet_rows(result)
    assert all(len(row) == len(header) for row in rows)
    paid = next(row for row in rows if row[1] == "김하늘" and row[0] == "납입")
    assert paid[6:12] == ["2026", "2026-12", 8, "2026-12-15", 100000, 0]
    assert rules.sheet_header(run()) == rules.SHEET_HEADER


def test_confirmation_with_a_roster_matches_accounts_then_masked_names():
    rows = [
        CONFIRMATION_HEADER,
        [2026, "전주시", "김*늘", "", 8, 46371, 100000],                    # 계좌 없음 → 가린 성명, 시군으로 R-01만
        [2026, "전주시", "이*다", "999-0001-0002-01", 8, 46366, 100000],    # 계좌번호 → R-02
        [2026, "군산시", "박*름", "999-0002-0003-99", 8, 46366, 100000],    # 계좌번호가 명부와 다름 → R-03 확인 필요
        [2026, "군산시", "최*을", "", 8, 46365, 100000],                    # 가린 성명 → R-04
        [2026, "전주시", "홍*동", "999-9999-9999-99", 8, 46365, 100000],    # 명부에 없음
    ]
    result = confirm(rows, ROSTER_ROWS)
    assert result["roster"]["rows"] == 8 and result["deposits"]["rows"] == 5
    people = by_no(result)
    assert people["R-01"]["status"] == "paid" and people["R-01"]["match_label"] == "가린 성명 일치"
    assert people["R-01"]["birth"] == "1998-06-15" and people["R-01"]["town"] == "효자동"
    assert people["R-02"]["match_label"] == "계좌번호 일치(…0201)"
    assert people["R-03"]["status"] == "needs_review" and "계좌번호가 명부와 다름" in people["R-03"]["notes"][0]
    assert people["R-04"]["status"] == "paid" and people["R-04"]["match"] == "masked_name"
    for missing in ("R-05", "R-06", "R-07", "R-08"):
        assert people[missing]["status"] == "needs_review"
        assert people[missing]["notes"] == ["확인서에서 찾지 못함(계좌번호·성명)"]
    assert [u["reason"] for u in result["unmatched"]] == ["계좌번호가 명부와 다름(성명은 명부에 있음)", "계좌번호가 명부에 없음"]
    assert result["summary"]["unmatched_deposits"] == 2
    assert any("찾지 못한 명부 인원이 4명" in w for w in result["warnings"])
    assert any("가린 성명으로 맞춘 사람이 2명" in w for w in result["warnings"])
    assert "010-0000" not in repr(result) and "9990001000201" not in repr(result)

    homonym = confirm([CONFIRMATION_HEADER, [2026, "", "김*늘", "", 8, 46371, 100000]], ROSTER_ROWS)
    assert by_no(homonym)["R-01"]["status"] == "needs_review" and by_no(homonym)["R-05"]["status"] == "needs_review"
    assert homonym["unmatched"][0]["reason"] == "가린 성명과 맞는 사람이 명부에 2명"


def test_confirmation_scope_errors_and_value_helpers():
    city = confirm(region="군산시")
    assert sorted(p["name"] for p in city["participants"]) == ["박구름", "최노을"]
    no_region = [[c for i, c in enumerate(row) if i != 1] for row in CONFIRMATION_ROWS]
    with pytest.raises(rules.ArrearsInputError, match="'시군' 열이 없어"):
        confirm(no_region, region="군산시")
    with pytest.raises(rules.ArrearsInputError, match="최종납입일"):
        rules.check(None, rules.find_table(grid([["이름", "납입횟수", "납입금액"], ["김하늘", 8, 100000]]), "deposits"),
                    month=MONTH, due_day=15, region=None)
    with pytest.raises(rules.ArrearsInputError, match="참여자 명부가 함께"):
        rules.check(None, rules.find_table(grid(DEPOSIT_ROWS), "deposits"), month=MONTH, due_day=15, region=None)
    odd = confirm([CONFIRMATION_HEADER, [2026, "전주시", "김하늘", "999-0001-0001-01", "여덟", "12월 즈음", 100000]])
    assert by_row(odd)[2]["status"] == "needs_review"
    assert by_row(odd)[2]["notes"][:2] == ["최종납입일을 읽을 수 없음", "납입횟수를 읽을 수 없음"]
    twice = confirm([CONFIRMATION_HEADER, [2026, "전주시", "김하늘", "999-0001-0001-01", 8, 46371, 100000],
                     [2026, "전주시", "김하늘", "999-0001-0001-01", 8, 46371, 100000]])
    assert [p["status"] for p in twice["participants"]] == ["needs_review", "needs_review"]
    assert rules.masked_name_matches("홍*동", "홍길동") and not rules.masked_name_matches("홍*", "홍길")
    assert not rules.masked_name_matches("홍*동", "홍길순") and not rules.masked_name_matches("홍길동", "홍길동")
    assert rules.masked_name_key("홍 ○ 동") == "홍*동"
    assert rules.parse_count("8회") == (8, True) and rules.parse_count(8.0) == (8, True)
    assert rules.parse_count("여덟") == (None, False) and rules.parse_count("") == (None, True)
    assert rules.cohort_text(2026.0) == "2026" and rules.cohort_text("2026년") == "2026" and rules.cohort_text(None) == ""


def test_xlsx_writer_dates_round_trip_as_excel_dates():
    from datetime import date
    data = build_xlsx("Sheet1", CONFIRMATION_HEADER, [[2026, "전주시", "김하늘", "999-0001-0001-01", 8, date(2026, 12, 15), 100000]])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert 'numFmtId="14"' in archive.read("xl/styles.xml").decode("utf-8")
    raw = read_table(data)
    assert raw["sheets"][0]["rows"][1][1][5] == 46371
    result = rules.check(None, rules.find_table(raw, "deposits"), month=MONTH, due_day=15, region=None)
    assert result["participants"][0]["last_date"] == "2026-12-15" and result["summary"]["paid"] == 1


def test_api_accepts_a_confirmation_without_a_roster(security):
    from datetime import date
    client = officer(security)
    before_tables, before_files = table_counts(), storage_files()
    rows = [[2026, r[1], r[2], r[3], r[4], date(2026, 12, 15) if r[5] == 46371 else r[5], r[6]]
            for r in CONFIRMATION_ROWS[1:]]
    data = build_xlsx("Sheet1", CONFIRMATION_HEADER, rows)
    response = client.post(PATH, params={"role": "province"}, data={"month": MONTH, "due_day": "15"},
                           files={"deposits": ("적립금 내역 확인서.xlsx", data)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "confirmation" and body["roster"] is None
    assert body["summary"] == {"unpaid": 3, "amount_mismatch": 1, "needs_review": 1, "paid": 3,
                               "unmatched_deposits": 0, "total": 8}
    assert "9990001000101" not in response.text and "999-0001-0001-01" not in response.text
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(body["sheet"]["xlsx_base64"]))) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    first = ElementTree.fromstring(xml).find("m:sheetData", ns)[0]
    assert [c.find("m:is/m:t", ns).text for c in first] == list(rules.SHEET_HEADER_CONFIRMATION)
    assert "9990001000101" not in xml and "999-0001-0001-01" not in xml
    assert table_counts() == before_tables and storage_files() == before_files

    city = client.post(PATH, params={"role": "city", "region": "군산시"}, data={"month": MONTH, "due_day": "15"},
                       files={"deposits": ("확인서.xlsx", data)}).json()
    assert sorted(p["name"] for p in city["participants"]) == ["박구름", "최노을"]

    with_roster = post(client, deposits=data)
    assert with_roster.status_code == 200 and with_roster.json()["roster"]["rows"] == 8
    alone = client.post(PATH, params={"role": "province"}, data={"month": MONTH, "due_day": "15"},
                        files={"deposits": ("입금.csv", csv_bytes(DEPOSIT_ROWS, "cp949"))})
    assert alone.status_code == 400 and "참여자 명부가 함께" in alone.json()["detail"]
    rules_view = client.get("/api/officer/arrears/rules", params={"role": "province"}).json()
    assert [(k["key"], k["roster_required"]) for k in rules_view["deposit_kinds"]] == [("transactions", True),
                                                                                       ("confirmation", False)]
