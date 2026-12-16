# Stored paths never leave the server (11-28)

서버의 저장 경로(저장소 위치, 신청번호가 든 폴더, 올린 파일 이름, 임시 파일 이름)가 응답·오류 문장·로그로 나가지 않게
하는 규칙이다. 저장된 행은 고치지 않는다 — 응답할 때 가린다.

## 무엇이 저장돼 있나

- 11-28 이전의 행: 열지 못한 파일의 `ocr_json.fields["판독실패"]`에 PDF·그림 라이브러리의 예외 문장(연 파일의 **절대 경로**)이
  그대로 들어 있다. 코드 이력으로 확인한 유일한 절대 경로 저장 지점이다. 지금은 예외 종류 이름만 저장한다.
- 저장소 기준 상대 경로(`storage/documents/…`, `storage/signatures/…`)는 설계상 저장한다: `Document.file_path`,
  `Consent.signature_path`, `identity_json.pledge_signature_path`, `Application.written_forms_archive_path`.

## 규칙

| 노출면 | 규칙 |
|---|---|
| 신청자 응답(`api/common.document_dict`) | 판독값은 싣지 않음, 판정 사유는 확정 부적합만 code·message·how_to_fix·link·severity만. 파일은 이름(basename)과 `/api/files/<id>` 주소만. 결과 전체에 `without_storage_paths` |
| 신청자 응답의 본인인증 정보(두배적금) | `applicant_identity`: 서약 서명의 저장 위치 대신 `identity-pledge.<확장자>` (youth는 전부터 API 주소로 내보낸다) |
| 담당자 응답(`api/officer._document_view`) | `판독실패`는 `without_open_error_text`(과거 문장 → 경로 없는 문장), 그 밖의 판독값·대체 사유·판정 사유는 `without_storage_paths` |
| youth 담당자 서식 편집 응답 | `layout`에서 `template`(서식 파일 저장 위치)을 뺀다. 파일은 `file_url`로 연다 |
| 원본 열람 오류(`api/files`) | 고정 문구. 저장소 밖을 가리키는 `file_path`는 400, 없는 파일은 404, 경로를 싣지 않는다 |
| DB 오류 문장 | 엔진을 `hide_parameters=True`로 만든다(SQL 인자 = 저장 경로·판독값·신청서 입력값) |
| 판독 작업 프로세스 → 서버 | 예외는 클래스 이름만 넘긴다(`ocr_gate.ReadError`) |
| 저장 파일 이름 | 200바이트(UTF-8)로 자른다(확장자 유지). 파일 시스템 한도를 넘는 이름이 저장 단계의 OS 오류(저장 경로 전체가 든 문장)로 로그에 남던 것을 막는다 |
| 접근 로그(youth) | 요청 주소의 질의 문자열을 `?(생략)`으로 남긴다(담당자 목록 검색어 = 신청자 이름·신청 번호) |
| `/api/health` | 판독 실행 상태의 개수·상태 이름만 |
| 복구 로그(`upload_journal`) | 한 일의 이름과 개수만 |

`without_storage_paths`(공통, `ocr/base.py`): 문자열·dict·list 안쪽까지 아래 모양을 `(저장 경로 생략)`으로 바꾼다.

- 저장소 폴더를 지나는 절대 경로: 드라이브·루트·네트워크 경로의 시작부터(앞부분에 공백이 있어도) `/storage/`를 지나 공백 전까지
- 앞에 다른 폴더가 붙은 상대 경로(`demo/storage/…`), 저장소 기준 상대 경로(`storage/documents/…`·`storage/signatures/…`·`storage/forms_exports/…`)
- 업로드 임시 파일 이름(`jeonbuk-upload-…`)

날짜(`2026/11/28`)·쪽 표기(`1/3`)·주소·인터넷 주소(`/storage/`가 든 주소 포함)·사유 코드는 그대로다. 지금 저장되는 값에는
걸릴 것이 없다 — 과거 행과 앞으로의 누락에 대한 두 번째 방어다. 한계: 따옴표 없이 적힌 경로에서 **파일 이름 안의 공백
뒤쪽**은 경로의 끝을 알 수 없어 남는다(라이브러리 오류 문장은 경로를 따옴표로 감싼다).

## 진단 근거로 남기는 것

담당자 화면과 로그에는 원인을 추적할 값이 남는다: 판독 계층·엔진, 대체 사유 코드(`RESOURCE_LIMIT:READ_TIMEOUT`,
`LOCALOCR_EXCEPTION:<클래스 이름>` 등), 판정 사유 코드, 작업 프로세스 종료 사유별 횟수, 복구가 한 일의 개수.
경로·파일 이름·인증값·서류 내용은 싣지 않는다.

## 남은 것

- 처리하지 못한 예외의 추적 기록(서버 로그)에는 코드 파일 경로와 예외 문장이 남는다. 저장 단계의 OS 오류처럼 예외 문장에
  저장 경로가 드는 경우가 있다(파일 이름 길이는 위에서 막았다). 로그는 운영자만 본다.
- 과거 행의 원문은 DB와 그 백업에 그대로 있다.

## 시험

`demo/backend/tests/test_storage_path_exposure.py`(두 저장소 같은 파일), `test_unreadable_reason_privacy.py`.
