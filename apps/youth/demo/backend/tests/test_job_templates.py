"""취업패키지 서식 분리와 작성본 회귀 검사. 실제 서식 파일은 사용하지 않는다."""
import json
from types import SimpleNamespace

import pymupdf
import pytest

from demo.backend.forms import coords
from demo.backend.forms.values import build_consent_form, build_job_application
from demo.fixtures.job_templates import install
from demo.form_numbers import JOB_FORM_ORDER


def test_suit_shares_only_selected_interview_rounds():
    app = SimpleNamespace(submitted_at=None, identity_json={}, form1_json={
        "job.interview.1.company": "면접기업", "job.interview.2.company": "해제된 기업",
        "job.suit.1.company": "이전 기업", "job.suit.2.company": "직접 입력",
    })
    fields = build_job_application(app, [
        SimpleNamespace(item_type="interview", count_index=1),
        SimpleNamespace(item_type="suit", count_index=1, linked_interview_index=1),
        SimpleNamespace(item_type="suit", count_index=2, linked_interview_index=2),
    ]).texts
    assert fields["job.suit.1.company"] == "면접기업"
    assert fields["job.suit.2.company"] == "직접 입력"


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


def test_default_template_path_uses_same_layout_expansion_as_local(tmp_path, monkeypatch):
    from demo.fixtures import job_templates

    monkeypatch.delenv("YOUTH_JOB_TEMPLATE_DIR", raising=False)
    monkeypatch.setattr(coords, "FIXTURES", tmp_path)
    templates = tmp_path / "templates"
    templates.mkdir()
    template = templates / "job_application.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((30, 40), "SYNTHETIC")
        doc.save(template)
    coords.load.cache_clear()
    try:
        placeholder = coords.load("job_application")
        assert placeholder.available
        coords.load.cache_clear()
        monkeypatch.setenv("YOUTH_JOB_TEMPLATE_DIR", str(templates))
        with pytest.raises(AssertionError):
            coords.load("job_application")
        monkeypatch.delenv("YOUTH_JOB_TEMPLATE_DIR")

        def expand(path, layout, **kwargs):
            assert path == template
            layout["fields"]["bankName"]["box"][2] += 10

        monkeypatch.setattr(job_templates, "expand_application_fields", expand)
        expanded = coords.load("job_application")
        assert expanded.fields["bankName"]["box"][2] == placeholder.fields["bankName"]["box"][2] + 10
    finally:
        coords.load.cache_clear()


@pytest.mark.parametrize("turn", [1, 2])
def test_exam_organizer_fills_same_column_as_cost(turn):
    fields = coords.load("job_application").fields
    organizer = fields[f"job.certificate.{turn}.organizer"]
    cost = fields[f"job.certificate.{turn}.cost"]
    assert organizer["box"][::2] == cost["box"][::2]
    assert organizer["x"] == cost["x"]


def test_location_uses_full_column_even_when_example_text_is_indented(tmp_path, monkeypatch):
    from demo.fixtures import job_templates

    template = tmp_path / "job_application.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(template)
    layout = json.loads((coords.COORDS_DIR / "job_application.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(job_templates, "_verify_page", lambda *_: None)
    monkeypatch.setattr(job_templates, "read_sheet", lambda *_: None)
    monkeypatch.setattr(job_templates, "_mask_text", lambda *_: [400, 100, 510, 115])
    job_templates.expand_application_fields(template, layout)
    for item in ("interview", "suit"):
        for turn in (1, 2):
            prefix = f"job.{item}.{turn}."
            location = layout["fields"][prefix + "location"]
            detail = layout["fields"][prefix + "detail"]
            assert location["box"][::2] == detail["box"][::2]
            assert location["x"] == detail["x"]
