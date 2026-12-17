# 04 안전장치와 설계 불변식

2026-12-17 변경 사항은 [PDF 대조](33-pdf-render-match.md)에 정리했습니다. 대조를 통과하지 못한 경우 아래 보류 규칙을 적용합니다.

2026-12-01 D10-b 후속: 비초본 글자층 PDF의 자동 PASS도 임시 보류합니다. 현재 경계·과거 값 재사용 방어·추가 검토 비용은 [22](22-nonresident-pdf-safety.md)를 함께 확인하세요.

[← START HERE](README.md)

각 안전장치는 **실제로 재현한 결함** 때문에 들어왔습니다. 단순해 보인다는 이유로 지우거나 완화하면 그 결함이 돌아옵니다.
고치기 전에 해당 행의 spec(왜·실측 근거)과 코드 주석(불변식), 시험을 먼저 봅니다. 공통 OCR(◆)은 officer·youth를 함께 바꾸고 manifest를 다시 씁니다.
번호: S = 판독, E = 실행·자원, I = 데이터 무결성, B = 사업 정책 분리(08의 D1–D10 결정 사항, 09의 R1–R12 전달 항목과 다른 번호입니다).

spec 링크의 기준은 `apps/savings-officer/.trellis/spec/backend/`입니다(공통 spec은 `apps/youth`에도 같은 내용). 시험은 각 앱의 `demo/backend/tests/` 기준입니다.

## 1. 판독 안전장치

