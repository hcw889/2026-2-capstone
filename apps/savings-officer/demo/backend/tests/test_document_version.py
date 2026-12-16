"""IU-01: stale destructive actions cannot target a reused SQLite document ID."""
from datetime import datetime
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlmodel import select
from demo.backend import models
from demo.backend.api import common, documents
from demo.backend.tests.test_portal_uploads import client


def actor(client):
    response=client.post('/api/applications',json={'program_code':'double_savings'})
    assert response.status_code==200
    return response.json()['id']


def seed(aid, content=b'SYNTHETIC A'):
    path=common.STORAGE/'documents'/str(aid)/'resident_abstract'/uuid4().hex/'same-name.png'
    path.parent.mkdir(parents=True);path.write_bytes(content)
    with models.get_session() as session:
        row=models.Document(application_id=aid,slot_key='resident_abstract',file_format='png',
            file_path=str(path.relative_to(common.STORAGE.parent)),uploaded_at=datetime(2026,12,1),
            stage1_status='NEEDS_REVIEW')
        session.add(row);session.commit();session.refresh(row)
        return common.document_dict(row),path


def snapshot():
    with models.get_session() as session:
        rows=[row.model_dump(mode='json') for row in session.exec(select(models.Document)).all()]
    paths=[common.STORAGE,common.STORAGE.with_name(common.STORAGE.name+'.upload-journal')]
    files={str(p):sha256(p.read_bytes()).hexdigest() for root in paths if root.exists()
           for p in root.rglob('*') if p.is_file()}
    return rows,files


def headers(doc):
    return {'If-Match':'"'+doc['document_version']+'"'}


def test_missing_precondition_is_bounded_and_has_no_side_effects(client,monkeypatch):
    aid=actor(client);doc,path=seed(aid);before=snapshot()
    monkeypatch.setattr(documents.upload_journal,'begin_delete',lambda *a,**k:pytest.fail('journal before precondition'))
    response=client.delete(f'/api/applications/{aid}/documents/{doc["document_id"]}')
    assert response.status_code==428
    assert '다시' in response.json()['detail']
    assert str(path) not in response.text and snapshot()==before


def test_stale_reused_id_cannot_delete_or_open_unseen_replacement(client,monkeypatch):
    aid=actor(client);old,oldpath=seed(aid)
    endpoint=f'/api/applications/{aid}/documents/{old["document_id"]}'
    assert client.delete(endpoint,headers=headers(old)).status_code==200
    current,path=seed(aid,b'SYNTHETIC B')
    assert current['document_id']==old['document_id']
    assert current['file_name']==old['file_name']
    assert current['document_version']!=old['document_version']
    assert len(current['document_version'])==64
    assert oldpath.name not in current['document_version']
    assert client.get(old['file_url']).status_code==404
    assert client.get(current['file_url']).content==b'SYNTHETIC B'
    assert client.get(f'/api/files/{current["document_id"]}').content==b'SYNTHETIC B'
    before=snapshot()
    with monkeypatch.context() as patch:
        patch.setattr(documents.upload_journal,'begin_delete',lambda *a,**k:pytest.fail('stale action wrote journal'))
        for value in [headers(old)['If-Match'],'*','W/'+headers(current)['If-Match'],current['document_version']]:
            response=client.delete(endpoint,headers={'If-Match':value})
            assert response.status_code==412
            assert snapshot()==before
    assert client.delete(endpoint,headers=headers(current)).status_code==200
    assert not path.exists()


def test_version_checked_inside_active_write_transaction(client,monkeypatch):
    aid=actor(client);doc,_=seed(aid)
    from demo.backend.document_version import require_document_version
    checks=[]
    def checked(row,value):
        assert models._session_bind.get() is not None
        checks.append(row.id)
        return require_document_version(row,value)
    monkeypatch.setattr(documents,'require_document_version',checked)
    assert client.delete(f'/api/applications/{aid}/documents/{doc["document_id"]}',headers=headers(doc)).status_code==200
    assert checks==[doc['document_id']]


def test_owner_membership_and_submitted_rejections_precede_version(client):
    aid=actor(client);doc,_=seed(aid);other=actor(client)
    base=f'/api/applications/{aid}/documents/{doc["document_id"]}'
    assert client.delete(f'/api/applications/{other}/documents/{doc["document_id"]}').status_code==404
    with models.get_session() as session:
        row=session.get(models.Application,aid);row.status='submitted';session.add(row);session.commit()
    assert client.delete(base).status_code==409
    client.cookies.delete(f'savings_access_{aid}')
    assert client.delete(base,headers={'If-Match':'"wrong"'}).status_code==403


def test_checklist_and_list_share_versioned_original_identity(client):
    aid=actor(client);doc,_=seed(aid)
    assert 'document_version' in doc
    listing=client.get(f'/api/applications/{aid}/documents').json()[0]
    checklist=client.get(f'/api/applications/{aid}/required-documents').json()
    shown=next(row for row in checklist['items'] if row['slot_key']=='resident_abstract')['documents'][0]
    assert doc['document_version']==listing['document_version']==shown['document_version']
    assert doc['file_url']==listing['file_url']==shown['file_url']
    assert doc['file_url'].endswith('?version='+doc['document_version'])


def test_protocol_version_is_not_rewritten_by_personal_number_masking(client,monkeypatch):
    aid=actor(client)
    from demo.backend import document_version as versions
    token='1234567890123'+'a'*51
    monkeypatch.setattr(versions,'document_version',lambda row:token)
    doc,_=seed(aid)
    assert doc['document_version']==token
    assert doc['file_url'].endswith('?version='+token)
