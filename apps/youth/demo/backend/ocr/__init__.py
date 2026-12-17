"""OCR 폴백 체인.

Tier1(fixture) → Tier1.2(전북AI OCR) → Tier1.5(로컬 OCR, engine_v2) → Tier2(PDF 텍스트)
→ Tier3(상용 API) 순으로 시도하고, 전부 미스면
신뢰도 0짜리 결과를 돌려준다. 신뢰도 0은 엔진에서 NEEDS_REVIEW가 되어 담당자 큐로
가므로, 어떤 파일이 올라와도 화면이 멈추지 않는다.

처음 3계층 설계는 .trellis/tasks/09-16-demo-site/design.md 4절(이력)이다. 지금의 계층 경계와 그 이유는
.trellis/spec/backend/common-ocr-parity.md·resident-scan-completeness.md·text-layer-visibility.md·ocr-execution.md.
모든 계층이 끝난 뒤 read_document가 공통으로 보는 것: 머리표만 있는 값 제거, 필수 항목 보강, 파일 근거, 주민번호 마스킹,
글자층 글자가 화면에 보이는지(_cap_unshown_text).
"""

import time
from engine_v2.pipeline.privacy import mask_data, mask_rrn

from ..rules.doc_types import DocType
from .base import BBox, OcrAdapter, OcrFallback, OcrResult
from .fixture import NAME as FIXTURE_TIER, FixtureOcr, fixture_ocr_enabled, fixture_keys
from .jbai import JbaiOcr
from .localocr import LocalOcr, ensure_nhis_required_fields, ensure_business_required_fields, exception_code
from .pdftext import PdfTextOcr, split_pdf_pages
from .upstage import UpstageOcr

#: 시도 순서. 앞 계층이 None을 돌려주면 다음으로 넘어간다.
#: FixtureOcr는 기본으로 꺼져 있어 정상 실행에서는 항상 None이다. 합성 시험만 명시적으로 켠다
#: (`fixture.synthetic_fixture_ocr`).
#: 전북AI(JbaiOcr)는 JBAI_API_KEY·JBAI_ALLOW_REAL_DOCS가 모두 있을 때만, 판독기가 있는 서류
#: (초본·등본·납부확인서·자격득실)의 텍스트 레이어 없는 파일을 맡는다. 실패하면 OcrFallback으로
#: 사유를 남기고 LocalOcr가 이어받는다.
#: LocalOcr는 그림 파일·글자층 없는 PDF를 OCR로 읽고, 글자층 PDF 가운데 초본·건강보험(납부·자격득실·자격 통지서)·4대보험·
#: 사업자등록증명·일용근로·취업 추가서류도 engine_v2 추출기로 읽는다(초본은 그림 내용이 있으면 모든 쪽 렌더링 OCR, 없으면
#: 모든 쪽 쪽표기 확인). 그 밖의 글자층 PDF는 None을 돌려 Tier2(PdfText, 첫 쪽 글자층만)에 넘긴다. OCR 엔진이 없으면 대개
#: None이지만, 그림 섞인 글자층 초본과 작업량 한도를 넘은 문서는 Tier2로 넘기지 않고 담당자 확인 결과를 돌려준다.
CHAIN: list[OcrAdapter] = [FixtureOcr(), JbaiOcr(), LocalOcr(), PdfTextOcr(), UpstageOcr()]


#: 격리된 판독이 결과 없이 끝난 문서의 사유 코드(ocr_gate.ReadStopped.code). 결과의 fallback_reason에
#: ``RESOURCE_LIMIT:<코드>``로 남는다 — 작업량 한도로 읽지 않은 문서와 같은 '읽지 않음' 표시(limits.NOT_READ_MARK)라서
#: '읽어 보았으나 못 읽음'을 전제로 한 판정(원본 해상도 미달 등)이 적용되지 않는다.
STOPPED_READ_CODES = ("READ_TIMEOUT", "READ_FAILED")
#: 판독에 덧붙이는 파일 검사(동의서 표시·서명 확인 등) 하나의 강제 시한(초). 쪽 하나를 그려 견주는 작업이다.
FILE_CHECK_SECONDS = 60


