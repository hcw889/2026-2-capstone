# 12 기관이 결정할 항목 (체크리스트)

[← START HERE](README.md)

팀이 기술적으로 정할 수 없거나 정해서는 안 되는 항목만 모았습니다. **어느 것도 팀이 임의로 확정하지 않았습니다.** 각 항목의 근거와
현재 동작은 링크한 문서에 있습니다. '결정' 열은 기관이 채웁니다. 판정·운영·권리 사항은 미확정입니다. 현재 개발 기준은 통합 capstone main으로 정해 사용합니다.

결정 주체 후보: 청년허브센터(취업지원패키지·범용 청년사업, 최종 전달 대상), 전북특별자치도 담당 부서(두배적금), 기관 법무·정보화·개인정보 담당,
팀원·학교(권리 귀속).

## A. 판정 정책 (사업 담당 부서)

| # | 결정할 것 | 지금 동작 (기술 임시 조치) | 근거 | 결정 |
|---|---|---|---|---|
| D10 | 주민등록초본 자동 적합을 언제·어떻게 다시 허용할지: (1) 지금처럼 모든 초본을 담당자 확인 / (2) 자동 적합 + 담당자 원본·문서확인번호 진위확인 절차 / (3) 실제 발급 초본 표본으로 판독 일관성 확인을 설계·독립 검증한 뒤 재허용 | **(1)을 임시 적용**(11-30): 실제 판독 초본은 자동 PASS 없이 확인필요 + `RESIDENT_ABSTRACT_MANUAL_REVIEW`. 확정 FAIL·판독값은 그대로. 영구 정책이 아님 | [08 §2-2](08-limitations-and-decisions.md), spec [resident-auto-pass-hold](../apps/savings-officer/.trellis/spec/backend/resident-auto-pass-hold.md) | ☐ |
| D10-b | 같은 부류의 짜 맞춘 **글자층 서류**(두배적금 건강보험료 납부확인서·자격확인서·4대보험 등)도 보류할지 | 보류하지 않음(이번 범위는 초본). 글자층 서류는 여전히 자동 PASS 가능 | [08 §2](08-limitations-and-decisions.md) | ☐ |
| D1 | 스캔·이미지 초본 자동 PASS 재허용(스캔 안전장치 Phase 2). D10 보류가 남아 있는 동안은 이것만 풀어도 PASS가 되지 않음 | 금지 | spec [resident-scan-completeness](../apps/savings-officer/.trellis/spec/backend/resident-scan-completeness.md) | ☐ |
| D15 | 취업패키지 초본 주소이력: 현재 주소만 / 최근 N년 / 전체 이력 중 범위, 명시 누락과 OCR 미확인의 처리, 적용 공고·시점·기존 접수 건 재검토 | 신뢰할 수 있는 명시 `미포함`·`없음`은 기존 FAIL 유지. 이력 미검출·판독 불확실은 REVIEW. 공개 공고의 최근 5년 요건은 기관 확인 필요 | [20](20-reading-certainty-audit.md)·[21](21-institution-decision-request.md) | ☐ |
| D16 | 공식 신분증 사본·한 PDF 제출과 데모 온라인 대체·개별 슬롯 흐름의 업무 승인 여부 | 데모 흐름 유지, 공식 제출방식과 동등하다고 확정하지 않음 | [19 B](19-final-policy-audit.md) | ☐ |
| D2 | youth 정책표 P1–P19 중 사업 판정 정책 행 | 미결, 현재 youth 판정 유지 | [03 §5](03-program-policies.md) | ☐ |
| D3 | 글자층 초본의 이력 순번·끝 표시 검사 | 적용 안 함 | [08 §3](08-limitations-and-decisions.md) | ☐ |
| D5 | 옅은 색·작은 글자의 '보이지 않음' 기준 | 화소 변화 0만 | [08 §2](08-limitations-and-decisions.md) | ☐ |
| D17 | 두배적금 서류 보완(12-15 추가, 묶음 B): 보완을 허용할지와 공고문 문구("서류 미비 시 보완 요청 없이 선발 제외")를 어떻게 맞출지, 기한 일수, 요청 주체(읍·면·동/시군), 접수 기간 안에 신청자가 스스로 고치는 것까지 열지 | 담당자 보완 요청 장치만 있고 기본은 꺼짐(공고문 그대로). 도 역할이 새 기준 버전을 만들어 켜며, 켠 뒤의 새 신청에만 적용. 시연용 체험 링크는 12-15에 시군 역할·7일 '(데모 추정치)'로 켬. 스스로 고치기는 만들지 않음 | spec [officer-supplement](../apps/savings-officer/.trellis/spec/backend/officer-supplement.md) | ☐ |

## B. 운영·보안 (정보화·개인정보 담당)

