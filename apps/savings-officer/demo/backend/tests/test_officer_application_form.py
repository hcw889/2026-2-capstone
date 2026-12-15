"""Synthetic officer detail: applicant form1 inputs grouped for review (bundle B2).

The officer detail shows every form1 field once, in the paper-form groups, with ISO dates and
explicit blanks. The projection never changes stored values and never reaches applicant responses.
"""
import copy

from demo.backend import models
from demo.backend.officer_form_view import FORM1_GROUPS, application_form_view
from demo.backend.tests.test_access_control import security  # noqa: F401  (pytest fixture)
from demo.backend.tests.test_officer_forms_access import officer_client, submitted

#: Every value is synthetic. Keys mirror the applicant Form1Value model.
SYNTHETIC_FORM1 = {
    "name": "가상신청", "birth": {"y": "1999", "m": "1", "d": "2"}, "gender": "여",
    "address": "전북특별자치도 군산시 가상로 1", "mobile": "010-0000-0000", "email": "synthetic@example.invalid",
    "ecName": "가상가족", "ecRelation": "부", "ecContact": "010-0000-0001",
    "transferIn": "2020-03-04", "householdType": "그 외 일반 가구", "householdSize": "10인 이상",
    "householdSizeCount": "12",
    "workType": "직장가입자", "employedAt": {"y": "2021", "m": "07", "d": "1"}, "workplaceRegion": "군산시",
    "workplaceName": "가상회사", "adminWorkForm": "", "workplaceAddress": "전북특별자치도 군산시 가상로 2",
    "workplaceContact": "063-000-0000",
    "bankName": "가상은행", "accountNo": "000-0000-0000-00", "accountHolder": "가상신청", "bankbookFileName": "",
    "savingPurpose": "주거자금", "priorJoined": "미참여", "priorName": "", "priorPeriod": " ", "priorAmount": None,
    "referralPaths": ["SNS", "", "현수막"],
}


def _rows(groups):
    return {row["key"]: row["value"] for group in groups for row in group["rows"]}


def test_every_form1_field_appears_once_in_paper_form_groups():
    groups = application_form_view(SYNTHETIC_FORM1)
    assert [group["label"] for group in groups] == ["신청인", "비상연락", "가구", "근로", "계좌", "기타"]
    keys = [row["key"] for group in groups for row in group["rows"]]
    assert len(keys) == len(set(keys))
    # householdSizeCount is shown inside 가구원 수, so it is the only model key without its own row.
    assert set(SYNTHETIC_FORM1) - set(keys) == {"householdSizeCount"}
    assert sum(len(fields) for _, _, fields in FORM1_GROUPS) == len(keys)


def test_dates_lists_counts_and_blanks_are_normalised_without_touching_input():
    original = copy.deepcopy(SYNTHETIC_FORM1)
    rows = _rows(application_form_view(SYNTHETIC_FORM1))
    assert SYNTHETIC_FORM1 == original
    assert rows["birth"] == "1999-01-02"
    assert rows["transferIn"] == "2020-03-04"
    assert rows["employedAt"] == "2021-07-01"
    assert rows["householdSize"] == "10인 이상 (12명)"
    assert rows["referralPaths"] == "SNS, 현수막"
    assert rows["accountNo"] == "000-0000-0000-00"
    assert rows["ecContact"] == "010-0000-0001"
    for blank in ("adminWorkForm", "bankbookFileName", "priorName", "priorPeriod", "priorAmount"):
        assert rows[blank] is None, blank


def test_incomplete_or_missing_input_never_raises():
    assert all(row["value"] is None for row in _rows_list(application_form_view(None)))
    rows = _rows(application_form_view({"birth": {"y": "1999", "m": "", "d": ""}, "transferIn": "미상",
                                        "referralPaths": [], "householdSize": "", "householdSizeCount": "3"}))
    assert rows["birth"] is None
    assert rows["transferIn"] == "미상"
    assert rows["referralPaths"] is None
    assert rows["householdSize"] is None


def _rows_list(groups):
    return [row for group in groups for row in group["rows"]]


def test_officer_detail_carries_inputs_and_applicant_responses_do_not(security):
    aid = submitted(security)
    with models.get_session() as session:
        row = session.get(models.Application, aid)
        row.form1_json = {**(row.form1_json or {}), **SYNTHETIC_FORM1}
        session.add(row)
        session.commit()
    officer = officer_client()
    response = officer.get(f"/api/officer/applications/{aid}")
    assert response.status_code == 200, response.text
    rows = _rows(response.json()["application_form"])
    assert rows["accountNo"] == SYNTHETIC_FORM1["accountNo"]
    assert rows["workplaceName"] == "가상회사"
    assert rows["birth"] == "1999-01-02"
    for path in (f"/api/applications/{aid}", f"/api/applications/{aid}/status"):
        applicant = security.get(path)
        assert applicant.status_code == 200, applicant.text
        assert "application_form" not in applicant.text
