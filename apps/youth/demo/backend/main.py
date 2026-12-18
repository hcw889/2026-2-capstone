"""데모 사이트 백엔드 엔트리.

기동 (저장소 루트에서):
    uvicorn demo.backend.main:app --reload --port 8000

`demo.backend`는 패키지로 동작한다. 루트에서 띄워야 engine_adapter가 저장소
루트를 sys.path에 올려 `engine/`을 import 할 수 있다.
"""

from contextlib import asynccontextmanager
from dataclasses import asdict
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import (
    applications,
    criteria,
    documents,
    files,
    forms,
    officer,
    officer_export,
    generic_officer,
    postings,
    posting_workspace,
    posting_draft,
    posting_workflow,
    program_analysis,
    draft_messages,
    review,
    subsidy,
    supplements,
)
from . import ocr_gate, upload_journal
from .api import common, resume
from .engine_adapter import apply_runtime_overrides
from .models import init_db
from .generic_access import GenericApplicantAccess
from .ocr.localocr import preload_own
from .officer_auth import OfficerAccess, router as officer_auth_router
from .rules.programs import PROGRAMS, get_program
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
    try:
        yield
    finally:
        # 11-28: 정리 단계. 정상 종료에서는 요청이 모두 끝난 뒤라 남은 판독이 없고, 요청이 취소된 종료에서는 남은 대기 건을 버린다.
        ocr_gate.shutdown()
        # 작업 프로세스를 끝내고, 취소된 업로드의 정리(파일·저널 항목 삭제)가 끝나기를 잠깐 기다린다: 이 훅이 끝나면
        # 서버 프로세스가 곧바로 종료되므로, 그 전에 끝내지 못한 정리는 다음 기동의 복구로 넘어간다.
        await ocr_gate.close_isolation()


class AccessLogWithoutQuery(logging.Filter):
    """uvicorn 접근 로그의 요청 주소에서 질의 문자열을 뺀다 (11-28).

    담당자 접수 목록의 검색어(`q`: 신청자 이름·신청 번호)가 주소에 실려 접근 로그에 그대로 남았다. 경로와 상태 코드는
    그대로 남기고 `?` 뒤만 가린다. uvicorn의 접근 로그 인자 형식(주소가 세 번째)이 아니면 건드리지 않는다.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (args[0], args[1], args[2].split("?", 1)[0] + "?(생략)", args[3], args[4])
        return True


logging.getLogger("uvicorn.access").addFilter(AccessLogWithoutQuery())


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


app.add_middleware(GenericApplicantAccess)
app.add_middleware(OfficerAccess)
app.include_router(officer_auth_router)

app.include_router(applications.router)
app.include_router(resume.router)
app.include_router(criteria.public_router)
app.include_router(criteria.officer_router)
app.include_router(documents.router)
# 취업지원패키지 지원 항목 선택 + 실비 계산(P5). 사업이 두 개가 되는 지점이다.
app.include_router(subsidy.router)
app.include_router(supplements.router)
app.include_router(review.router)
# 작성 서식 PDF 내보내기(P7, 선택). 여기도 inline 으로만 나간다.
app.include_router(forms.router)
# 담당자 심사 화면(P4). 원본 응답은 inline이며 신청 목록만 별도 엑셀로 제공한다.
app.include_router(officer.router)
app.include_router(officer_export.router)
app.include_router(generic_officer.router)
app.include_router(files.router)
# 사업 저장소. 담당자가 게시한 사업을 신청자가 찾는다. 공고문·서식 PDF도 inline 으로만 나간다.
app.include_router(postings.public_router)
app.include_router(postings.officer_router)
app.include_router(program_analysis.router)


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
