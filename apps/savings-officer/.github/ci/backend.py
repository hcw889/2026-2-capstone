"""Run repository-owned critical synthetic tests; never silently skip CAS."""
from pathlib import Path
import os, subprocess, sys
root = Path.cwd()
shared = ["generated_state_sequences", "db_write_failures", "db_write_transactions", "submitted_document_immutability", "applicant_telemetry_privacy", "resident_number_privacy", "common_ocr_parity", "ocr_resource_guard", "ocr_gate", "image_quality_page_box", "ocr_png_encoding", "unreadable_reason_privacy", "ocr_isolation", "upload_journal", "storage_path_exposure", "application_write_order", "upload_replacement_ids", "file_owner_recheck", "text_abstract_completeness", "text_shown_consistency", "rotated_text_abstract", "fixture_ocr_isolation", "resident_scan_guard", "resident_auto_pass_hold", "mixed_pdf_read_boundary", "resident_history_incomplete", "p2_resident_uploads", "resident_history_continuation", "job_issue_provenance", "unverified_ocr_consumers"]
shared += ["pdf_render_match", "document_version", "nonresident_text_pdf", "nonresident_text_pdf_api", "nonresident_history_projection", "job_evidence_trust", "manual_evidence_review", "address_history_certainty"]
shared += ["accepted_types_final_review", "quality_assessment_parity"]
shared += ["applicant_cancel"]
names = shared + (['security_access', 'generic_access', 'generic_officer', 'generic_submitted_documents', 'auto_upload_policy', 'ocr_gate_bypass'] if (root / 'demo/backend/api/generic_officer.py').exists() else ['review_status_priority', 'access_control', 'officer_forms_access', 'officer_application_form', 'officer_supplement_request', 'message_supplement', 'officer_field_correction', 'officer_sheet_export', 'officer_arrears', 'auto_upload_rejection', 'applicant_submission_policy', 'issue_date_source', 'issue_date_never_optional'])
names += ['service_audit_summary', 'review_cause_quality', 'officer_reason_projection']
revision = root / 'demo/backend/tests/test_review_revision.py'
if os.environ.get('REQUIRE_CAS') == 'true' and not revision.is_file():
    raise SystemExit('CAS PR source is missing required regression tests')
if revision.is_file():
    contract = root / 'demo/backend/tests/test_review_bulk_revision_contract.py'
    if not contract.is_file(): raise SystemExit('CAS source lacks bulk 422 contract correction')
    names += ['review_revision', 'review_bulk_revision_contract']
    if not (root / 'demo/backend/tests/test_review_write_guard.py').is_file(): raise SystemExit('CAS source lacks mixed-writer SQLite guard tests')
    names += ['review_write_guard', 'integrity_closure']
paths = [f'demo/backend/tests/test_{name}.py' for name in names]
paths += ['engine_v2/tests/test_make_job_docs.py', 'engine_v2/tests/test_resident_issue_label.py',
          'engine_v2/tests/test_nhis_qualification.py']
if not (root / 'demo/backend/api/generic_officer.py').exists():
    paths += ['demo/backend/tests/test_masked_print.py', 'engine_v2/tests/test_insurance_4.py']
    paths += ['demo/backend/tests/test_intake.py', 'demo/backend/tests/test_intake_resubmission.py', 'demo/backend/tests/test_identity_resume.py']
    paths += ['engine_v2/tests/test_classify_recovery_diag.py::test_consent_stage_reproduces_production_and_flags_print_differences']
for path in paths:
    if not (root / path.split("::", 1)[0]).is_file(): raise SystemExit(f'Required test missing: {path}')
if revision.is_file(): paths += [str(Path(__file__).resolve().with_name('test_bulk_contract.py'))]
print('VERIFIED_SOURCE_TREE=' + subprocess.check_output(['git', 'write-tree'], text=True).strip(), flush=True)
raise SystemExit(subprocess.call([sys.executable, '-B', '-m', 'pytest', '-q', *paths, '--basetemp=' + os.environ['CI_SYNTHETIC_ROOT'] + '/pytest']))