def unread_result(code: str) -> OcrResult:
    """자동 판독이 중단된 문서의 담당자 확인 결과. **파일을 열지 않는다.**

    작업량 한도를 넘은 문서(localocr._workload_review_result)와 같은 모양이다: 서류 종류 미판별·신뢰도 0·`판독실패` 문구.
    파일 근거(원본 그림 크기·해상도 등급)는 붙이지 않는다 — 시스템이 끝까지 읽지 못한 문서에 화질 미달 같은 판정이
    붙지 않게, 그리고 결과가 '근거를 구하는 데 성공했는지'에 따라 달라지지 않게 한다. 항상 담당자 확인이다.
    """
    from .localocr import workload_message

    code = code if code in STOPPED_READ_CODES else "READ_FAILED"
    return OcrResult(
        detected_doc_type=None,
        confidence=0.0,
        image_quality=1.0,  # 판독을 하지 않았을 뿐 화질 측정이 아니다.
        fields={"판독실패": workload_message(code)},
        tier="none",
        engine="none",
        fallback_reason=f"RESOURCE_LIMIT:{code}",
    )


def _read_wall_seconds() -> float:
    """문서 한 건의 판독 전체에 주는 강제 시한(초): 판독 자체의 한도 + 전북AI 키(JBAI_API_KEY)가 있으면 그 응답 대기분.

    JBAI_ALLOW_REAL_DOCS가 꺼져 전북AI 계층이 돌지 않아도 키만 있으면 더한다 — 시한을 넉넉히 잡는 쪽이다(jbai.enabled()와 다르다).
    """
    import os

    from engine_v2.pipeline.limits import MAX_READ_WALL_SECONDS
    from . import jbai

    remote = 3 * (jbai._timeout() + jbai.MAX_RETRY_WAIT_SEC) if os.environ.get(jbai.KEY_ENV) else 0
    return MAX_READ_WALL_SECONDS + remote


def isolated_reader(reader):
    """``reader(file_path, expected)``를 판독 실행 게이트의 격리 경계 안에서 부르는 판독기를 돌려준다 (11-28).

    서버가 격리를 켰으면(`ocr_gate.start_isolation`) 작업 프로세스에서, 아니면 부른 자리에서 그대로 돈다(결과는 같다).
    작업 프로세스를 시한 초과로 종료시켰거나 그 프로세스가 죽었으면 예외 대신 '읽지 못함 → 담당자 확인' 결과를 돌려준다
    (일부만 읽은 결과도, 읽지 않은 내용에 근거한 부적합도 없다). 요청 취소로 중단한 판독은 결과가 없다
    (`ocr_gate.ReadCancelled`가 그대로 난다 — 그 업로드는 저장하지 않는다).
    """
    from .. import ocr_gate

    def read(file_path: str, expected: DocType | None = None) -> OcrResult:
        try:
            return ocr_gate.run_isolated(reader, file_path, expected, seconds=_read_wall_seconds())
        except ocr_gate.ReadStopped as stopped:
            return unread_result(stopped.code)

    return read


def isolated_file_check(check, file_path: str, unknown: dict) -> dict:
    """판독 결과에 덧붙이는 파일 검사 ``check(file_path) -> dict``를 격리 경계 안에서 부른다 (11-28).

    올린 파일을 열어 그리는 검사(행정정보 동의서 스캔의 표시·서명 확인)도 서버 프로세스에서 돌리지 않는다. 격리가 꺼져
    있으면 그 자리에서 부른다. 시한 초과·작업 프로세스 종료·검사 오류면 ``unknown``(확인하지 못했다는 관측값)을 돌려준다 —
    그 값은 담당자 확인으로 이어진다. 요청 취소는 `ocr_gate.ReadCancelled`가 그대로 난다.
    """
    from .. import ocr_gate

    try:
        return ocr_gate.run_isolated(check, file_path, seconds=FILE_CHECK_SECONDS)
    except (ocr_gate.ReadStopped, ocr_gate.ReadError):
        return dict(unknown)


#: 판독 신뢰도를 이 값 이하로 묶으면 엔진 임계값(0.85) 아래라 자동 적합(PASS)이 없다(LOW_OCR_CONFIDENCE → 담당자 확인).
#: 렌더링 대체 판독(localocr._read_raster_abstract)과 같은 값이다.
UNSHOWN_TEXT_CONFIDENCE_CAP = 0.4


