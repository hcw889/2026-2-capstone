"""D10-b: text extraction does not prove visible PDF values.

This temporary technical hold never changes raw values, confidence or certain
FAIL findings. Raster-only OCR and authenticated generated forms keep their path.
A full render match qualifies only a fresh local OCR read. Other text-bearing
PDFs, including mixed documents, keep the hold;
historical engine=pdftext rows can be identified without rewriting snapshots.
"""
import re
from pathlib import Path

AUTO_PASS_HOLD = True
REASON = "PDF_TEXT_UNVERIFIED"
RASTER_ONLY = "PDF_RASTER_ONLY"
RENDER_MATCH = "PDF_RENDER_MATCH_V1"
SCAN_MATCH = "RESIDENT_PRINT_SCAN_MATCH_V1"


def render_matched(tier, engine, reason):
    return tier == "localocr" and engine == "own" and reason == RENDER_MATCH


_TOKEN = re.compile(r"(?:^|[\s/])PDF_TEXT_UNVERIFIED(?::|$)")


def unverified_text_reason(reason):
    return bool(_TOKEN.search(str(reason or "")))


def needs_text_review(doc_type, tier, engine="", reason="", file_format="pdf"):
    if not AUTO_PASS_HOLD or tier == "fixture" or str(doc_type) == "주민등록초본":
        return False
    return (str(file_format).lower() == "pdf" and
            (unverified_text_reason(reason) or engine == "pdftext" or tier == "pdftext"))


def source_reason(doc_type, tier, engine="", reason="", file_format="pdf"):
    if (not AUTO_PASS_HOLD or tier == "fixture" or str(doc_type) == "주민등록초본"
            or str(file_format).lower() != "pdf" or unverified_text_reason(reason)):
        return reason or ""
    # Historical own/missing-engine PDFs may mix OCR and text pages. Absence of
    # a text marker is not proof of raster-only input. A fresh bounded check must
    # explicitly establish that provenance; old snapshots remain untouched.
    if render_matched(tier, engine, reason):
        return reason
    if (RASTER_ONLY not in str(reason or "").split(" / ")
            or engine == "pdftext" or tier == "pdftext"):
        return " / ".join(filter(None, [reason, REASON + ":PROVENANCE_MISSING"]))
    return reason or ""


def mark_text_pdf(result, file_path):
    """Bounded text inspection only; no render/OCR or unbounded page traversal.

    A failed check is unverified too. Missing paths are measurement/test callers;
    real uploads always read an existing staged file.
    """
    if (not AUTO_PASS_HOLD or result.tier == "fixture" or (result.confidence < .85 and result.engine != "own")
            or render_matched(result.tier, result.engine, result.fallback_reason)
            or str(result.detected_doc_type) == "주민등록초본"
            or Path(file_path).suffix.lower() != ".pdf" or not Path(file_path).is_file()):
        return
    reason = ""
    try:
        import pymupdf
        from .limits import MAX_OCR_PAGES
        with pymupdf.open(file_path) as doc:
            if len(doc) > MAX_OCR_PAGES:
                reason = REASON + ":PAGE_LIMIT"
            elif any(page.get_text().strip() for page in doc):
                reason = REASON
            else:
                reason = RASTER_ONLY
    except Exception:  # A failed inspection cannot establish source certainty.
        reason = REASON + ":UNCHECKED"
    if reason and not unverified_text_reason(result.fallback_reason):
        result.fallback_reason = " / ".join(filter(None, [result.fallback_reason, reason]))
