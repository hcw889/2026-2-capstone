"""실서버 API 연기 시험 (합성 서류만). scripts/run-savings.sh·run-youth.sh로 띄운 서버에 신청자처럼 업로드하고 결과를 확인한다.

usage (저장소 루트): apps/savings-officer/.venv/bin/python scripts/e2e_smoke.py [savings] [youth]

서버마다:
  1. 신청 생성 → 데모 본인인증(김전북/1999-01-01) → 업로드
       초본-글자층.pdf  기대 NEEDS_REVIEW (글자층 판독, D10 초본 자동 PASS 보류 RESIDENT_ABSTRACT_MANUAL_REVIEW)
       초본-스캔.png    기대 NEEDS_REVIEW (실제 own ONNX OCR, 스캔 안전장치)
     다른 신청(본인인증 나다른)에 같은 글자층 초본 → 기대 FAIL (IDENTITY_MISMATCH, 확정 FAIL 그대로)
  2. 저장된 판정·사유·판독 계층을 DB에서 읽기 전용으로 확인 (apps/<앱>/demo/demo.db)
  3. 신청자 응답 범위: 두 사업 모두 UPLOADED/REUPLOAD_REQUIRED만 — 판독값·담당자 확인 사유·담당자 근거(detail)는 없다
  4. 원본 접근: 소유 신청자 = 올린 파일과 같은 바이트, 다른 신청자·로그인 안 한 담당자 = 거부, 로그인한 담당자 = 같은 바이트
합성 파일은 handoff/verification/make_upload_set.py로 .run/e2e-smoke/에 만든다. 마지막 줄 E2E_SMOKE_OK 또는 E2E_SMOKE_FAILED.
"""
from __future__ import annotations

import base64
import json
import sqlite3
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".run" / "e2e-smoke"
TARGETS = {
    "savings": {"base": "http://127.0.0.1:8000", "program": "double_savings", "app": ROOT / "apps/savings-officer"},
    "youth": {"base": "http://127.0.0.1:8010", "program": "job_package", "app": ROOT / "apps/youth"},
}
HOLD = "RESIDENT_ABSTRACT_MANUAL_REVIEW"
failures: list[str] = []


def check(ok: bool, label: str) -> None:
    print(("  OK   " if ok else "  FAIL ") + label, flush=True)
    if not ok:
        failures.append(label)


def signature_png() -> str:
    """서약 서명 대신 쓰는 합성 PNG(가로선 하나)."""
    width, height = 120, 40
    rows = b"".join(b"\x00" + bytes(255 if not (18 <= y <= 21 and 10 <= x <= 110) else 0 for x in range(width))
                    for y in range(height))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


