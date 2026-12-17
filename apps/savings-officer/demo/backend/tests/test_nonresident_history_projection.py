"""Historical unverified evidence must not become current eligibility facts."""
from copy import deepcopy
import pytest
from demo.backend.rules.ocr_trust import project_score_uncertainty


@pytest.mark.parametrize('status,over',[('MET',False),('OVER_LIMIT',True)])
def test_historical_income_conclusion_is_unknown_in_current_response(status,over):
    score={'income_status':status,'income_percent':180 if over else 90,'income_over_limit':over,
           'total':88,'items':[{'key':'income','score':20,'basis':'원래 소득 판정','source_document_id':1}]}
    docs=[{'document_id':1,'slot_key':'nhis_payment','detected_doc_type':'건강보험료납부확인서',
           'ocr_confidence':.99,'ocr_fallback_reason':'PDF_TEXT_UNVERIFIED'}]
    original=deepcopy(score)
    projected=project_score_uncertainty(score,docs)
    assert projected['income_status']=='UNDETERMINED'
    assert projected['income_percent'] is None and projected['income_over_limit'] is None
    assert score==original and projected['total']==88


@pytest.mark.parametrize('key',['work','income'])
@pytest.mark.parametrize('marked',[False,True])
@pytest.mark.parametrize('old_ok',[False,True])
def test_existing_caution_marker_never_preserves_a_definite_eligibility_bool(key,marked,old_ok):
    from demo.backend.rules.ocr_trust import project_eligibility_uncertainty, project_historical_reasons
    kind='4대보험가입내역확인서' if key=='work' else '건강보험료납부확인서'
    docs=[{'document_id':7,'detected_doc_type':kind,'ocr_confidence':.99,'ocr_fallback_reason':'PDF_TEXT_UNVERIFIED'}]
    row={'key':key,'ok':old_ok,'basis':'과거 확정 문구','unverified_ocr_source':marked}
    result=project_eligibility_uncertainty([row],docs)
    assert result[0]['ok'] is None and result[0]['unverified_ocr_source']
    assert result[0]['stored_ok'] is old_ok and result[0]['stored_basis']=='과거 확정 문구'
    assert '과거 확정 문구' not in result[0]['basis']
    assert project_eligibility_uncertainty(result,docs)==result
    reasons=project_historical_reasons([{'code':'WORK_CONTINUITY_NOT_MET' if key=='work' else 'INCOME_OVER_THRESHOLD',
        'message':'확정 미충족'}],result)
    assert reasons[0]['code']==f'HISTORICAL_{key.upper()}_SOURCE_REVIEW'
    assert reasons[0]['origin']['message']=='확정 미충족'


@pytest.mark.parametrize('code',['HEALTH_INSURANCE_HOUSEHOLD_OVERLAP','HEALTH_INSURANCE_HOUSEHOLD_RECHECK'])
def test_outgoing_historical_household_reason_is_not_a_confirmed_link(code):
    from demo.backend.rules.ocr_trust import project_historical_reasons
    docs=[{'slot_key':'nhis_qualification','ocr_confidence':.99,'ocr_fallback_reason':'PDF_TEXT_UNVERIFIED'}]
    raw=[{'code':code,'message':'가구원 중복을 확인했습니다.'}]
    projected=project_historical_reasons(raw,[],docs)
    assert projected[0]['code']=='HISTORICAL_HOUSEHOLD_SOURCE_REVIEW'
    assert projected[0]['unverified_ocr_source'] and '재확인' in projected[0]['message']
    assert projected[0]['origin']==raw[0] and raw[0]['code']==code


@pytest.mark.parametrize('items',[[],[{'key':'age','score':10}]])
def test_partial_historical_score_cannot_keep_income_metadata_without_income_item(items):
    docs=[{'slot_key':'nhis_qualification','ocr_confidence':.99,'ocr_fallback_reason':'PDF_TEXT_UNVERIFIED'}]
    score={'income_status':'MET','income_percent':120,'income_over_limit':False,'items':items}
    result=project_score_uncertainty(score,docs)
    assert result['income_status']=='UNDETERMINED' and result['income_percent'] is None
    assert result['income_over_limit'] is None and result['stored_income']['income_status']=='MET'
    assert result['income_unverified'] and score['income_status']=='MET'


def test_pending_income_review_does_not_claim_a_previous_decision():
    from demo.backend.rules.ocr_trust import project_historical_reasons
    reason = {"code": "INCOME_UNDETERMINED", "message": "채점 보류"}
    [item] = project_historical_reasons([reason], [{"key": "income", "unverified_ocr_source": True}])
    assert "저장 이력" not in item["title"] and "원본" in item["message"]
    assert item["unverified_ocr_source"] and item["origin"] == reason
