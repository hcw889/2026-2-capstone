# 실행 — A1 (PR-1에 포함)

1. [x] `task.py start .trellis/tasks/12-16-a1-form-input`
2. [x] 재현: `research/repro.md`(R1 예금주 첫 글자 넘김 재현, R2·R3 잠긴 칸 확인)
3. [x] `form-progress.ts`·`locked-field.ts`와 시험(7개)
4. [x] `PdfFormsWorkspace.tsx`: 자동 이동 제거, 완료 안내, 잠긴 칸 `aria-disabled`·이유 알림
5. [x] `pdf-forms-workspace.css`에 완료 안내·이유 말풍선 스타일. 공용 4파일은 손대지 않음
6. [x] spec `pdf-form-workspace.md` 고침
7. [x] 확인(2026-12-16, Windows 11, Node 22)
   - `npm run lint`: 경고 1(기존 `FinalCheck.tsx:96`), 오류 0
   - `npm run build`: 통과(기존 청크 크기 경고)
   - `node --test tests/*.test.ts src/forms/*.test.ts`: 128 통과(기준선 121 + 새 7)
   - 공용 파일 동기화 검사: "공용 파일이 모두 같습니다."
   - 브라우저(1024px, 390px): R1 절차에서 "홍길동"을 끝까지 쓰고 서식2에 머묾, 완료 안내 → '다음 서식으로'로 서식3 이동,
     거주기간 체크칸을 누르면 값은 그대로이고 이유 말풍선(role=status), 성명 초점·가구원 수 칸 `aria-describedby` 확인
   - 하지 못한 것: 실제 휴대폰·화면 낭독기, 키보드만으로 전체 서식 순회
8. 되돌리기: A1 커밋 하나를 revert
