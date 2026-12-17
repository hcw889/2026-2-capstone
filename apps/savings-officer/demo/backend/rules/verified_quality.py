"""Keep the measured resolution, but distinguish it from actual legibility."""
import json
import re

from engine.config import OCR_CONFIDENCE_THRESHOLD
from engine_v2.pipeline.text_layer_trust import SCAN_MATCH
from .doc_types import DocType


def verified_small_print(read: dict, file_format: str) -> bool:
    """Use the same local OCR evidence before and after serialization.

    This only affects the generic resolution advisory. Missing insurance type,
    zero amounts and all other findings keep their independent review policy.
    """
    if (read.get("tier") != "localocr" or read.get("engine") != "own"
            or read.get("is_screen_capture") or read.get("is_encrypted")
            or not read.get("issue_date") or read.get("image_quality") not in (.5, .55)):
        return False
    fields, boxes = read.get("fields"), read.get("bboxes")
    if not isinstance(fields, dict) or not isinstance(boxes, dict):
        return False
    try:
        score = read["confidence"]
        if type(score) not in (float, int) or not OCR_CONFIDENCE_THRESHOLD <= score <= 1:
            return False
        if not all(fields.get(k) and boxes.get(k) for k in ("성명", "생년월일", "발급일")):
            return False
        checks = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*) 통과", fields.get("판독검증", ""))
        failed = fields.get("판독검증실패", "")
        if not checks or int(checks[2]) - int(checks[1]) != int(bool(failed)):
            return False
        kind = read.get("detected_doc_type")
        if file_format.lower() == "pdf":
            return (kind == DocType.RESIDENT_ABSTRACT and read["image_quality"] == .5
                    and read.get("fallback_reason") == SCAN_MATCH and not failed
                    and not fields.get("주소이력상태") and bool(fields.get("전입일")))
        if (file_format.lower() not in {"jpg", "jpeg", "png"} or read["image_quality"] != .55
                or read.get("page_count") != 1 or read.get("fallback_reason")):
            return False
        size, = json.loads(fields["원본이미지크기"])
        if not 700 <= min(size["width"], size["height"]) < 1000:
            return False
        if kind == DocType.BIZ_REG_PROOF:
            return (not failed and fields.get("양식판독상태") == "완전"
                    and bool(fields.get("개업일") and boxes.get("개업일"))
                    and OCR_CONFIDENCE_THRESHOLD <= float(fields["근로근거신뢰도"]) <= 1)
        if kind == DocType.NHIS_PAYMENT and failed in ("", "insurance_type_found"):
            months = json.loads(fields["월별고지금액"])
            return (isinstance(months, dict) and bool(months) and bool(boxes.get("월별고지금액"))
                    and all(re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month)
                            and isinstance(value, str) and re.fullmatch("[0-9]+", value)
                            for month, value in months.items()))
    except (TypeError, KeyError, ValueError, OverflowError):
        return False
    return False
