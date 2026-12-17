# 검증 말뭉치 생성기·실행기 (공개)

[← START HERE](../README.md)

개발 기기의 비공개 검증 증거(R7) 가운데 **재현에 꼭 필요한 합성 자료를 다시 만드는 스크립트**만 모았습니다. 기존 비공개 출력 PDF는 넣지
않았습니다. 새로 작성한 독립 평가의 정답·합성 판독 결과 JSON은 `results/`에 공개하며 PDF는 생성기로 만듭니다. 모든 자료는 가상 인물·가상 주소·예시 번호입니다.

전제: 이 저장소에서 `scripts/setup.sh`·`scripts/fetch-models.sh`를 마쳐 `apps/savings-officer`·`apps/youth`에 `.venv`와 해시 확인한 모델이 있다
([06 §1~2](../06-run-and-verify.md)). 생성기는 `apps/savings-officer`(또는 `apps/youth`) 폴더에서 그 앱의 venv로 실행합니다(앱의 합성 표본 도우미 `engine_v2/tests`를 씁니다).

| 파일 | 하는 일 | 쓰는 곳 |
|---|---|---|
| `make_upload_set.py` | 데모 본인인증 신원(김전북/1999-01-01)과 맞는 글자층 초본 PDF·스캔 그림(12-17부터 자체 OCR 대조 성공 PDF는 적합, 스캔은 확인필요) | [06 §3](../06-run-and-verify.md#3-합성-데이터로-실행) 업로드 따라 하기 |
| `gen_onepage.py` | 1쪽 글자층 초본 완결성 말뭉치 25건(쪽표기·끝 표시·잘린 줄 등) | 11-29 완결성 감사 |
| `render_scans.py` | 글자층 없는 가상 스캔 PDF(11-26) | 스캔 안전장치 |
| `run_common_ocr.py` | 저장소 하나의 실제 PP-OCRv5 판독(`read_document`)과 그 사업의 초본 판정(`assess_upload`)을 말뭉치마다 JSONL로 | 아래 `run_corpus.sh`가 부른다 |
| `run_corpus.sh` | 두 앱(`apps/savings-officer`=두배적금, `apps/youth`=취업지원패키지)에 같은 말뭉치를 차례로 돌린다 | `scripts/onnx_smoke.sh`도 이것을 쓴다 |
| `summ.py` | 두 앱 결과를 표로(기대값과 어긋나면 `WRONG PASS`·`LOST PASS` 표시) | |
| `d9_dependency_surface.py` | 공통 OCR 코드가 쓰는 manifest 밖 이름과 그 정의를 두 앱에서 AST로 비교 | [08 §2-1](../08-limitations-and-decisions.md) D9 |

```bash
# 예: 1쪽 글자층 초본 완결성 말뭉치를 만들고 두 사업에서 돌리기. 저장소 루트에서 시작한다.
ROOT=$(pwd)
WORK="$ROOT/.run/verification-work"; mkdir -p "$WORK"      # 말뭉치·결과(결과에 이 기기 경로가 들어간다, Git 무시). 다 보면 rm -rf "$WORK"
(cd apps/savings-officer && .venv/bin/python "$ROOT/handoff/verification/gen_onepage.py" "$WORK/onepage")
(cd "$WORK" && zsh "$ROOT/handoff/verification/run_corpus.sh" onepage "$WORK/onepage")
python3 handoff/verification/summ.py "$WORK/results/onepage"
# 12-17 두 사업의 관측 결과는 handoff/33-pdf-render-match.md 참고. 명백히 누락된 NO_PASS 사례의 WRONG PASS는 0이어야 한다.
#   보류 전 main에서는 C4, C5, F2, F3, F5, R1, R2, R3이 두 사업 모두 WRONG PASS였다 — 08 §2의 '쪽표기도 끝 표시도 없는 1쪽',
#   '글자층을 편집해 이력 줄·쪽표기·끝 표시를 지운 초본' 줄(정책 결정 D3, 진위 문제). 보류를 풀면 이 8줄이 다시 나와야 판독이 그대로인 것이다.
# D9 의존 범위
python3 handoff/verification/d9_dependency_surface.py apps/savings-officer apps/youth
# 표의 23줄 가운데 '직접 쓰는 이름'이 빈 4줄(사업 블록만 쓰는 모듈)과 manifest가 이미 사업별로 빼 둔 localocr·pdftext를 빼면 08 §2-1의 17개다.
```

주의:
- `render_scans.py`는 macOS 시스템 글꼴(Apple SD Gothic Neo)을 씁니다. 그 도구가 없는 기기에서는 그 사례만 실패하거나 모양이 달라집니다. 만든 PDF에는 시스템 글꼴이 들어가므로
  **공개 저장소에 올리지 않습니다**([10 §5](../10-rights-and-licences.md)).
- 실행기는 JBAI·fixture를 끈 채 실제 OCR만 씁니다. 결과 JSONL에는 실행한 기기의 경로가 들어갑니다.
- 11-30 기준 결과 요약은 [08 §2-2](../08-limitations-and-decisions.md)에 있습니다. 아직 막지 못한 우회 방법(겹친 숨김·글자 대응·읽는 순서)을 만드는 생성기
  (화면·글자층 불일치 말뭉치 `gen_visual.py`, D10 말뭉치 `gen_d10.py`, 두 차례 독립 검토의 공격 스크립트)는 공개하지 않고 비공개 검증 묶음(R7)에만 둡니다.
  글자층·화면 일치 안전장치(S4)의 회귀는 각 앱의 `test_text_shown_consistency`가, 초본 자동 PASS 보류(S8)는 `test_resident_auto_pass_hold`가 맡습니다.

## 최신 독립 합성 평가와 UI 검증

- [independent_eval.py](independent_eval.py): 회귀 생성기를 재사용하지 않은 28건의 새 입력과 사전 정답, 실제 판독·사업 판정, 분모·오류를 보존한 집계.
- [independent_gold.json](independent_gold.json): 첫 측정 전 고정한 입력 해시·종류·필드·수용 기준. 재생성 시 암호화 PDF 등의 바이트 해시는 달라질 수 있습니다.
- [결과 요약](results/independent-20261130-summary.json): 측정 head·모델 해시·모든 분모·시간·프로세스 peak RSS. 같은 28건을 두 사업에 각각 적용했습니다.
- [review_workflow.e2e.mjs](review_workflow.e2e.mjs): 실제 브라우저의 초기 조회 오류·문서 전환·가시적인 PDF 잉크·메모 보존·화면 너비 회귀.
  UI용 원본에는 보이는 합성 표시를 넣습니다. 입력 actor는 합성 제출 fixture이며 OCR 정답으로 쓰지 않습니다.
- [13 평가 보고](../13-final-quality-evaluation.md): 자동 처리 0건, 필드 일치의 한계, 사람 평가 부재와 실제 실행 범위.

생성·실행 명령은 [06 §7](../06-run-and-verify.md#7-추가-검증의-재현-범위)에 있습니다.
기존 비공개 우회 생성기는 그대로 비공개로 유지하며, 새 생성기는 초본 보류를 확인하는 직접 작성한 단순 가림 표본 한 건을 포함합니다.


## 필드 품질 개선 평가 (별도 18건)

[16 개선 보고](../16-field-quality-improvements.md)의 `field_quality_eval.py`는 기존 28건과 다른 직접 작성 ReportLab 합성 표본을 만든다.
생성 전용 환경에는 `reportlab==5.1.2`, `fonttools==4.69.1`이 필요하다. 제품의 잠금 의존성은 변경하지 않는다.
기존 28건은 회귀셋으로 보존하며, 새 표본의 생성·정답 고정 후 생산 추출기를 수정했다. 실제 접수 성능이나 별도 사람 검수로 해석하지 않는다.
`field_quality_compare.py results/field-quality-20261130`은 공개된 전후 JSONL의 정답·분모·판정을 재집계한다.
`field_visibility.e2e.mjs`는 `UI_E2E_ACTORS`의 합성 actor (`app,port,application_id,original_document_id,hidden,source`)로 실제 로그인과 원본·추출값의 표시를 검증한다.
`PLAYWRIGHT_MODULE`, 필요 시 `CHROMIUM_EXECUTABLE`, `E2E_OUTPUT_DIR`을 지정한다. `RECORD_BASELINE=1`은 관측만 기록하며 통과 판정으로 쓰지 않는다.
