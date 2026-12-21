# 26 브랜치 정리·역사 보존·복원 안내

[← START HERE](README.md)

전북 청년정책 OCR·Document AI 프로젝트 · 개발팀 **온잇(ON:IT)** · 2026-12-02 KST. 온잇은 팀 이름입니다.
청년허브센터에 전달할 공식 기술 소스는 **[capstone/main](https://github.com/zohijin-k/26-2-capstone)**입니다.
기관 수령 전 `DELIVERY_PENDING`, 권리 결정 전 `RIGHTS_REVIEW_PENDING`을 유지합니다.

## main과 history

- `main`: 최신 검증 소스. capstone은 전체 Monorepo, 분리 저장소는 최종 동기화된 앱 스냅샷과 개발 이력입니다.
- `history`: 통합 또는 최종 동기화 전 코드·폴더·README의 정확한 스냅샷입니다. 과거 파일을 최신 설명으로 덮어쓰지 않았습니다.
- 비공개 Git bundle: main에 없는 실험·실패한 시도·독립 기술 검증의 전체 Git 객체와 참조 복원용입니다. history 하나가 모든 실험을 포함하지는 않습니다.
- 기존 PR: 개발·검토·병합·기각 기록입니다. PR 댓글·리뷰·CI 로그는 Git bundle에 포함되지 않으므로 식별자와 출처를 별도 기록했습니다.

| 저장소 | 시작 → 정리 후 브랜치 | history 전체 SHA | 당시 상태 |
|---|---:|---|---|
| [26-2-capstone](https://github.com/zohijin-k/26-2-capstone) | 29 → 3 | [`82c774d9d3e7678ccb5a648cc6d107bdcd3c6658`](https://github.com/zohijin-k/26-2-capstone/tree/history) | Monorepo 전환 직전 capstone |
| 26-2-savings-officer (비공개 보관) | 36 → 2 | `d539e1523ec08b4fd19dfb7e03396a1ef78d2c96` | 최초 최종 동기화 직전 분리 개발 main |
| 26-2-savings-applicant (비공개 보관) | 12 → 2 | `0f8f548f9bcfa639fe0acf48eeb77a25ccc6be25` | 최초 최종 동기화 직전 분리 개발 main |
| 26-2-youth (비공개 보관) | 30 → 2 | `b9a0b90c46347dff90e8f64121a506fccda91e36` | 최초 최종 동기화 직전 분리 개발 main |

**107 → 9개**입니다. 기존 참조 102개를 삭제하고 history 4개를 생성했습니다. 각 main/history와 capstone의 `feat/monorepo-20261130`만 남깁니다.
보호 규칙·삭제 권한·열린 PR·팀원 활성 작업·삭제 직전 SHA를 확인했습니다. 팀원은 현재 개발 중인 브랜치가 없다고 확인했고, 과거 로컬 worktree·stash·미커밋 작업은 그대로 두었습니다.
삭제는 개별 참조만 수행했으며, Git push 직전의 원격 광고 SHA를 manifest와 대조하는 pre-push 검사 및 서버의 이전 SHA 비교를 적용했습니다. force push·이력 재작성은 하지 않았습니다.

## 전수 감사와 별도 유지 참조

107개 전체의 HEAD·시각·PR·main 포함 여부·고유 커밋·중복·태그·권리·삭제 그룹은 [전수 manifest](verification/branch-consolidation-20261202/branch-audit.json),
실제 삭제한 102개 이름·전체 SHA·관련 PR·번들 식별자·재조회 결과는 [삭제 목록](verification/branch-consolidation-20261202/deleted-branches.json)에 있습니다.
기존 권리 검토 88개를 다시 조사해 A(주 이력 반영) 78개, B(고유 이력 백업 후 정리) 9개, C(별도 결정) 1개로 나눴습니다. R6/R9 파일이 과거에 존재한다는 사실만으로 모든 브랜치를 유지하지 않았습니다.
**C: capstone `feat/monorepo-20261130` / `638ea594d45b` / [PR #44](https://github.com/zohijin-k/26-2-capstone/pull/44)**는 D14에 삭제 여부를 별도 결정하도록 명시해 유지했습니다. #44는 Closed·미병합 상태이며 [#45](https://github.com/zohijin-k/26-2-capstone/pull/45)가 대체했습니다.
브랜치 삭제가 과거 공개 자료·PR 참조·태그·포크의 제거 또는 권리 승인을 의미하지 않습니다. R6/R9와 #44·공개 이력 처리는 계속 기관/권리자 결정 사항입니다.

## 비공개 Git 백업과 독립 복원

번들은 공개 저장소에 올리지 않았습니다. 작업 소유자 계정 전용 경로(디렉터리 0700, 번들 0600)에 보관하며 담당자는 소유자에게 아래 번들 식별자로 요청합니다.
R6/R9 및 #44 Git 객체가 포함될 수 있어 공개·재배포하지 않으며, 기관/권리자가 전달 범위를 결정하기 전 외부에 전달하지 않습니다. 암호화 보관이라고 주장하지 않습니다.
공개된 [백업 검증 목록](verification/branch-consolidation-20261202/backups.json)은 파일 식별자·SHA-256·검증 결과만 제공합니다. 비공개 경로·번들 본문·원본 자료는 게시하지 않습니다.

| 번들 식별자 | 크기(bytes) | main에 없는 고유 커밋(저장소 내 중복 제거) | 검증 |
|---|---:|---:|---|
| `26-2-capstone.bundle` | 72,123,000 | 16 | bundle verify / 독립 mirror 복원 / fsck / 모든 ref·전체 그래프 일치 |
| `26-2-savings-officer.bundle` | 9,861,230 | 11 | bundle verify / 독립 mirror 복원 / fsck / 모든 ref·전체 그래프 일치 |
| `26-2-savings-applicant.bundle` | 6,086,067 | 0 | bundle verify / 독립 mirror 복원 / fsck / 모든 ref·전체 그래프 일치 |
| `26-2-youth.bundle` | 27,192,992 | 8 | bundle verify / 독립 mirror 복원 / fsck / 모든 ref·전체 그래프 일치 |

고유 커밋은 저장소별 16·11·0·8개이며, capstone 16개 중 11개는 원격에도 유지한 #44 이력입니다. 브랜치별 고유 목록과 복원 가능한 전체 SHA는 manifest로 추적합니다.
백업에는 시작 시 main·모든 원격 브랜치·preserve·태그·미병합 실험 그래프를 포함했습니다. 독립 복원 저장소는 기존 객체 디렉터리의 alternates·하드링크에 의존하지 않습니다.
기존 태그는 **11개 모두 이름·참조 SHA·peeled SHA 동일**합니다. history의 HEAD·트리·README blob도 기존 preserve와 정확히 같습니다.

복원은 새로운 비공개 경로에서 수행합니다. 예:

```sh
git init --bare /private/새경로/verify.git
git -C /private/새경로/verify.git bundle verify /비공개/26-2-capstone.bundle
git clone --mirror /비공개/26-2-capstone.bundle /private/새경로/capstone.git
git -C /private/새경로/capstone.git show-ref
git clone /private/새경로/capstone.git /private/새작업경로
git -C /private/새작업경로 switch --detach <manifest의-전체-SHA>
```

기존 저장소를 reset/clean/pull/prune할 필요가 없습니다. GitHub로 복원·공개하는 작업은 별도 결정입니다.
번들은 Git 객체·참조를 보존합니다. 과거 GitHub 댓글/리뷰/CI 로그를 모두 복제했다는 뜻은 아닙니다. PR 번호·원문 URL·head SHA·댓글/리뷰/checks 출처, 최종 main의 CI run ID를 비공개 메타데이터에 기록했습니다. 원격 로그 보존 기간은 보장하지 않습니다.

## 코드·검증 기준과 문서 변경

브랜치 삭제 전후 네 main SHA와 전체 파일 트리는 동일했습니다. 다음 시작 SHA는 삭제 직후에도 그대로였습니다.

| 저장소 | 정리 전·삭제 직후 main 전체 SHA |
|---|---|
| 26-2-capstone | `c0b9844e9c4a97773616641511002ac41ef17bd4` |
| 26-2-savings-officer | `05bed427b9beb46a23c4c8d77ffb5405c7736157` |
| 26-2-savings-applicant | `cfa12e86c2f9b220251754c3445d8f8218fb3bf4` |
| 26-2-youth | `f6b971600b82bf6366a37619436a182aeab9c2c0` |

이 안내 및 README 경로 정리 PR은 이후 main의 문서 커밋을 추가하므로 최종 main SHA는 해당 PR의 merge commit입니다. 실행 코드·모델·OCR manifest·판정 로직·CI 설정은 바꾸지 않습니다.
각 앱의 루트 README와 기존 스냅샷 전용 메타데이터/CI 예외를 제외한 **3,555개** 파일은 Monorepo와 분리 저장소에서 Git blob·실행 모드가 일치합니다. 공통 OCR manifest와 모델 핀은 시작 기준과 같습니다.
기존 [25번](25-final-resync-handoff.md)의 전체 회귀·ONNX·실제 UI/HTTP 증거는 동일 실행 소스에 연결합니다. 앱 실행 코드 변경이 없어 전체 OCR pytest를 다시 실행하지 않았습니다. 문서 PR의 정확한 head 및 최종 main CI는 GitHub PR/Actions 기록과 최종 비공개 보고서에서 확인합니다.
공개 원격 SHA의 최종 값·CI run ID·원본 로컬 Git 상태 대조는 최종 로컬 `FINAL.json`과 `REPORT.txt`에 기록합니다. 문서 파일 안에 자기 자신을 포함하는 최종 커밋 SHA를 고정하지 않습니다.

## 기관 전달과 남은 결정

공식 전달 기준은 capstone/main 전체 Monorepo와 기존 검증·인수인계 문서입니다. history는 과거 코드 조회용이며, 권리 미확정 객체를 포함할 수 있는 번들은 자동 전달 대상이 아닙니다.
기관 GitHub 관리 계정·수령 담당자·실제 전달 및 수령 확인, 프로젝트/PyMuPDF/모델·사전·글꼴 라이선스, R6/R9 및 #44/D14, D10·D10-b와 youth 주소이력 등 사업 정책은 [기관 결정 요청서21](21-institution-decision-request.md)와 [결정 목록12](12-institution-decisions.md)에 따라 남깁니다.
R8 전달 불가를 유지합니다. 배포·운영 DB·기관 정책·라이선스를 바꾸지 않았으며, 운영 준비 완료나 자동 최종 심사로 표시하지 않습니다. **DELIVERY_PENDING**을 유지합니다.