| # | 안전장치 | 막는 사고 (도입 근거) | 지켜야 할 불변식 | 코드 | 시험 | spec |
|---|---|---|---|---|---|---|
| S1 ◆ | **FixtureOcr 기본 꺼짐** | 11-26: 파일 이름만 같은 파일·다시 만든 시연 샘플이 실서버에서 고정 결과(검증 생략 → 자동 적합)를 받음 | 서버 경로에서 fixture를 켜지 않는다. 환경변수로 켤 수 없다. 꺼진 프로세스의 fixture 결과는 `FIXTURE_DISABLED`로 버린다 | `ocr/fixture.py`, `ocr/__init__.py` | `test_fixture_ocr_isolation` | (코드 docstring) |
| S2 ◆ | **스캔 초본 자동 PASS 금지** (`SCAN_ABSTRACT_REVIEW_GUARD`, Phase 1) | 이미지에서 마지막 이력 줄이 빠지고 '이하 여백'만 남은 초본이 순번·끝 표시만으로는 정상과 구분되지 않음 | 글자층 대조 근거 없이 스캔 OCR에 의존하는 초본은 자동 PASS 없음(이 장치는 신뢰도를 낮추지 않아 확정 FAIL은 유지 — 단 OCR 신뢰도가 기준 미만이면 발급일·본인 불일치 같은 FAIL도 원래 규칙대로 확인필요(`IDENTITY_UNCERTAIN` 등)가 된다 — 단 그림이 섞인 글자층 초본을 렌더링 OCR로 다시 읽은 결과는 S3가 신뢰도를 0.4로 묶어 FAIL도 확인필요). 재허용은 독립 실서류 표본으로 조건 1~6을 충족할 때만. 합성 표본 기준 임계값 금지 | `ocr/localocr.py` | `test_resident_scan_guard`, `test_mixed_pdf_read_boundary` | [resident-scan-completeness](../apps/savings-officer/.trellis/spec/backend/resident-scan-completeness.md) |
| S3 ◆ | **글자층·스캔·혼합 PDF 경계** | 11-27: PdfText가 첫 쪽만 읽어 뒤쪽이 스캔·누락·숨은 글자층인 초본이 PASS(두 사업 17건). 11-29: 띄어 쓴 쪽표기 `1 / 3`, crop·클립으로 잘린 아래 이력. 11-30: 회전한 쪽(/Rotate 90·270)에서 쪽표기를 못 읽어 보이는 '1/2' 한 쪽이 PASS | 그림·숨은 글자층·잘린 글자·빈 쪽이 하나라도 있는 글자층 초본은 렌더링 OCR + S2. **어떤 오류도 첫 쪽만 읽는 PdfText로 넘어가지 않는다** | `raster_content_pages`, `_with_text_page_markers`, `_join_page_marks`, `_text_layer_pages`(회전 전 쪽 크기), `_tier2_can_read` | `test_text_abstract_completeness`, `test_mixed_pdf_read_boundary`, `test_rotated_text_abstract` | 같은 spec '글자층·그림 혼합 PDF' |
| S4 ◆ | **글자층과 화면 일치** | 11-29 RC 후속: 흰 글자·덮개·투명도 0·0.1pt·같은 색 글자로 글자층에만 넣은 새 발급일로, 보이는 그대로면 FAIL인 초본이 PASS. LibreOffice 재저장으로 한글 모양이 빠진 PDF도 PASS | 판독기가 받은 글자 자리에 아무 글자 잉크도 보이지 않으면(또는 확인 불가면) 자동 PASS 없음. 겹친 숨김을 막으려 더한 규칙 세 판(11-29)과 렌더링 OCR 대조 두 판(11-30, 초안 PR)은 독립 검토로 뚫리거나 정상 서식을 오탐해 넣지 않았다 — 다시 더하려면 spec의 반례·두 검토의 반례·정상 표본을 함께 통과해야 한다([08 §2-2](08-limitations-and-decisions.md)). 확인은 `read_document`의 모든 계층 뒤에 둔다 | `localocr.unshown_text_pages`, `ocr/__init__._cap_unshown_text` | `test_text_shown_consistency` | [text-layer-visibility](../apps/savings-officer/.trellis/spec/backend/text-layer-visibility.md) |
| S5 ◆ | **주소이력 완결성** | 11-18~11-26: 순번 누락·빈 표·표 밖 번호·끝 표시 없음으로 이력이 숨을 수 있음 | 불확실하면 `ADDRESS_HISTORY_INCOMPLETE`(확인필요)만 내고 전입일·현주소는 자동 판정에 쓰지 않는다. 사유 코드를 추가하면 `RESIDENT_HISTORY_REASON_LEGEND`도 함께 | `engine_v2/extractors/resident_abstract.py`, `localocr._from_resident`, `rules/doc_check.py` | `test_resident_history_incomplete`, `test_p2_resident_uploads` | [document-form-contracts](../apps/savings-officer/.trellis/spec/backend/document-form-contracts.md) |
| S6 ◆ | **OCR 글자 상자 방향 보정** | 11-26: 기울어진 짧은 글자 상자(번호 칸 한 글자)를 똑바로 세우지 않고 읽어 합성 스캔에서 +26° '7'을 '1'로 읽음 → 이력 순번 오독 | 짧은 글자 상자를 쪽의 줄 각도에 맞춰 다시 잡되 검출한 잉크를 자르지 않는다. 줄 상자·바른 상자는 그대로 | `engine_v2/pipeline/ocr/own.py` `_align_glyph_boxes`(+ `_crop`의 세로 상자 90° 회전) | `engine_v2/tests/test_own_glyph_boxes.py` (engine 시험 — CI 밖, 전체 pytest에서만) | (코드 주석), common-ocr-parity |
| S7 ◆ | **화질 점수는 실제 비트맵 화소로** | 11-28: 쪽 상자 크기로 화질을 재 회전·축소 배치 그림을 잘못 평가 | 원본 화소로 해상도 등급을 잰다(회전 배치는 변환 축 길이) | `ocr/file_evidence.py` `_page_bitmap_score` | `test_image_quality_page_box` | (코드 주석) |
| S8 ◆ | **대조 미완료 초본 자동 PASS 보류** (`RESIDENT_ABSTRACT_AUTO_PASS_HOLD`, D10 임시 조치) | 11-30: 화면에는 다른 사람의 초본, 글자층에는 신청인 이름을 숨긴 PDF가 본인 대조를 통과해 두 사업 모두 자동 PASS. 글자층 초본은 pdftext가 읽어 S2가 닿지 않고, S4 보강안(렌더링 OCR 대조)은 두 차례 독립 검토로 뚫림 | 신규 자체 OCR 대조를 통과하지 못한 실제 판독 초본 칸 결과는 PASS가 되지 않는다(→ 확인필요 + `RESIDENT_ABSTRACT_MANUAL_REVIEW`). FAIL·판독값·신뢰도·다른 서류·신청자 응답 범위는 바꾸지 않는다. 시험 대역 fixture는 제외(S1이 서버에서 막음). 끄려면 기관 결정(D10)과 실서류 표본 독립 검증, 두 저장소 함께 + manifest | `rules/doc_check.py` `_resident_abstract_hold`(공통 블록), `review_reasons.py` | `test_resident_auto_pass_hold` (다른 장치의 정상 PASS 시험은 `resident_hold_off`) | [resident-auto-pass-hold](../apps/savings-officer/.trellis/spec/backend/resident-auto-pass-hold.md) |

