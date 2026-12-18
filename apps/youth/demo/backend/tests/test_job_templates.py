"""취업패키지 서식 분리와 작성본 회귀 검사. 실제 서식 파일은 사용하지 않는다."""
from types import SimpleNamespace

import pymupdf
import pytest

from demo.backend.forms import coords
from demo.backend.forms.values import build_consent_form
from demo.fixtures.job_templates import install
from demo.form_numbers import JOB_FORM_ORDER


@pytest.mark.parametrize("pages", [2, 3, 4])
def test_wrong_page_count_or_layout_never_installs_partial_set(tmp_path, pages):
    source = tmp_path / "empty.pdf"
    with pymupdf.open() as doc:
        for _ in range(pages):
            doc.new_page()
        doc.save(source)
    with pytest.raises((ValueError, AssertionError)):
        install(source, tmp_path / "forms")
    assert not (tmp_path / "forms").exists()


def test_local_forms_never_mix_in_synthetic_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("YOUTH_JOB_TEMPLATE_DIR", str(tmp_path))
    coords.load.cache_clear()
    try:
        for key in JOB_FORM_ORDER:
            spec = coords.load(key)
            assert spec.template == tmp_path / f"{key}.pdf"
            assert not spec.available
        assert coords.load("서식1").template.parent == coords.FIXTURES / "templates"
    finally:
        coords.load.cache_clear()


def test_consent_prints_identity_name_with_draft_fallback():
    app = SimpleNamespace(submitted_at=None, form1_json={"name": "가상신청"}, identity_json={})
    assert build_consent_form("job_consent", app, []).texts["name"] == "가상신청"
    app.identity_json = {"name": "인증성명"}
    assert build_consent_form("job_consent", app, []).texts["name"] == "인증성명"