| # | 결정할 것 | 지금 | 근거 | 결정 |
|---|---|---|---|---|
| D4 | 교체·삭제된 원본 보존 기간 | 정하지 않음 | [08 §3](08-limitations-and-decisions.md) | ☐ |
| D6 | 운영 로그 수집·보존, 개인정보 마스킹 범위 | 로그 설정 없음 | [08 §3](08-limitations-and-decisions.md) | ☐ |
| D8 | 외부 OCR/LLM(전북AI) 사용 승인, onnxruntime 원격 측정 처리 | 기본 꺼짐 / 네트워크 연결 관찰 안 됨(14초 측정) | [10 §2](10-rights-and-licences.md) | ☐ |
| D11 | 운영 서버 OS와 그 OS용 의존성 잠금(R11), 담당자별 계정·권한(RBAC)·감사 추적 | macOS arm64 잠금만, 공유 비밀번호 하나 | [08 §1](08-limitations-and-decisions.md) | ☐ |
| D12 | 실서류 정확도·오탐 검증 표본 확보 절차(R12, D1·D10의 근거) | 없음 | [09](09-delivery-and-receipt.md) | ☐ |
| D18 | 담당자 신청 목록 엑셀 저장(12-15 추가, 묶음 B): 넣을 열(성명·계좌번호·연락처 포함 여부), 저장할 수 있는 역할·범위, 담당자 PC에 남는 파일의 보관·파기. 열은 사업 담당 부서와 함께 정함 | 결정 전 기본값: 시군·도 역할이 자기 범위 목록을 xlsx로 저장. 열은 신청번호·시군·읍면동·접수일시·AI 판정·점수·미비 서류 수·처리 상태·보완 상태. 성명·계좌·연락처·원본 서류·파일 주소는 넣지 않음 | spec [officer-sheet-export](../apps/savings-officer/.trellis/spec/backend/officer-sheet-export.md), [05 §6](05-api-auth-and-integrity.md) | ☐ |

## C. 권리·라이선스 (법무, 팀원·학교)

| # | 결정할 것 | 확인된 사실 | 근거 | 결정 |
|---|---|---|---|---|
| R2 / D7 | 프로젝트 라이선스와 결과물 귀속 | LICENSE 파일 없음. 통합 저장소에도 만들지 않았다 | [10 §1](10-rights-and-licences.md) | ☐ |
| R3 | PyMuPDF 사용 방침(AGPL-3.0 준수 / Artifex 상용 / 교체) | 필수 의존성 | [10 §2](10-rights-and-licences.md) | ☐ |
| R4 | PP-OCRv5 가중치 라이선스 표기 확인, 오프라인 사본 동봉 문서 | 코드 저장소는 Apache-2.0, **가중치 파일 자체 표기는 확인 못 함**. 모델 파일은 저장소에 넣지 않음 | [10 §3](10-rights-and-licences.md) | ☐ |
| R6 | 공고문 유래 서식(잘라 낸 서식 PDF 8개)·HWP 원본 2개·기관 로고 재사용 허락 — **기관 권리 확인 후 별도 제공 여부 결정** | 통합 저장소의 작업 트리에는 **넣지 않았다**(화면·서식 기능은 합성 대체본). 원본은 원본 세 저장소에 그대로 있다(지우거나 이력을 바꾸지 않음). 단 통합 전 capstone 이력에 서식 PDF·HWP 10개, 대체된 브랜치 `feat/monorepo-20261130`·PR #44에 전부가 남아 있다([10 '이력 상태'](10-rights-and-licences.md)) | [10 §4](10-rights-and-licences.md) | ☐ |
| R9 | youth 작업 기록 화면 캡처(PNG 210개) 유지·삭제·비공개 이전 — **기관 권리 확인 후 별도 제공 여부 결정** | 통합 저장소의 작업 트리에는 **넣지 않았다**. 원본 youth 저장소에 공개 상태로 남아 있다(지우거나 이력을 바꾸지 않음). 단 대체된 브랜치 `feat/monorepo-20261130`·PR #44에 사본이 남아 있다([10 '이력 상태'](10-rights-and-licences.md)) | [10 §4](10-rights-and-licences.md) | ☐ |
| — | 글꼴 서브셋의 OFL 예약 이름 조건 | 확인 필요 | [10 §4](10-rights-and-licences.md) | ☐ |

## D. 전달·저장소 관리

| # | 결정할 것 | 지금 | 근거 | 결정 |
|---|---|---|---|---|
| R1 | 저장소 인수 방식: 통합 저장소(이 저장소) 소유권 이전 또는 기관 조직 fork. 원본 세 저장소도 함께 넘길지 | 개인 계정 `zohijin-k` 소유 공개 저장소 | [09 §4](09-delivery-and-receipt.md) | ☐ |
| D13 | 기관 관리 계정·관리 권한과 원본 세 저장소의 보관(archive) 여부 | 개발 기준은 통합 capstone main. 원본 세 저장소는 보존하며 보관 처리하지 않음 | [README §3](../README.md) | ☐ |
| R7 | 비공개 검증 증거 묶음의 전달 매체·범위 | 개발 기기에 있음, 공개하지 않음 | [09 §3](09-delivery-and-receipt.md) | ☐ |
| R8 | 11-23 비공개 release-manifest·소스 스냅샷이 필요한지(공개 이력으로 대신할지) | **전달 불가** — 연결 대상이 모두 없고, USB 암호화 보관본은 검증·복원된 적이 없으며 복구 키가 없다. 새로 만들거나 전달한 것으로 표시하지 않았다 | [09 §4](09-delivery-and-receipt.md) | ☐ |
| R10 | 개발 기기 로컬 데이터(작업 클론·합성 DB 사본·실행 기록) 처분 | 남겨 둠 | [09 §4](09-delivery-and-receipt.md) | ☐ |
| D14 | 대체된 통합 브랜치 `feat/monorepo-20261130`(R6·R9 사본 포함, PR #44 미병합) 삭제 여부. 삭제해도 GitHub가 PR 참조를 남기므로 완전 삭제는 GitHub 지원 요청 필요 | 남겨 둠(이력 재작성·강제 푸시 금지에 따라 손대지 않음) | [10 '이력 상태'](10-rights-and-licences.md) | ☐ |
| R5 | 전북AI 접속 정보·이용 조건(선택 기능) | 팀에 없음 | [09 §4](09-delivery-and-receipt.md) | ☐ |

기관 회신용 문서는 [21 기관 결정 요청서](21-institution-decision-request.md)입니다. 적용 사업·연도·근거 조항·결정자·적용일을 항목별로 기록합니다.
