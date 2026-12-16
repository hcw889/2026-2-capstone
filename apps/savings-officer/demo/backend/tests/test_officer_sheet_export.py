"""Synthetic officer list sheet (bundle B3): standard-library xlsx, list scope and P4 allowlist.

The sheet carries only the configured list columns (no originals, no file URLs, no applicant
form values such as names), follows the officer list scope, and only city/province roles get it.
"""
import io
import zipfile
from urllib.parse import unquote
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from demo.backend.api.officer_export import SHEET_COLUMNS, SHEET_MEDIA_TYPE
from demo.backend.main import app
from demo.backend.tests.test_access_control import security  # noqa: F401  (pytest fixture)
from demo.backend.tests.test_officer_forms_access import officer_client, submitted
from demo.backend.tests.test_officer_supplement_request import detail, enable_supplement, request, two_targets
from demo.backend.xlsx_sheet import build_xlsx, column_letter

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
PATH = "/api/officer/application-sheet.xlsx"


def sheet_cells(content: bytes) -> tuple[list[list[str | None]], str]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = set(archive.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels",
                "xl/styles.xml", "xl/worksheets/sheet1.xml"} <= names
        raw = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    rows = []
    for row in ElementTree.fromstring(raw).find("m:sheetData", NS):
        cells = []
        for cell in row:
            text = cell.find("m:is/m:t", NS)
            value = cell.find("m:v", NS)
            cells.append(text.text if text is not None else value.text if value is not None else None)
        rows.append(cells)
    return rows, raw


def test_column_letters():
    assert [column_letter(i) for i in (0, 25, 26, 51, 701, 702)] == ["A", "Z", "AA", "AZ", "ZZ", "AAA"]


def test_text_stays_text_numbers_stay_numbers_and_xml_is_safe():
    content = build_xlsx("합성/시트:이름*이 아주 긴 경우에도 서른한 글자 안으로", ["항목", "값"], [
        ["=HYPERLINK(\"http://example.invalid\")", 5],
        ["<&>\"'", None],
        ["제어\x01문자\x0b", 2.5],
    ])
    rows, raw = sheet_cells(content)
    assert rows[0] == ["항목", "값"]
    assert rows[1] == ["=HYPERLINK(\"http://example.invalid\")", "5"]
    assert rows[2] == ["<&>\"'", None]
    assert rows[3] == ["제어문자", "2.5"]
    assert "<f>" not in raw  # formulas are never written; leading '=' stays inline text
    assert 's="1"' in raw.split("</row>")[0]  # header row uses the bold style
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        workbook = archive.read("xl/workbook.xml").decode("utf-8")
    name = ElementTree.fromstring(workbook).find("m:sheets/m:sheet", NS).get("name")
    assert len(name) <= 31 and "/" not in name and ":" not in name and "*" not in name


def test_row_width_must_match_header():
    with pytest.raises(ValueError):
        build_xlsx("합성", ["a", "b"], [["only one"]])


def test_province_sheet_has_configured_columns_and_no_originals_or_names(security):
    aid = submitted(security)
    officer = officer_client()
    data = detail(officer, aid, role="province")
    response = officer.get(PATH, params={"role": "province"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == SHEET_MEDIA_TYPE
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert unquote(disposition.split("filename*=UTF-8''", 1)[1]).startswith("두배적금_신청목록_")
    assert "no-store" in response.headers["cache-control"]
    rows, raw = sheet_cells(response.content)
    assert rows[0] == [title for title, _ in SHEET_COLUMNS]
    assert len(rows) == 2
    assert rows[1][0] == data["application_no"]
    for forbidden in ("/api/files", "file_url", "가상신청"):
        assert forbidden not in raw, forbidden


def test_supplement_state_column_follows_the_request(security):
    aid = submitted(security)
    enable_supplement(aid)
    officer = officer_client()
    data = detail(officer, aid)
    assert request(officer, aid, {"expected_revision": data["revision"], "role": "city", "targets": two_targets(data)}).status_code == 200
    rows, _ = sheet_cells(officer.get(PATH, params={"role": "province"}).content)
    supplement_column = [title for title, _ in SHEET_COLUMNS].index("보완 상태")
    assert rows[1][supplement_column] == "보완 요청 중"


@pytest.mark.parametrize("role,status", [("town", 403), ("mayor", 400)])
def test_town_role_and_unknown_role_are_refused(security, role, status):
    submitted(security)
    assert officer_client().get(PATH, params={"role": role}).status_code == status


def test_city_role_uses_the_same_scope_as_the_list(security):
    submitted(security)
    officer = officer_client()
    listing = officer.get("/api/officer/applications", params={"role": "city", "program": "double_savings", "page_size": 200}).json()
    region = listing["scope"]["region"]
    response = officer.get(PATH, params={"role": "city", "region": region})
    assert response.status_code == 200, response.text
    rows, _ = sheet_cells(response.content)
    assert [row[0] for row in rows[1:]] == [row["application_no"] for row in listing["rows"]]


def test_sheet_requires_an_officer_session(security):
    submitted(security)
    response = TestClient(app).get(PATH, params={"role": "province"})
    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"


def test_p4_source_scan_allows_only_the_two_sheet_files():
    from demo.backend.tests.run_p4_scenarios import DEMO_ROOT, OFFICER_SHEET_ALLOWLIST, _scan
    assert set(OFFICER_SHEET_ALLOWLIST) == {"backend/api/officer_export.py", "frontend/src/pages/officer/SheetExportButton.tsx"}
    for relative in OFFICER_SHEET_ALLOWLIST:
        assert (DEMO_ROOT / relative).is_file(), relative
    assert _scan(DEMO_ROOT) == []


def test_visible_sheet_preserves_order_empty_results_and_scope(security):
    from datetime import datetime
    from demo.backend import models

    with models.get_session() as session:
        for number in range(3):
            row = models.Application(application_no=f"FAKE-SHEET-{number}", program_code="double_savings",
                                     form1_json={"address": "전북특별자치도 전주시 가상동 0", "name": "가상신청"},
                                     submitted_at=datetime(2026, 1, 1 + number), status="submitted")
            session.add(row)
            session.flush()
            session.add(models.Review(application_id=row.id, final_status="PASS" if number == 1 else "NEEDS_REVIEW"))
        session.commit()
    officer = officer_client()
    listing = officer.get("/api/officer/applications", params={"role": "province", "program": "double_savings"}).json()
    subset = [row for row in reversed(listing["rows"]) if row["ai_status"] != "PASS"]
    assert len(subset) == 2
    visible = [{"application_id": row["application_id"], "revision": row["revision"]} for row in subset]
    response = officer.post(PATH, json=visible)
    assert response.status_code == 200
    cells, raw = sheet_cells(response.content)
    assert [row[0] for row in cells[1:]] == [row["application_no"] for row in subset]
    assert "가상신청" not in raw and "FAKE-SHEET-1" not in raw
    assert len(sheet_cells(officer.post(PATH, json=[]).content)[0]) == 1
    assert officer.post(PATH, json=[visible[0], visible[0]]).status_code == 409
    assert officer.post(PATH, json=[{**visible[0], "revision": 99}]).status_code == 409
    assert officer.post(PATH, json=[{**visible[0], "score": 100}]).status_code == 422
    assert officer.post(PATH, params={"role": "city", "region": "군산시"}, json=visible).status_code == 409
    assert officer.post(PATH, params={"role": "town"}, json=visible).status_code == 403
    assert TestClient(app).post(PATH, json=visible).status_code == 401
