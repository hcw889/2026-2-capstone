# One backend for the applicant and officer frontends

## Scenario: applicant submissions appear in the officer database

### 1. Scope / Trigger

Apply when changing `demo/backend/api/applications.py`, `api/documents.py`,
`api/review.py`, the applicant projection in `api/common.py`, any test that
reads an applicant response, or the run instructions. This repository's backend
serves two frontends: the officer frontend in this repository and the applicant
frontend of `26-2-savings-applicant`. The contract crosses repositories, so
changes need this depth.

### 2. Signatures

Run topology (development):

```bash
python -m uvicorn demo.backend.main:app --env-file .env --reload --port 8000   # this repository root
npm run dev                                               # ../savings-applicant/demo/frontend → 5173
npm run dev -- --port 5174                                # demo/frontend of this repository
```

`.env` must hold `OFFICER_PASSWORD` and `OFFICER_SESSION_SECRET` for the officer
screen; see [Access control](./access-control.md).

API by audience:

- Applicant: `/api/applications…` (routers `applications`, `documents`, `forms`, `review`, `subsidy`) and `/api/programs/{code}/criteria`.
- Officer: `/api/officer…` and `/api/files/{document_id}`.

Functions:

- `api.common.REUPLOAD_CODES`, `api.common.applicant_findings(findings) -> list[dict]` — the applicant projection, see [Applicant submission](./applicant-submission.md).
- `api.common.document_fact(d) -> dict` — internal facts including the stored `findings`; never returned by an applicant endpoint.
- `demo.backend.tests.test_portal_uploads.assert_upload_status(data, expected)` — asserts the stored verdict and its public projection together.

### 3. Contracts

- One process and one database: this repository's `demo/demo.db` and `demo/storage/`. Nothing is copied between repositories.
- Both frontends' Vite proxies send `/api` to `http://localhost:8000`. No frontend code changes for the linked run.
- Access follows [Access control](./access-control.md): the applicant frontend carries the owner cookie (`Path=/api`) issued by `POST /api/applications`; the officer frontend logs in and carries `savings_officer_session`. Browsers share localhost cookies across ports, so one browser may hold both; each guard reads only its own cookie.
- Applicant responses follow [Applicant submission](./applicant-submission.md): document `status` is `UPLOADED` or `REUPLOAD_REQUIRED`; findings are the allowlisted FAIL entries only; no review notice, read value, detected type, `ocr_confidence`, eligibility blockers, self-check detail or threshold notes.
- Stored outcomes keep the engine's values: `Document.stage1_status`, `Document.findings_json` and `Review` rows follow [Confirmed failure filtering](./failure-filtering.md) and are never rewritten for the applicant projection.
- Officer responses do not use applicant projections. `api/officer.py` reads `checklist_for`, `list_documents`, `list_documents_bulk`, `load_application`, `subsidy_estimate` and `form_links`.
- A submitted application is visible to the officer immediately (`Application.status != draft`). An officer decision is stored in `Review` and shown by `GET /api/applications/{id}/status`.
- The applicant API code exists in both repositories with the same content: `api/applications.py`, `api/documents.py`, `api/review.py` and the applicant projection in `api/common.py`. A change in one repository must be applied to the other.

### 4. Validation & Error Matrix

| Condition | Result |
|---|---|
| The applicant repository's backend is started on 8000 instead of this one | submissions go to that repository's database and are assessed by its rules; nothing new appears on this officer screen |
| Both backends are started | the second cannot bind port 8000 |
| A test asserts an internal verdict through an applicant response `status` | fails, because applicant responses carry `UPLOADED` / `REUPLOAD_REQUIRED`; use `assert_upload_status` or read the stored row or the officer API |
| An applicant endpoint returns `document_fact` output or unfiltered stored findings | defect: internal judgment leaks to the applicant |
| A new FAIL code must make the applicant upload again | add it to `REUPLOAD_CODES` in both repositories with tests; otherwise the applicant sees `UPLOADED` and only the officer sees the FAIL |
| The applicant API is changed in one repository only | the linked run and the applicant repository's standalone run behave differently |
| This backend is started without `--env-file .env` | the officer screen shows the 503 configuration message; the applicant screen works |
| The applicant repository's backend is run alone | no owner or officer checks: access control exists only in this repository (task decision D1) |

### 5. Good / Base / Bad Cases

- Good: an applicant uploads a low-quality but readable resident abstract. The stored finding is `LOW_IMAGE_QUALITY` with `NEEDS_REVIEW`, the applicant sees `UPLOADED` and can submit, and the officer list shows the application for checking.
- Base: only the officer frontend runs against this backend. Officer-only work is unchanged.
- Bad: restoring `"status": d.stage1_status` in `document_dict` to make an officer-side test pass.

### 6. Tests Required

- `tests/test_applicant_submission_policy.py`, `tests/test_applicant_supplement_projection.py`, `tests/test_applicant_failure_findings.py`: the applicant boundary.
- `tests/test_quality_assessment_parity.py`, `tests/test_payment_paging.py`, `tests/test_payment_paging_refinement.py`: stored verdicts through `assert_upload_status`, final-check blockers, submit status code and officer detail.
- `tests/test_officer_frontend_integration.py` and the officer API tests: officer responses unchanged.
- `tests/test_access_control.py`: owner and officer boundaries for every applicant and officer route.
- A screen check with both frontends on an isolated temporary database: submit, officer list and detail, officer decision, applicant my page. Synthetic documents only.

### 7. Wrong vs Correct

Wrong:

```python
response = client.post(f"/api/applications/{aid}/documents", ...).json()
assert response["status"] == "FAIL"
```

Correct:

```python
assert_upload_status(response, "FAIL")   # stored stage1_status plus the public projection
```

Wrong: starting the applicant repository's backend to demonstrate the linked flow.

Correct: start this repository's backend on port 8000 and attach both frontends.

### 2026-12-17 두배적금 거주지 판정

- 심사 엔진은 서식1 주소의 앞쪽 행정구역을 읽는다. 도로명에 들어 있는 지명은 시군이나 관할 권한의 근거가 될 수 없다. 주소 원문은 사유 메시지에 포함하지 않는다.
- 명시된 도외 주소는 부적합이다. 시군이 불분명하거나 신뢰할 수 있는 초본의 현재 시도와 충돌하면 REGION_UNCONFIRMED로 남기고 담당자 자격 항목에는 미확인 값을 쓴다. 별도의 확정 부적합은 그대로 유지한다.
- 기존 신청의 판독과 심사 기록은 바꾸지 않는다. 현재 통합 개발 서버는 savings-officer가 두 화면을 모두 담당한다. savings-applicant의 보존용 백엔드는 실행하지 않는다.