## 2. 실행·자원 안전장치

| # | 안전장치 | 막는 사고 | 불변식 | 코드 | 시험 | spec |
|---|---|---|---|---|---|---|
| E1 ◆ | **판독 별도 프로세스 격리** | 11-28: 판독이 GIL을 쥐어 서버 전체가 16~17초 멈춤, 실행 중 판독을 멈출 수 없음 | 업로드 파일을 여는 코드는 작업 프로세스에서(알려진 예외: youth 영수증·통장 사본의 형식 확인 — 열기·쪽 수만, spec ocr-execution '남은 제약'). 시한(390초)을 넘기거나 죽으면 '읽지 못함 → 담당자 확인'(일부만 읽은 결과·부적합 없음) | `ocr_gate.py`, `ocr_worker.py` | `test_ocr_isolation` | [ocr-execution](../apps/savings-officer/.trellis/spec/backend/ocr-execution.md) |
| E2 ◆ | **CPU·메모리·쪽 수 한도** | 11-27: 수십 KB 파일(1억 화소 그림, 수백 쪽)이 수 GB·수 분 사용, 20쪽 렌더링 +425MB | 한도를 넘으면 **일부만 읽지 않는다** — 전체를 담당자 확인(`RESOURCE_LIMIT`), 다음 계층으로 넘기지 않음. 값을 바꾸면 실측 다시 | `engine_v2/pipeline/limits.py` | `test_ocr_resource_guard` | [ocr-resource-limits](../apps/savings-officer/.trellis/spec/backend/ocr-resource-limits.md) |
| E3 ◆ | **판독 차례·대기열·요청 취소** | 11-28: 판독이 이벤트 루프를 막아 모든 요청이 멈추고 의도치 않은 503 | 프로세스당 판독 1건, 대기 8건, 대기 90초. 판독은 DB 쓰기 예약 밖. 시작 전 끊긴 요청은 읽지도 저장하지도 않음 | `ocr_gate.py` | `test_ocr_gate` | [ocr-execution](../apps/savings-officer/.trellis/spec/backend/ocr-execution.md) |

## 3. 데이터 무결성 안전장치

