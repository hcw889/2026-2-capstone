"""Temporary database, synthetic applications and actual officer routes."""
import io
import zipfile
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from demo.backend import models
from demo.backend.api.officer_export import SHEET_COLUMNS, SHEET_MEDIA_TYPE
from demo.backend.main import app
from demo.backend.tests.test_applicant_cancel import seeded, cancel
from demo.backend.tests.test_generic_officer import submitted
from demo.backend.tests.test_generic_programs import client  # noqa: F401
from demo.backend.tests.test_job_support import add_items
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


def listing(client, program="job_package", *, role="province", all_statuses=False, **kwargs):
    params = dict(program=program, role=role, **kwargs)
    response = client.get("/api/officer/applications", params=params)
    assert response.status_code == 200, response.text
    data = response.json()
    if all_statuses:
        params.update(all_statuses=True, job_sheet_version=data["job_sheet_version"])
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
    assert rows[0] == list(SHEET_COLUMNS) and "autoFilter" not in raw
    assert client.post(PATH, json=dict(body, all_statuses=True)).status_code == 400
    assert "FAKE-CANCEL" not in raw and "synthetic.pdf" not in raw
    assert client.post(PATH, json=dict(body, program="job_package")).status_code == 409
    assert client.post(PATH, json=dict(body, program="posting_999999")).status_code == 404


def test_export_exception_is_limited_to_sheet_files():
    assert set(OFFICER_SHEET_ALLOWLIST) == {
        "backend/api/officer_export.py", "frontend/src/pages/officer/SheetExportButton.tsx",
    }


def job_application(client, number, *, region="전주시", address=None, name="가상신청", holder="가상예금주", **kwargs):
    identifier = seeded(client, number, **kwargs)
    with models.get_session() as session:
        app = session.get(models.Application, identifier)
        app.form1_json = {
            "name": name, "address": address or f"전북특별자치도 {region} 가상동 0",
            "accountHolder": holder, "bankName": "합성은행", "accountNo": f"00{number}-012-03",
            "email": "private@example.invalid", "job.signature": "synthetic-original",
        }
        session.add(app)
        session.commit()
    return identifier


def test_job_list_shows_towns_and_exports_only_city(client):
    examples = [
        ("전북 완주군 가상5로 0 102동 0000호", "완주군", ""),
        ("전주시 덕진구 송천동 0 101동", "전주시", "송천동"),
        ("전북특별자치도 전주시 덕진구 가상로 0 (우아동3가, 가상아파트) 102동", "전주시", "우아동"),
        ("전라북도 익산시 가상동로 0 제103동", "익산시", ""),
        ("완주군 봉동읍 가상리 0", "완주군", "봉동읍"),
        ("전북 완주군 이서면 전주로 0", "완주군", "이서면"),
        ("전북 익산시 가상로 0 102동 0000호 (영등동)", "익산시", "영등동"),
        ("전북 전주시 덕진구 송천1동 0", "전주시", ""),
        ("[00000] 전북특별자치도전주시완산구효자동1가 0", "전주시", "효자동"),
        ("전북 군산시 가상길 0 202동", "군산시", ""),
        ("익산대로 0 102동", "익산시", ""),
        ("전북 익산대로12길 0 (영등동)", "익산시", "영등동"),
        ("전북 완주군 익산대로 0", "완주군", ""),
        ("익산대로변빌딩 0", "", ""),
    ]
    expected = {}
    for number, (address, region, town) in enumerate(examples, 1):
        job_application(client, number, address=address)
        expected[f"FAKE-CANCEL-{number:03}"] = (region, town)
    for filters in (dict(role="province"), dict(role="city", region="완주군"), dict(role="city", region="익산시")):
        scope = {key: pair for key, pair in expected.items() if "region" not in filters or pair[0] == filters["region"]}
        params = dict(program="job_package", queue="applied", **filters)
        data = client.get("/api/officer/applications", params=params).json()
        assert {row["application_no"]: (row["region"], row["town"]) for row in data["rows"]} == scope
        for all_statuses in (False, True):
            response = client.post(PATH, json=listing(client, all_statuses=all_statuses, **params))
            assert response.status_code == 200
            rows, raw = sheet_cells(response.content)
            assert rows[0][:3] == ["신청번호", "시군", "접수일시"]
            assert {row[0]: row[1] or "" for row in rows[1:]} == {key: pair[0] for key, pair in scope.items()}
            assert all(value not in raw for value in ("읍면동", "영등동", "송천동", "봉동읍", "이서면"))
            assert "102동" not in raw and "0000호" not in raw
    town = client.get("/api/officer/applications", params={
        "role": "town", "program": "job_package", "region": "군산시", "queue": "applied",
    }).json()
    assert town["scope"]["towns"] == [] and town["rows"] == []


