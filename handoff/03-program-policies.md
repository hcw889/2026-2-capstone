# 03 두 사업의 판정 정책

[← START HERE](README.md)

두 백엔드는 **OCR 기술은 같고(공통 OCR), 판정 정책은 다릅니다.** 한쪽의 판정 규칙을 다른 쪽에 그대로 복사하지 않습니다.
아래 표는 각 앱 코드(`apps/savings-officer`·`apps/youth`의 `rules/programs.py`, `rules/required_docs.py`, `upload_assessment.py`, `api/common.py`)를 기준으로 합니다.

## 1. 한눈에 비교

| 항목 | 두배적금 (officer) | 취업지원패키지 (youth) | 범용 청년사업 (youth) |
|---|---|---|---|
| 서비스 | officer API 8000 + applicant 프런트 5173 + 담당자 5174 | youth API 8010 + 프런트 5183 | youth 안에서 담당자가 공고문·서식으로 만들어 게시 |
| 신청자가 올리는 서류 | 초본, 건강보험료 납부확인서, 건강보험 자격확인서, 자격득실확인서, 근로확인서류(근로 형태별: 4대보험 가입내역 / 일용근로내역 / 사업자등록증명 / 농업·어업경영체증명) | 초본 + 선택한 지원 항목에 따른 추가서류(면접확인서, 응시확인서·성적표, 결제영수증) | 게시된 공고의 서류(담당자 정의 서류 포함) |
| 온라인 작성(업로드 아님) | 행정정보 공동이용 동의서(서식5, 전자서명) | 신청서·동의서, 통장 사본(계좌 칸에서 첨부) | 공고 서식 |
| 초본 발급일 기준 | 2026-03-03 이후 | 2026-01-01 이후 | 공고별 |
| 자동 판독 | 모든 업로드 서류 | 초본·면접확인서·응시확인서·성적표. **결제영수증은 판독하지 않음** | 서류별(담당자 정의 서류 `UNKNOWN`은 판독하지 않음) |
| 신청자에게 보이는 서류 상태 | `UPLOADED` / `REUPLOAD_REQUIRED` + 허용된 재업로드 사유만 | 서류 단계 판정(`stage1_status`) | 같음 |
| 담당자 결정 | Review CAS, 일괄 처리 | Review CAS, 일괄 처리 | 사람 확인 기록(근거 지문에 묶임) 없이는 승인 불가, AI 제안은 판정을 바꾸지 않음 |

### 두배적금 접수와 결과 공개

신청 기간 설정은 두배적금 센터 관리자가 담당자 목록 상단에서 변경합니다. 데모에서는 기간 제한이 기본으로 꺼져 있습니다.
제한을 켜면 한국 시간으로 시작 시각부터 종료 시각 직전까지 신규 신청과 최종 제출을 허용합니다.
기존 초안에도 최신 접수 기간이 적용되며, 서류 발급일 등 신청 당시의 심사 기준은 유지됩니다.
담당자의 반려 결정은 신청자에게 직접 표시하지 않는 것이 두배적금의 결과 공개 정책입니다.

### 두배적금 서류 보완

기본값은 꺼짐입니다. 도 역할이 보완을 허용한 뒤 생성된 신청에 대해 시군 담당자가 서류와 사유를 지정해 요청합니다.
일반 접수 기간이 끝나도 신청자는 보완 기한 안에 마이페이지에서 지정된 서류만 일괄 제출할 수 있습니다.
제출 완료, 기한 만료, 최종 승인 또는 반려 후에는 제출할 수 없습니다. 원본은 최초 제출 서류와 분리하며 기존 판정과 점수는 유지합니다.

### 취업지원패키지 서류 보완

시군 또는 도·청년허브센터 담당자가 심사 상세의 ‘담당자 처리’에서 대상 서류와 사유를 지정해 요청합니다.
기한은 요청 시각부터 신청 당시 기준에 정한 기간(기본 7일)입니다. 자동 심사 결과와 과거 접수 시각만으로는 보완 안내가 표시되지 않습니다.
신청자는 마이페이지에서 요청받은 서류를 한 번에 제출합니다. 담당자는 최초 제출 원본과 별도로 보완 원본을 열어 직접 확인합니다.
보완 요청과 제출은 심사 버전을 올리고 기존 판정과 탭을 유지합니다. 제출 또는 기한 만료 후에는 다시 요청할 수 있습니다.

## 2. youth 결제영수증: 원본 수동 검토 (2026-11-23 확정 정책)