| # | 안전장치 | 막는 사고 | 불변식 | 코드 | 시험 | spec |
|---|---|---|---|---|---|---|
| I1 | **업로드 도착 순서 보호** | 11-28·11-29 실서버: 늦게 끝난 옛 업로드가 새 업로드를 덮음(프로세스 사이 포함) | 같은 신청의 쓰기는 도착 순서대로. 교체는 새 행 먼저, 새 번호 | `application_writes.py`, `api/documents.py` | `test_application_write_order`, `test_upload_replacement_ids` | [ocr-execution](../apps/savings-officer/.trellis/spec/backend/ocr-execution.md) |
| I2 ◆ | **저널 기반 장애 복구** | 11-28: 판독·저장 중 강제 종료가 고아 파일·사라진 원본을 남김 | 저널 기록(fsync 안 함 — 의도) → 원본 파일 fsync → 같은 트랜잭션의 마지막 일로 저널 삭제 → 커밋. 저널 삭제를 커밋 뒤로 옮기지 않는다(옮기면 복구가 교체된 원본을 지울 수 있다). 기동 시 복구. 판단할 수 없으면 지우지 않고 남김 | `upload_journal.py` | `test_upload_journal` | [upload-recovery](../apps/savings-officer/.trellis/spec/backend/upload-recovery.md) |
| I3 | **담당자 Review CAS** | 11-23: 오래 연 화면·다른 담당자의 저장이 최신 판단을 말없이 덮어씀 | 모든 결정은 본 revision과 함께, 같을 때만 +1. revision은 서버만 올림(428/422/409) | `review_revision.py`, `api/officer.py`(결정·일괄 결정 API), youth `api/generic_officer.py` | `test_review_revision`, `test_review_bulk_revision_contract`, `test_review_write_guard`, `test_integrity_closure` | [docs/review-revision.md](../apps/savings-officer/docs/review-revision.md) |
| I4 | **문서 번호 재사용·권한 재확인** | 11-29 실서버: rowid 재사용으로 검사와 조회 사이에 다른 신청자의 원본이 나갈 수 있음 | 번호로 다시 찾는 모든 경로는 같은 조회 안에서 소유 재확인(`AUTHORIZED_APPLICATION`을 남기지 않으면 재확인이 꺼진다) | `api/files.py`, `applicant_access.py`, `models.py` | `test_file_owner_recheck` | [upload-recovery](../apps/savings-officer/.trellis/spec/backend/upload-recovery.md) |
| I5 | **제출 뒤 불변·저장 경로 비노출** | 제출한 신청의 서류를 바꾸는 쓰기 경로(무결성 정리, review-integrity), 오류 문구(`판독실패`)에 서버 저장 경로가 섞여 나가던 응답(11-28 이전 행은 응답에서 지움) | API 409 + DB 트리거, 응답에 저장 경로 없음. 예외는 두배적금 신청 기간 안 서류 한 칸 다시 올리기뿐(`api/documents._require_writable`, `rules/resubmission.py`, [31](31-applicant-bundle-a.md)) | `models.py`, `api/*` | `test_submitted_document_immutability`, `test_storage_path_exposure`, `test_intake_resubmission` | [stored-path-exposure](../apps/savings-officer/.trellis/spec/backend/stored-path-exposure.md) |

## 4. 정책 분리

| # | 안전장치 | 불변식 | 근거 |
|---|---|---|---|
| B1 | **두배적금·youth 정책 분리** | 공통 OCR은 같게(manifest), 사업별 Document AI·규칙은 따로. 한쪽 규칙을 다른 쪽에 일괄 복사하지 않는다 | `engine_v2/tools/common_ocr_parity.py`(`MIXED`의 제외 블록), [03](03-program-policies.md) |
| B2 | **youth 결제영수증 원본 수동 검토** | 영수증 칸은 판독·자동 PASS/FAIL 없음, 원본 보관 + `RECEIPT_MANUAL_REVIEW` | youth `receipt_review.py`, `test_receipt_manual_review`, `test_ocr_gate_bypass` |

## 5. 고칠 때의 공통 규칙

1. 시험이 실패하면 단언을 약하게 하거나 skip하지 않고 원인을 고칩니다.
2. 안전장치의 동작을 바꾸면 수정 전 실패·수정 후 통과 회귀를 추가하고, 정상 표본의 PASS가 줄지 않았는지 함께 봅니다.
3. 공통 OCR 변경 → `apps/savings-officer`·`apps/youth` 둘 다 → 각각 `--write` → `python3 scripts/check_sources.py`(COMMON_OCR_IDENTICAL 포함) → 두 앱 전체 pytest(`scripts/full_pytest.sh all`).
4. 새 안전장치 시험은 `.github/ci/backend.py` 필수 목록에 넣습니다. `engine_v2/tests/` 일부 합성 시험도 같은 목록에서 실행하며, 나머지는 전체 pytest로 검증합니다. 위 표의 `demo/backend/tests` 시험은 11-30부터 모두 CI 필수입니다.