def _cap_unshown_text(result: OcrResult, file_path: str, *, matched_form: DocType | None = None) -> None:
    """11-29 (RC 후속): 판정에 쓴 글자가 사람이 보는 쪽과 다를 수 있는 PDF는 자동 적합을 내지 않는다.

    모든 판독 계층이 지난 뒤 한 번 본다(PdfText·글자층 단어·글자층 초본 쪽표기 등 글자층을 읽는 길이 여러 곳이다).
    글자층에 있으나 렌더링에서 보이지 않는 글자가 있으면(localocr.unshown_text_pages) 판독값은 그대로 두고 신뢰도를
    UNSHOWN_TEXT_CONFIDENCE_CAP 이하로 묶고 사유 ``TEXT_NOT_SHOWN:<쪽 수>``를 남긴다 — 담당자가 원본 화면과 판독값을 견준다.
    확인 자체를 끝내지 못하면(쪽·그림 한도, 오류) 같은 처리에 ``TEXT_SHOWN_UNCHECKED:<코드>``. 어느 쪽도 FAIL을 만들지 않는다.
    이미 자동 판정의 근거가 될 수 없는 결과(전체 신뢰도 0.4 이하이며 날짜별 근거도 없음)와 PDF가 아닌 파일은 열지 않는다(비용).
    경로에 파일이 없으면 보지 않는다: 비교할 글자층이 없다(이미 읽은 쪽을 넘겨 판정만 다시 하는 측정 도구·시험이 가짜 경로를 쓴다.
    업로드 판독은 항상 저장된 파일을 읽는다).
    문서가 진짜인지(위변조)는 이 확인으로 알 수 없다: 보이는 글자 자체를 고친 PDF는 그대로 읽힌다.
    시험: tests/test_text_shown_consistency.py (CI 필수). 이 확인은 모든 계층 뒤에 둔다 — 계층 안으로
    옮기면 글자층을 읽는 다른 길(PdfText 등)이 빠진다.
    """
    from pathlib import Path

    # Date-specific certainty can preserve a FAIL even when global OCR is low.
    # It therefore needs the same visible-source check; a low global score must
    # not let hidden issue text bypass it (test_job_evidence_trust).
    if ((result.confidence <= UNSHOWN_TEXT_CONFIDENCE_CAP
         and "판정날짜신뢰도" not in result.fields) or not str(file_path).lower().endswith(".pdf")
            or not Path(file_path).is_file()):
        return

    from engine_v2.pipeline.limits import OcrWorkloadExceeded
    from .localocr import TEXT_NOT_SHOWN, TEXT_SHOWN_UNCHECKED, unshown_text_pages

    try:
        pages = (unshown_text_pages(Path(file_path), matched_form=matched_form)
                 if matched_form is not None else unshown_text_pages(Path(file_path)))
        reason = f"{TEXT_NOT_SHOWN}:{len(pages)}" if pages else ""
    except OcrWorkloadExceeded as exc:
        reason = f"{TEXT_SHOWN_UNCHECKED}:{exc.code}"
    except Exception as exc:  # noqa: BLE001 - 확인하지 못한 문서는 자동 적합으로 보내지 않는다
        reason = f"{TEXT_SHOWN_UNCHECKED}:{exception_code(exc)}"
    if reason:
        result.confidence = min(result.confidence, UNSHOWN_TEXT_CONFIDENCE_CAP)
        result.fallback_reason = " / ".join(filter(None, [result.fallback_reason, reason]))