def test_job_tabs_and_all_statuses_export_one_row_per_number(client):
    applied = job_application(client, 1)
    selected = job_application(client, 2, decision="approve", status=models.STATUS_DECIDED)
    supplement = job_application(client, 3)
    rejected = job_application(client, 4, decision="reject", status=models.STATUS_DECIDED, name="=1+1")
    cancelled = job_application(client, 5)
    assert cancel(client, cancelled).status_code == 200
    job_application(client, 6, status=models.STATUS_DRAFT)
    add_items(applied, ("suit", 70_000), ("interview", None), ("interview", None), ("photo", 15_000))
    add_items(selected, ("certificate", 32_000))
    add_items(supplement, ("photo", 17_000))
    add_items(rejected, ("photo", 30_000))
    request = client.post(f"/api/officer/applications/{supplement}/supplement-request",
                          json={"message": "예금주 확인", "expected_revision": 1})
    assert request.status_code == 200
    header = ["신청번호", "시군", "접수일시", "구분", "신청인", "은행", "계좌번호", "지급액", "처리 상태", "보완 상태"]
    expected = []
    for number, (key, label, amount) in enumerate([
        ("applied", "신청", "165000"), ("selected", "선정", "32000"),
        ("supplement", "보완요청", "17000"), ("rejected", "반려", "20000"),
    ], 1):
        body = listing(client, queue=key)
        response = client.post(PATH, json=body)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        rows, raw = sheet_cells(response.content)
        assert len(rows) == 2 and rows[0] == header
        assert rows[1][0] == f"FAKE-CANCEL-{number:03}"
        assert rows[1][4] == ("=1+1" if key == "rejected" else "가상신청")
        assert rows[1][5:] == ["합성은행", f"00{number}-012-03", amount, label,
                               "보완 요청 중" if key == "supplement" else None]
        assert '<autoFilter ref="A1:J2"' in raw
        expected.append(rows[1])

    body = listing(client, queue="selected", all_statuses=True, sort="submitted", page_size=1)
    response = client.post(PATH, json=body)
    rows, raw = sheet_cells(response.content)
    assert rows == [header, *expected]
    assert rows[1][3] == "면접비 1회차, 면접비 2회차, 면접정장비 1회차, 면접사진비 1회차"
    assert rows[1][4] == rows[2][4] == "가상신청" and rows[1][0] != rows[2][0]
    assert rows[4][4] == "=1+1"
    xml = ElementTree.fromstring(raw)
    assert xml.find("m:autoFilter", NS).get("ref") == "A1:J5"
    assert xml.find(".//m:c[@r='G2']", NS).get("t") == "inlineStr"
    assert xml.find(".//m:c[@r='H2']/m:v", NS).text == "165000"
    assert xml.find(".//m:f", NS) is None
    assert all(text not in raw for text in ("가상예금주", "private@example", "synthetic-original", "가상 메모", "예금주 확인"))


def test_job_all_statuses_scope_empty_tab_and_stale_list(client):
    first = job_application(client, 1)
    job_application(client, 2, region="군산시")
    job_application(client, 3, day=4)
    job_application(client, 4, name="검색제외")
    job_application(client, 5, decision="approve", status=models.STATUS_DECIDED)
    filters = dict(role="city", region="전주시", q="가상신청", submitted_from="2026-11-01",
                   submitted_to="2026-11-03", sort="latest", all_statuses=True)
    empty = listing(client, queue="supplement", **filters)
    assert empty["visible"] == [] and empty["total"] == 0
    rows, raw = sheet_cells(client.post(PATH, json=empty).content)
    assert [r[0] for r in rows[1:]] == ["FAKE-CANCEL-005", "FAKE-CANCEL-001"]
    assert "002-012-03" not in raw
    assert client.post(PATH, json=dict(empty, all_statuses=False)).status_code == 422
    body = listing(client, queue="selected", **filters)
    assert TestClient(app).post(PATH, json=body).status_code == 401
    assert client.post(PATH, json=dict(body, role="town")).status_code == 403
    assert client.post(PATH, json=dict(body, role="province")).status_code == 409
    assert client.post(PATH, json=dict(body, region="군산시")).status_code == 409
    assert client.post(PATH, json=dict(body, job_sheet_version=None)).status_code == 409
    assert client.post(PATH, json=dict(body, visible=[])).status_code == 422
    assert client.post(PATH, json=dict(body, visible=[dict(body["visible"][0], revision=99)])).status_code == 409
    assert client.post(PATH, json=dict(body, accountNo="000")).status_code == 422
    # 다른 탭이 바뀌면 전체 저장만 중단한다. 선택한 탭의 보이는 행은 그대로다.
    assert client.post(f"/api/officer/applications/{first}/supplement-request",
                       json={"message": "확인 요청", "expected_revision": 1}).status_code == 200
    assert client.post(PATH, json=body).status_code == 409
    assert client.post(PATH, json=dict(body, all_statuses=False)).status_code == 200


def test_job_sheet_checks_current_page_and_exports_every_matching_page(client):
    job_application(client, 1)
    job_application(client, 2, decision="reject", status=models.STATUS_DECIDED)
    job_application(client, 3)
    for all_statuses, numbers in [(False, [3, 1]), (True, [3, 2, 1])]:
        body = listing(client, queue="applied", page=2, page_size=1, sort="latest", all_statuses=all_statuses)
        assert len(body["visible"]) == 1
        rows, _ = sheet_cells(client.post(PATH, json=body).content)
        assert [row[0] for row in rows[1:]] == [f"FAKE-CANCEL-{n:03}" for n in numbers]
        assert client.post(PATH, json=dict(body, page=1)).status_code == 409
