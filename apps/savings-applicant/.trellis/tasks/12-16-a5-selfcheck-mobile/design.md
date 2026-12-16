# 설계 — A5

경로는 `apps/savings-applicant/demo/frontend/` 기준.

## 1. 문답형 자가진단

- 새 `src/forms/SelfCheckWizard.tsx`: props `{ answers, onAnswers, readOnly, onDone, onShowSheet }`.
  - 데이터는 `SELF_CHECK_ITEMS`(form2-model.ts)를 그대로 그린다. 질문의 `**굵게**` 표기는 기존 표기 규칙대로 `<strong>`으로 바꾼다(문구 변경 없음).
  - 답은 `onAnswers`로 올려 기존 `ApplyFlow` 경로(PATCH `self_check`, 저장 큐)를 그대로 탄다. 키·값(`'예'|'아니오'`)은 PDF 칸과 같다.
  - 읽기 전용(제출 뒤)이면 버튼을 끄고 답만 보인다.
- 새 `src/forms/self-check-flow.ts`(순수 함수): `firstUnanswered(answers)`, `nextIndex/prevIndex`, `summary(answers)`. 시험 `tests/self-check-flow.test.ts`.
- `PdfFormsWorkspace.tsx`: 활성 서식이 코드 서식2(공개 서식1)이고 편집 모드면 기본으로 `SelfCheckWizard`를 보이고, 머리에 '문답형으로 보기 / 서식으로 보기' 전환.
  선택은 화면 상태로만(브라우저 저장소에 넣지 않음). 서식 전환·저장 먼저(flush) 규칙은 그대로.
- 진행·완료: 남은 필수 칸 계산은 지금 `requiredKeys`의 `self_check.1~8`을 그대로 쓴다(서식 목록의 완료 표시와 일치).
- 스타일은 새 `src/forms/self-check-wizard.css`. 공용 4파일의 토큰·컴포넌트 클래스(`btn`, `Notice` 등)는 읽기만 한다.
- 단계 표시(신원확인 → 서식 → 서류 → 완료)는 이미 있으므로 임실군 예시의 단계 이름으로 바꾸지 않는다(범위 밖, 점검 목록에 적음).

## 2. 모바일 점검

- 점검 방법: 브라우저 폭 360·390·430px(브라우저 창 크기 흉내)에서 신청 → 본인인증 → 서식 5종 → 서류 업로드 → 최종 확인 → 마이페이지. 실제 휴대폰·화면 낭독기는 하지 못함(문서에 적음).
- 기록 형식: `research/mobile-audit.md` 표(화면, 증상, 캡처, 원인 추정, 고칠 곳, 12-18 전/뒤로, 이유).
- 12-18 전에는 화면별 CSS로 고칠 수 있는 것(넘치는 버튼·줄바꿈·터치 영역)만. PDF 배율(620px 최소)·서식 좌표·공용 파일은 바꾸지 않는다.
