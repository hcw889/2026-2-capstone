# 주민등록초본 자동 PASS 보류 (11-30, D10 임시 안전장치)

> 2026-12-17 추가. 지원하는 인쇄 초본에서 본문과 전체 화면의 판독 결과가 일치하면 공통 보류를 해제한다. [지원 조건과 한계](./common-ocr-parity.md)를 참고한다. 나머지 스캔본에는 아래 기본 보류가 적용된다.

**2026-12-17** — 새로 판독한 글자층 초본은 모든 쪽을 자체 OCR로 대조한 경우에 한해 출처 보류를 해제한다.
`localocr` · `own` · `PDF_RENDER_MATCH_V1`을 모두 확인한다. 본인 대조와 다른 판정은 유지한다.
[대조 조건과 검증 한계](../../../../../handoff/33-pdf-render-match.md)를 참고한다.

**기본 규칙** — 대조 근거가 없는 주민등록초본은 자동 적합(PASS)이 되지 않는다. 다른 사유가
없으면 확인필요(NEEDS_REVIEW) + 사유 `RESIDENT_ABSTRACT_MANUAL_REVIEW` 하나다. 기관의 영구 정책 결정이 아니라
**검증되지 않은 자동 오승인을 막는 보수적 기술 조치**다.

## 왜 (재현된 결함)

- 11-30, 두 사업 main(officer `b0aaa52`, youth `42644f3`)에서 실제 PP-OCRv5 ONNX로: 화면에는 **다른 사람(나다른)의 초본**이
  보이고 글자층에만 신청인 이름(가상인)을 숨긴 PDF가 본인 대조를 통과해 **자동 PASS**. 겹친 흰 글자·덮개, ToUnicode·ActualText
  재대응으로 지난 발급일을 새 날짜로 읽히게 한 PDF도 자동 PASS(D10 말뭉치 33건 중 짜 맞춘 5건).
- 글자층 초본은 `pdftext` 계층이 신뢰도 1.0으로 읽고 공통 OCR `_from_resident`를 지나지 않는다. 그래서 스캔 안전장치
  (`SCAN_ABSTRACT_REVIEW_GUARD`)가 닿지 않는다.
- 막으려던 렌더링 OCR 대조는 독립 검토 두 차례에 6가지·13가지로 뚫렸고 정상처럼 보이는 105건의 15%를 확인필요로 보냈다
  (초안 officer #62·youth #59, 병합하지 않음). 화면과 글자층이 같은지 확인할 **검증된** 방법이 없다(capstone handoff 08 §2-2).

## 무엇을 하는가

- 위치: `demo/backend/rules/doc_check.py`의 공통 블록 `RESIDENT_ABSTRACT_AUTO_PASS_HOLD`, `CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW`,
  `RESIDENT_ABSTRACT_HOLD_DETAIL`, `_resident_abstract_hold` — 두 저장소 같은 코드, 공통 OCR manifest가 해시한다
  (`common_ocr_parity.MIXED` doc_check `include`). 각 저장소의 `check_document` 맨 끝(화질 판정 뒤)에서 부른다.
- 적용: 초본 칸(`req.accepts(RESIDENT_ABSTRACT)`) 또는 초본으로 판독된 결과. 판정이 FAIL이면 아무것도 하지 않는다.
  PASS → NEEDS_REVIEW + 사유 하나. 이미 NEEDS_REVIEW인 초본에도 사유를 더해 담당자가 원본 대조가 필요하다는 것을 알게 한다.
  초본 칸에 다른 서류가 올라와 이미 다른 사유(종류 불일치·판별 불가)로 확인필요이면 더하지 않는다.
- 사유: 신청자용 문구는 일반 안내("주민등록초본은 담당자가 원본을 직접 확인합니다." / "다시 올리실 필요는 없습니다.").
  근거(D10, 판독 경로)는 담당자 전용 `detail`에, 담당자 화면 제목·설명·확인 항목은 `review_reasons`가 응답 때 투영한다
  (분류 '담당자 수동 검토 대상', 제목 "주민등록초본 원본 대조 필요(자동 적합 보류)", 확인 항목: 신청인 성명·생년월일, 발급일,
  쪽표기와 모든 쪽, 마지막 주소이력·전입일).

## 바꾸지 않는 것

- 확정 FAIL(발급일 이전·본인 불일치·쪽 누락 등)과 그 사유 — 그대로.
- OCR·필드 추출 값, 신뢰도, 판독 계층·대체 사유 — 그대로(전입일 등은 담당자가 원본과 대조할 값으로 남는다).
- 다른 서류의 판정, 스캔 안전장치(`SCAN_UNVERIFIED`)와 그 밖의 초본 검증.
- 신청자 응답 범위: 두 신청자 API 모두 확정 부적합의 사유(code·message·how_to_fix·link·severity)만 싣고 `detail`은 직렬화하지
  않는다. 보류된 초본은 다른 업로드와 같은 `UPLOADED`로만 보인다(youth는 2026-12-16부터).
- 시험·시드 도구 전용 고정 판독(`tier == "fixture"`): 파일 내용을 읽지 않는 시험 대역이라 보류하지 않는다. 서버가 그 계층을
  켤 수 없다는 것은 `test_fixture_ocr_isolation`(CI 필수)이 지킨다. 본인 대조도 같은 이유로 fixture를 뺀다.
- 이 변경 전에 판정해 DB에 저장된 행은 다시 판정하지 않는다(저장 판정 불변). 합성 개발 DB만 있다.

## 해제 조건

capstone handoff 08 D10에서 기관이 방침을 정하고, 실제 발급 초본 표본(R12)으로 판독 일관성 확인(글자층 = 보이는 내용)이
독립 검증될 때. 검증 대상에는 두 차례 독립 검토의 반례(겹친 숨김·글자 대응 재정의·읽는 순서 조작)가 모두 포함돼야 한다.
그 전에는 `RESIDENT_ABSTRACT_AUTO_PASS_HOLD`를 끄지 않는다. 끄려면 두 저장소에서 함께 바꾸고 manifest를 다시 쓴다.

## 시험

- `tests/test_resident_auto_pass_hold.py` (CI 필수): 글자층 초본 보류·필드 보존, 확정 FAIL 불변(발급일·본인 불일치), 스캔 초본
  (스캔 안전장치 + 보류), 모든 실제 판독 계층, fixture 제외, 다른 서류·다른 칸 불변, 초본 칸의 다른 서류, 신청자 응답 범위,
  담당자 사유 투영, 공통 블록 등록.
- 다른 안전장치의 "정상 서류는 다른 사유가 붙지 않는다(PASS)" 시험은 `tests/resident_hold.py`의 `resident_hold_off`로 보류를
  끄고 본다(그 안전장치만 따로 검증 — 스캔 안전장치의 `scan_guard_off`와 같은 방식).
- 실제 ONNX 회귀(11-30, 비공개 검증 묶음 `monorepo-20261130/verification`): D10 33건·독립 검토 236건·넓은 말뭉치 287건 ×
  두 사업에서 main 대비 PASS → NEEDS_REVIEW만 바뀌고 FAIL·필드는 그대로.
