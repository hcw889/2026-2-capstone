"""Actual upload/SQLite safety contract with the production D10-b default on."""
from copy import deepcopy
import pymupdf
from demo.backend import models
from demo.backend.tests.ocr_slot_support import ocr_evidence  # noqa: F401
from demo.backend.api.common import document_fact
from demo.backend.api.officer import _document_view
from demo.backend.engine_adapter import to_engine_documents
from demo.backend.tests.test_portal_uploads import client


def test_real_upload_db_and_reuse_never_confirm_hidden_pdf(ocr_evidence,client,tmp_path):
    from demo.backend.tests.test_nonresident_text_pdf import pdf
    aid=client.post('/api/applications',json={'program_code':'job_package'}).json()['id']
    response=client.post(f'/api/applications/{aid}/subsidy-items',json={'items':[{'item_type':'certificate','count':1}]})
    assert response.status_code==200,response.text
    slot='certificate_1_exam'
    path=pdf(tmp_path/'FAKE-hidden.pdf',hidden=True)
    response=client.post(f'/api/applications/{aid}/documents',data={'slot_key':slot},
        files={'file':(path.name,path.read_bytes(),'application/pdf')})
    assert response.status_code==200,response.text
    did=response.json()['document_id']
    with models.get_session() as s:
        row=s.get(models.Document,did)
        original=deepcopy(row.ocr_json)
        assert row.stage1_status=='NEEDS_REVIEW'
        assert 'PDF_TEXT_UNVERIFIED' in row.ocr_json['fallback_reason']
        assert row.ocr_json['fields']
        assert 'PDF_TEXT_UNVERIFIED' in _document_view(row,{})['ocr_fallback_reason']
        assert to_engine_documents([document_fact(row)])[0].required_evidence_review
        assert row.ocr_json==original
    assert client.get(f'/api/files/{did}').content==path.read_bytes()