def officer_password(app: Path) -> str:
    for line in (app / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("OFFICER_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"{app}/.env에 OFFICER_PASSWORD 없음")


def stored(app: Path, document_id: int) -> dict:
    with sqlite3.connect(f"file:{app / 'demo/demo.db'}?mode=ro", uri=True) as db:
        status, findings, ocr = db.execute(
            "select stage1_status, findings_json, ocr_json from document where id=?", (document_id,)).fetchone()
    ocr = json.loads(ocr or "{}")
    return {"status": status, "codes": [f.get("code") for f in json.loads(findings or "[]")],
            "tier": ocr.get("tier"), "engine": ocr.get("engine"), "confidence": ocr.get("confidence")}


def new_application(base: str, program: str, name: str) -> tuple[httpx.Client, int]:
    client = httpx.Client(base_url=base, timeout=600)
    created = client.post("/api/applications", json={"program_code": program})
    created.raise_for_status()
    aid = created.json()["id"]
    verified = client.post(f"/api/applications/{aid}/identity", json={
        "name": name, "birth": "1999-01-01", "phone": "01000000000", "pledge": True,
        "signature_data_url": signature_png(), "signature_kind": "electronic"})
    verified.raise_for_status()
    client.put(f"/api/applications/{aid}/doc-context", json={"work_category": "직장가입자"})  # 두배적금 근로유형(youth는 무시)
    return client, aid


def upload(client: httpx.Client, aid: int, path: Path) -> dict:
    kind = "image/png" if path.suffix == ".png" else "application/pdf"
    response = client.post(f"/api/applications/{aid}/documents", data={"slot_key": "resident_abstract",
                           "declared_issue_date": "2026-03-03"}, files={"file": (path.name, path.read_bytes(), kind)})
    response.raise_for_status()
    return response.json()


def run(name: str, target: dict) -> None:
    base, program, app = target["base"], target["program"], target["app"]
    print(f"== {name} ({base})", flush=True)
    health = httpx.get(base + "/api/health", timeout=10).json()
    check(health.get("status") == "ok", f"health ok, OCR worker={health.get('ocr', {}).get('worker')}")
    client, aid = new_application(base, program, "김전북")
    cases = [("초본-글자층.pdf", "NEEDS_REVIEW", "pdftext"), ("초본-스캔.png", "NEEDS_REVIEW", "own")]
    uploaded = {}
    for file, expect, engine in cases:
        path = WORK / file
        body = upload(client, aid, path)
        row = stored(app, body["document_id"])
        uploaded[file] = (body["document_id"], path.read_bytes())
        check(row["status"] == expect and HOLD in row["codes"],
              f"{file}: stored {row['status']} {row['codes']} (기대 {expect} + {HOLD})")
        check(row["engine"] == engine, f"{file}: 판독 {row['tier']}/{row['engine']} (기대 엔진 {engine}), 신뢰도 {row['confidence']}")
        findings_text = json.dumps(body.get("findings", []), ensure_ascii=False)
        check(all("detail" not in finding for finding in body.get("findings", [])), f"{file}: 신청자 응답에 담당자 근거 없음")
        check("D10" not in findings_text and "글자층" not in findings_text, f"{file}: 신청자 안내 문구에 안전장치 설명 없음")
        check(body["status"] == "UPLOADED" and body["findings"] == []
              and not {"review_notices", "extracted", "detected_doc_type"} & set(body),
              f"{file}: 신청자 상태 {body['status']}, 판독값·확인 사유 없음")
    other, other_aid = new_application(base, program, "나다른")
    body = upload(other, other_aid, WORK / "초본-글자층.pdf")
    row = stored(app, body["document_id"])
    check(row["status"] == "FAIL" and "IDENTITY_MISMATCH" in row["codes"] and HOLD not in row["codes"],
          f"타인 신원 초본: stored {row['status']} {row['codes']} (기대 FAIL, IDENTITY_MISMATCH 그대로)")
    # 같은 칸에 다시 올리면 앞 서류는 교체된다(새 번호). 원본 확인은 칸의 현재 서류(마지막에 올린 스캔)로 한다.
    doc_id, data = uploaded["초본-스캔.png"]
    replaced_id = uploaded["초본-글자층.pdf"][0]
    check(client.get(f"/api/files/{replaced_id}").status_code in (403, 404, 410), "교체된 앞 서류 원본은 더 나오지 않음")
    check(client.get(f"/api/files/{doc_id}").content == data, "소유 신청자 원본 = 올린 파일")
    check(other.get(f"/api/files/{doc_id}").status_code in (401, 403, 404), "다른 신청자 원본 접근 거부")
    officer = httpx.Client(base_url=base, timeout=60)
    check(officer.get(f"/api/files/{doc_id}").status_code in (401, 403, 404), "로그인 안 한 담당자 원본 접근 거부")
    login = officer.post("/api/officer/login", json={"password": officer_password(app)})
    check(login.status_code == 200, f"담당자 로그인 {login.status_code}")
    check(officer.get(f"/api/files/{doc_id}").content == data, "담당자 원본 확인 = 올린 파일")


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(ROOT / "apps/savings-officer/.venv/bin/python"), str(ROOT / "handoff/verification/make_upload_set.py"),
                    str(WORK)], cwd=ROOT / "apps/savings-officer", check=True, capture_output=True)
    for key in sys.argv[1:] or list(TARGETS):
        run(key, TARGETS[key])
    print("E2E_SMOKE_OK" if not failures else f"E2E_SMOKE_FAILED ({len(failures)})")
    sys.exit(1 if failures else 0)
