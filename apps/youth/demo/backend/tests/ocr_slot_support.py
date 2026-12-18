"""Exercise the OCR-enabled evidence path independently of the manual job policy."""
import pytest

from demo.backend.api import common


@pytest.fixture
def ocr_evidence(monkeypatch):
    original = common.build_checklist

    def checklist(*args, **kwargs):
        rows = original(*args, **kwargs)
        for req in rows:
            if req.slot_key in {"interview_1_confirmation", "certificate_1_exam"}:
                req.manual_evidence = False
        return rows

    monkeypatch.setattr(common, "build_checklist", checklist)
