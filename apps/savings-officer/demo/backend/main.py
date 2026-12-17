"""데모 사이트 백엔드 엔트리.

기동 (저장소 루트에서):
    python -m uvicorn demo.backend.main:app --env-file .env --reload --port 8000

`demo.backend`는 패키지로 동작한다. 루트에서 띄워야 engine_adapter가 저장소
루트를 sys.path에 올려 `engine/`을 import 할 수 있다. 담당자 화면은 `.env`의
`OFFICER_PASSWORD`, `OFFICER_SESSION_SECRET`이 있어야 쓸 수 있다.
"""

from contextlib import asynccontextmanager
from dataclasses import asdict
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import applications, arrears, criteria, documents, files, forms, intake, officer, officer_export, review, subsidy, supplements
from .applicant_access import ApplicantAccess
from . import ocr_gate, upload_journal
from .api import common, resume
from .engine_adapter import apply_runtime_overrides
from .models import init_db
from .ocr.localocr import preload_own
from .officer_auth import OfficerAccess
from .officer_auth import router as officer_auth_router
from .officer_summary import SummaryWorker, worker_enabled
from .rules.programs import DOUBLE_SAVINGS, PROGRAMS, get_program
from .rules.self_check import item_numbers
from .rules.subsidy import catalog


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 엔진 config를 공고문 실제값으로 덮어쓴다. 엔진 파일은 건드리지 않는다.
    apply_runtime_overrides()
    init_db()
    # 11-28: 강제 종료가 남긴 업로드 잔여물을 저널 근거로 정리한다. 실패해도 기동은 막지 않는다(다음 기동이 다시 본다).
    try:
        upload_journal.recover(common.STORAGE)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).error("업로드 저장소 복구 실패: %s", type(exc).__name__)
    # 11-28: 판독은 전용 작업 프로세스에서 돈다. 그 프로세스가 own OCR 모델을 미리 불러온다(첫 업로드의 로드 지연 없음).
    # 격리를 끈 서버(OCR_READ_ISOLATION=thread)만 전처럼 이 프로세스에 모델을 불러온다.
    if ocr_gate.start_isolation() == "thread":
        preload_own()
    # 담당자 화면 AI 종합의견을 접수 순서대로 미리 만들어 둔다(전북AI가 켜져 있을 때만).
    worker = SummaryWorker() if worker_enabled() else None
    if worker is not None:
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            worker.stop()
        # 11-28: 정리 단계. 정상 종료에서는 요청이 모두 끝난 뒤라 남은 판독이 없고, 요청이 취소된 종료에서는 남은 대기 건을 버린다.
        ocr_gate.shutdown()
        # 작업 프로세스를 끝내고, 취소된 업로드의 정리(파일·저널 항목 삭제)가 끝나기를 잠깐 기다린다: 이 훅이 끝나면
        # 서버 프로세스가 곧바로 종료되므로, 그 전에 끝내지 못한 정리는 다음 기동의 복구로 넘어간다.
        await ocr_gate.close_isolation()


app = FastAPI(
    title="전북청년 두배적금·취업지원패키지 신청서류 자동 검토 시스템",
    version="0.1.0",
    lifespan=lifespan,
)

# 데모는 vite dev 서버(5173)에서 호출한다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# 라우터보다 먼저 신청자 본인 쿠키와 담당자 로그인을 확인한다. 나중에 붙인 것이
# 바깥이라 담당자 검사가 가장 먼저 돈다(.trellis/spec/backend/access-control.md).
app.add_middleware(ApplicantAccess)
app.add_middleware(OfficerAccess)


app.include_router(applications.router)
app.include_router(resume.router)
app.include_router(intake.router)
app.include_router(criteria.public_router)
app.include_router(criteria.officer_router)
app.include_router(documents.router)
# 취업지원패키지 지원 항목 선택 + 실비 계산(P5). 사업이 두 개가 되는 지점이다.
app.include_router(subsidy.router)
app.include_router(supplements.router)
app.include_router(review.router)
# 작성 서식 PDF 내보내기(P7, 선택). 여기도 inline 으로만 나간다.
app.include_router(forms.router)
# 담당자 로그인·세션 확인·로그아웃. 나머지 /api/officer 경로는 로그인해야 열린다.
app.include_router(officer_auth_router)
# 담당자 심사 화면(P4). 원본은 files 라우터가 inline으로만 흘린다 — 다운로드 경로는 없다.
app.include_router(officer.router)
# 담당자 신청 목록 표 저장(묶음 B3). P4 허용 목록의 이유와 범위는 api/officer_export.py 머리 주석에 있다.
app.include_router(officer_export.router)
# 적립금 납입 확인(묶음 B4): 명부·입금 내역 파일 대조, 저장하지 않음
app.include_router(arrears.router)
app.include_router(files.router)


@app.get("/api/health")
def health() -> dict:
    """프로세스가 응답하는지(status)와 서류 판독 실행 상태(ocr). 개수와 상태 이름만 싣는다(문서·경로 정보 없음).

    ocr.worker: idle(대기) | reading(판독 중) | starting(모델 로딩) | down(작업 프로세스 없음) | none(격리 꺼짐).
    """
    return {"status": "ok", "ocr": ocr_gate.status()}


@app.get("/api/programs")
def list_programs() -> list[dict]:
    """사업 목록 + 신청기간 + 정원.

    랜딩 화면의 사업 선택과, 사업별 분기(연령 기준·서류 인정일·보완 정책)의
    단일 소스다.
    """
    return [_serialize(code) for code in PROGRAMS]


@app.get("/api/programs/{code}")
def get_program_detail(code: str) -> dict:
    return _serialize(code)


def _serialize(code: str) -> dict:
    program = get_program(code)
    data = asdict(program)
    if code == DOUBLE_SAVINGS:
        window = intake.current_intake()
        data["intake"] = window
        data["apply_period"] = [window["starts_at"][:10], window["ends_at"][:10]]
        data["detail"]["apply_open_time"] = window["starts_at"][11:]
        data["detail"]["apply_close_time"] = window["ends_at"][11:]
    from .rules.criteria import latest, read_criteria

    current = read_criteria(latest(code))
    data["announcement_date"] = current["announcement_date"]
    default_rule = current.get("document_issue_fallback", {"mode": "none"})
    data["document_cutoff"] = (
        default_rule.get("date") if default_rule.get("mode") == "after_date"
        else current["announcement_date"] if default_rule.get("mode") == "after_notice"
        else ""
    )
    supplement = current["supplement"]
    data["allows_supplement"] = supplement["allowed"]
    data["supplement_days"] = supplement["days"]
    data["is_first_come"] = program.is_first_come
    data["quota_total"] = program.quota_total
    #: 화면이 몇 문항을 물어야 하는지. 두배적금 8문항 / 취업패키지 2문항.
    data["self_check_items"] = item_numbers(code)
    #: 지원 항목 목록. 금액·횟수·추가서류가 전부 여기서 나간다.
    data["subsidy_catalog"] = catalog(current["subsidy_catalog"]) if program.has_subsidy_items else None
    return data