def read_document(file_path: str, expected: DocType | None = None) -> OcrResult:
    """서류 한 건을 판독한다. 예외를 밖으로 내보내지 않는다."""
    started = time.perf_counter()
    result: OcrResult | None = None
    fallback_reasons: list[str] = []
    fallback_result: OcrResult | None = None

    for adapter in CHAIN:
        try:
            result = adapter.read(file_path, expected)
        except OcrFallback as fallback:
            fallback_reasons.append(fallback.reason)  # 담당자 화면에 대체 사유로 남긴다
            if fallback.fallback_result is not None:
                fallback_result = fallback.fallback_result
            result = None
        except NotImplementedError:
            result = None  # 미구성 계층은 조용히 건너뛴다
        except Exception as exc:  # noqa: BLE001 - 한 계층이 터져도 다음으로 넘어가야 한다
            # 예외 문장에는 서류 내용이 섞일 수 있어 클래스 이름만 대체 사유로 남긴다.
            fallback_reasons.append(f"{str(getattr(adapter, 'name', 'tier')).upper()}_EXCEPTION:{exception_code(exc)}")
            result = None
        if result is not None:
            break

    if result is not None and result.tier == FIXTURE_TIER and not fixture_ocr_enabled():
        # 불변식: fixture 판독이 켜지지 않은 프로세스에서는 어떤 업로드 파일도 검증을 건너뛰는
        # fixture 결과를 받지 않는다. 자동 판독 실패로 처리해 담당자가 확인하게 한다.
        fallback_reasons.append("FIXTURE_DISABLED")
        result = None

    if result is None:
        result = fallback_result or OcrResult(
            detected_doc_type=None,
            confidence=0.0,
            image_quality=1.0,  # Recognition failure is not an image measurement.
            fields={"판독실패": "자동 판독이 되지 않아 담당자가 직접 확인합니다."},
            tier="none",
        )
        if fallback_result is not None:
            result.confidence = min(result.confidence, 0.4)

    # 어느 엔진으로 읽었는지와 대체 사유는 담당자 화면 전용이다 (신청자 응답에는 싣지 않는다).
    if not result.engine:
        result.engine = result.tier
    if fallback_reasons and not result.fallback_reason:
        result.fallback_reason = " / ".join(fallback_reasons)
    elif fallback_reasons and result.fallback_reason.startswith("RENDER_RETRY"):
        # LocalOcr 안의 렌더링 대체 판독 사유는 앞 계층 사유 뒤에 이어 둔다.
        result.fallback_reason = " / ".join([*fallback_reasons, result.fallback_reason])

    from engine_v2.pipeline.text_layer_trust import mark_text_pdf, render_matched
    from .render_match import corroborate
    # The print exceptions require an independent complete render match.
    # Retain the original read and cap it if any other hidden text remains.
    if result.detected_doc_type in (DocType.NHIS_PAYMENT, DocType.INSURANCE_4):
        checked = corroborate(result, file_path)
        matched = render_matched(checked.tier, checked.engine, checked.fallback_reason)
        _cap_unshown_text(result, file_path, matched_form=checked.detected_doc_type if matched else None)
        if result.confidence > UNSHOWN_TEXT_CONFIDENCE_CAP:
            result = checked
        elif (result.detected_doc_type == DocType.NHIS_PAYMENT and not result.payment_retry_note
              and "TEXT_NOT_SHOWN:" in (result.fallback_reason or "")):
            step = "글자 표시 확인" if matched else "화면 재판독과 글자층 대조"
            result.payment_retry_note = f"납부확인서 재판독 보류 · PDF {step} 단계에서 확인을 마치지 못했습니다."
    else:
        _cap_unshown_text(result, file_path)
        result = corroborate(result, file_path)
    mark_text_pdf(result, file_path)

    # 모든 OCR 계층이 공통으로 지난 뒤 추출값이 머리표만으로 구성됐는지 확인한다.
    from pathlib import Path
    import sys

    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from engine_v2.pipeline.field_safety import remove_header_only_fields

    for key in remove_header_only_fields(result.fields):
        result.bboxes.pop(key, None)

    ensure_nhis_required_fields(result)
    ensure_business_required_fields(result)

    from .file_evidence import attach_file_evidence, normalize_image_quality
    attach_file_evidence(result, file_path)
    normalize_image_quality(result, file_path)

    result.fields = mask_data(result.fields)
    result.fallback_reason = mask_rrn(result.fallback_reason)
    result.quality_note = mask_rrn(result.quality_note)
    result.classification_evidence = mask_rrn(result.classification_evidence)

    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


__all__ = [
    "BBox",
    "CHAIN",
    "OcrAdapter",
    "OcrResult",
    "fixture_keys",
    "isolated_file_check",
    "isolated_reader",
    "read_document",
    "split_pdf_pages",
]