정장비 `suit_<회차>_receipt`, 사진비 `photo_1_receipt`, 자격증 응시료 `certificate_<회차>_receipt` 슬롯은 파일이 열리는지(PDF·JPG·PNG,
빈 파일·손상·암호 아님)만 확인하고 OCR·분류·신뢰도·화질 평가·자동 PASS/FAIL을 하지 않습니다. 원본을 그대로 저장하고
`NEEDS_REVIEW` / `RECEIPT_MANUAL_REVIEW`로 표시하며, 담당자가 원본과 신청 금액을 보고 판단합니다. 이 칸의 업로드는 판독 차례를
타지 않습니다(다른 신청의 긴 판독에 막히지 않음). 합본 PDF가 다른 칸을 자동으로 채우지 않습니다.
근거와 시험: [youth docs/receipt-manual-review.md](../apps/youth/docs/receipt-manual-review.md),
[spec receipt-manual-review](../apps/youth/.trellis/spec/backend/receipt-manual-review.md).

## 3. 범용 청년사업 (youth)

담당자가 공고문·서식 초안을 확인해 게시하면 신청자가 그 사업으로 신청합니다. 게시 시점의 공고·기준은 신청에 고정(snapshot)되고,
담당자의 서류·기준 확인은 증거 지문(원본 바이트, 작성 서식, 입력값, 고정된 기준, 규칙 결과)에 묶입니다. 지문이 바뀌면 확인을
저장하거나 승인할 수 없습니다. 상세: [generic-program-review](../apps/youth/.trellis/spec/backend/generic-program-review.md).

## 4. 두배적금에만 있는 Document AI 정책 (officer)

`common_ocr_parity.py`의 '제외 블록'과 officer 전용 추출기가 그 목록입니다: 열람용 초본 표시(`_business_resident_marks`,
`read_page_text`), 건강보험 납부확인서 쪽 수·표 완결성(`payment_paging.py`, `payment_completeness.py`), 4대보험 사업장명
(`insurance_workplace.py`), 건강보험·4대보험 판독 정책(`_from_nhis`, `_from_insurance4`, `_from_supported_form`).
소득 기준(건강보험료 → 기준중위소득 분위): [income-eligibility](../apps/savings-officer/.trellis/spec/backend/income-eligibility.md).

## 5. youth 정책표(phase7)의 현재 위치

[youth docs/phase7-policy-decisions.md](../apps/youth/docs/phase7-policy-decisions.md)는
11-23 기준으로 officer에만 있던 판정 변경 P1–P19를 youth에 들일지 표로 정리했습니다. 그 뒤 11-27 **공통 OCR 동기화**로 OCR 기술에
속하는 P7(300dpi 다시 읽기), P13(초본 쪽 세기), P14(주소이력 완결성), P18(자동 스레드), P19(기동 시 모델 미리 불러오기)는 youth에도
같은 코드로 들어갔습니다(기술 동작). 나머지 행(발급일·납부금액·사업장·동의 표시·읍면동 등 사업 판정 정책)은 **미결**이며 현재
youth 판정을 유지합니다. 결정 권한은 사업 담당 부서에 있습니다([08](08-limitations-and-decisions.md)).

## 6. 공통으로 같은 것

초본 판독과 완결성 신호, 스캔 초본 자동 PASS 제한, 글자층·혼합 PDF 경계, 화면·글자층 일치 확인, 작업량 한도, 판독 실행 격리,
업로드 복구 저널, 파일 소유 재확인, Review CAS. 한쪽만 고치면 두 사업의 판정이 갈라지므로 함께 고칩니다([04](04-safety-and-invariants.md)).

## 7. 취업지원패키지 초본 주소이력: 기관 결정 대기

현재 youth는 신뢰할 수 있는 명시적 `미포함`·`없음`에 기존 `MISSING_ADDRESS_HISTORY` FAIL을 유지합니다. 이력 힌트 미검출은 `불확실`로 기록해 담당자 확인으로 보내며, 저신뢰 미포함도 확정 누락으로 취급하지 않습니다. 독립 FAIL과 D10 자동 PASS 보류는 유지합니다. 공개 공고에서 최근 5년 요건을 확인하지 못했다는 이유로 필수 요건을 없애지 않았습니다. 기술 수정은 [20](20-reading-certainty-audit.md), 사업 요건·실제 누락 처리의 기관 회신은 [21](21-institution-decision-request.md)에서 구분합니다.
