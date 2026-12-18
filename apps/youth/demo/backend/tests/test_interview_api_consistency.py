"""Actual upload/SQLite/officer projection/submission reuse for missing dates."""
from sqlmodel import select
from demo.backend import models
from demo.backend.tests.ocr_slot_support import ocr_evidence  # noqa: F401
from demo.backend.tests.test_portal_uploads import client
from demo.backend.tests.test_interview_required_evidence import pdf
from demo.backend.tests.run_p5_scenarios import create_job_application,S10_SELECTION,S10_UPLOADS
from demo.backend.tests.test_portal_uploads import assert_upload_status


def test_missing_interview_date_api_db_officer_and_whole_review(ocr_evidence,client,tmp_path,monkeypatch):
    from demo.backend.api import common,forms
    monkeypatch.setattr(forms,'STORAGE',common.STORAGE)
    aid=create_job_application(client,selections=S10_SELECTION,uploads=S10_UPLOADS)
    path=pdf(tmp_path/'synthetic.pdf',['면접확인서','성명 김청년','생년월일 1999-04-10','회사명 온잇합성','발급일자 2026-11-22'])
    upload=client.post(f'/api/applications/{aid}/documents',data={'slot_key':'interview_1_confirmation'},files={'file':('synthetic.pdf',path.read_bytes(),'application/pdf')})
    assert upload.status_code==200,upload.text
    assert_upload_status(upload.json(),'NEEDS_REVIEW')
    did=upload.json()['document_id']
    with models.get_session() as s:
        row=s.get(models.Document,did)
        assert row.stage1_status=='NEEDS_REVIEW' and row.findings_json
        assert '면접일' not in row.ocr_json['fields']
    assert client.get(f'/api/files/{did}').content==path.read_bytes()
    assert client.get(f'/api/applications/{aid}/final-check').json()['can_submit']
    submitted=client.post(f'/api/applications/{aid}/submit')
    assert submitted.status_code==200,submitted.text
    detail=client.get(f'/api/officer/applications/{aid}')
    assert detail.status_code==200
    assert 'NEEDS_REVIEW' in detail.text and '면접일' in detail.text
    with models.get_session() as s:
        review=s.exec(select(models.Review).where(models.Review.application_id==aid)).one()
        assert review.stage1_status=='NEEDS_REVIEW' and review.final_status!='PASS'
        assert any(r['code']=='LOW_OCR_CONFIDENCE' for r in review.review_payload_json['reasons'])



def test_low_auxiliary_birth_cannot_erase_certain_issue_failure_in_upload_and_db(ocr_evidence,client,tmp_path,monkeypatch):
    from dataclasses import replace
    from datetime import date
    import json
    from demo.backend.api import documents,common
    from demo.backend.ocr.localocr import _from_job_doc
    from engine_v2.tests.test_interview_confirmation import page,wd
    from engine_v2.extractors.interview_confirmation import extract
    aid=create_job_application(client,selections=S10_SELECTION,uploads=S10_UPLOADS)
    words=[wd(10,10,'면접확인서',40),wd(10,20,'성명 김청년',40),
           wd(10,30,'생년월일 1999-04-10',40),wd(10,40,'회사명 온잇합성',40),
           wd(10,50,'면접일 2024-12-01',40),wd(10,60,'발급일자 2025-01-01',40)]
    words[2]=replace(words[2],confidence=.1)
    pages=[page(words)];reading=_from_job_doc(extract(pages),pages)
    monkeypatch.setattr(documents,'read_document',lambda *args:reading)
    path=pdf(tmp_path/'controlled.pdf',['SYNTHETIC controlled-recognition upload'])
    response=client.post(f'/api/applications/{aid}/documents',data={'slot_key':'interview_1_confirmation'},files={'file':('controlled.pdf',path.read_bytes(),'application/pdf')})
    assert response.status_code==200
    assert_upload_status(response.json(),'FAIL')
    with models.get_session() as session:
        row=session.get(models.Document,response.json()['document_id'])
        assert row.stage1_status=='FAIL' and row.ocr_json['confidence']==.1
        assert json.loads(row.ocr_json['fields']['판정날짜신뢰도'])['발급일']['confidence']>=.85
        assert 'DOCUMENT_ISSUED_TOO_EARLY' in {f['code'] for f in row.findings_json}
        from demo.backend.engine_adapter import to_engine_documents,engine_check_single_document
        from demo.backend.tests.test_document_date_parity import requirement
        from demo.backend.rules.doc_check import to_engine_spec
        converted=to_engine_documents([common.document_fact(row)],[requirement()])[0]
        assert converted.ocr_confidence==.1 and converted.date_confidence>=.85
        assert 'DOCUMENT_ISSUED_TOO_EARLY' in {f.code.value for f in engine_check_single_document(converted,to_engine_spec(requirement()))}
    readiness=client.get(f'/api/applications/{aid}/final-check').json()
    assert not readiness['can_submit']
    assert client.post(f'/api/applications/{aid}/submit').status_code==400
