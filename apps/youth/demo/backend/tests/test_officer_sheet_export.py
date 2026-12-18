"""Temporary database, synthetic applications and actual officer routes."""
import io
import zipfile
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from demo.backend.api.officer_export import SHEET_COLUMNS, SHEET_MEDIA_TYPE
from demo.backend.main import app
from demo.backend.tests.test_applicant_cancel import seeded, cancel
from demo.backend.tests.test_generic_officer import submitted
from demo.backend.tests.test_generic_programs import client  # noqa: F401
from demo.backend.tests.run_p4_scenarios import OFFICER_SHEET_ALLOWLIST
from demo.backend.xlsx_sheet import build_xlsx

PATH = "/api/officer/application-sheet.xlsx"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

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


def listing(client, program="job_package", **kwargs):
    params = dict(program=program, role="province", **kwargs)
    response = client.get("/api/officer/applications", params=params)
    assert response.status_code == 200, response.text
    data = response.json()
    return {
        **params, "page": data["page"], "page_size": data["page_size"], "total": data["total"],
        "visible": [{"application_id": r["application_id"], "revision": r["revision"]} for r in data["rows"]],
    }


def test_real_sheet_scope_order_and_versions(client):
    first = seeded(client, 1, final="FAIL")
    seeded(client, 2, final="PASS")
    third = seeded(client, 3)
    assert cancel(client, third).status_code == 200
    body = listing(client, page_size=1, page=2, sort="latest")
    assert body["visible"][0]["application_id"] == first
    assert TestClient(app).post(PATH, json=body).status_code == 401
    assert client.post(PATH, json=dict(body, role="town")).status_code == 403
    assert client.post(PATH, json=dict(body, program="double_savings")).status_code == 404
    assert client.post(PATH, json=dict(body, role="city", region="군산시")).status_code == 409
    for field in ({"total": 3}, {"visible": [{"application_id": first, "revision": 999}]}):
        assert client.post(PATH, json={**body, **field}).status_code == 409
    assert client.post(PATH, json=dict(body, name="임의값")).status_code == 422
    response = client.post(PATH, json=dict(body, role="city", region="전주시"))
    assert response.status_code == 200
    assert response.headers["content-type"] == SHEET_MEDIA_TYPE
    assert "no-store" in response.headers["cache-control"]
    assert "filename*=" in response.headers["content-disposition"]
    rows, raw = sheet_cells(response.content)
    assert rows[0] == list(SHEET_COLUMNS)
    assert [r[0] for r in rows[1:]] == ["FAKE-CANCEL-002", "FAKE-CANCEL-001"]
    assert [r[4] for r in rows[1:]] == ["적합", "확인 필요"]
    assert all(value not in raw for value in ["가상신청", "가상 메모", "/api/", "부적합"])
    response = client.post(PATH, json=listing(client, q="002", queue="pass"))
    assert len(sheet_cells(response.content)[0]) == 2


def test_generic_sheet_only_exports_requested_posting(client, monkeypatch):
    posting, application, _ = submitted(client, monkeypatch)
    seeded(client, 4)
    body = listing(client, f"posting_{posting['id']}")
    response = client.post(PATH, json=body)
    assert response.status_code == 200
    rows, raw = sheet_cells(response.content)
    assert len(rows) == 2 and rows[1][0] == application["application_no"]
    assert "FAKE-CANCEL" not in raw and "synthetic.pdf" not in raw
    assert client.post(PATH, json=dict(body, program="job_package")).status_code == 409
    assert client.post(PATH, json=dict(body, program="posting_999999")).status_code == 404


def test_export_exception_is_limited_to_sheet_files():
    assert set(OFFICER_SHEET_ALLOWLIST) == {
        "backend/api/officer_export.py", "frontend/src/pages/officer/SheetExportButton.tsx",
    }
