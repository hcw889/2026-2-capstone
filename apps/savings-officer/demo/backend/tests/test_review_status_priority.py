"""Clearly fictitious stored applications preserve every independent failure."""
from datetime import datetime, timedelta
import json

import pytest
from sqlmodel import select

from demo.backend import models
from demo.backend.api.review import _link_overlapping_households, _run_review
from demo.backend.rules.doc_types import DocType
from demo.backend.rules.programs import DOUBLE_SAVINGS, PROGRAMS
from demo.backend.tests.test_income_review import isolated_db, make_application
from demo.backend.tests.test_portal_uploads import client
from demo.backend.tests.security_support import authenticate_officer


ACTIONS = {"PASS": "자동 승인", "FAIL": "반려/보완요청 안내", "NEEDS_REVIEW": "담당자 재검토 필요"}


def assert_status(review, final, stage2):
    assert review.final_status == review.review_payload_json["final_status"] == final
    assert review.stage2_status == stage2
    assert review.review_payload_json["recommended_action"] == ACTIONS[final]


def alter_document(app, doc_type, change):
    with models.get_session() as session:
        document = session.exec(select(models.Document).where(
            models.Document.application_id == app.id, models.Document.doc_type == str(doc_type))).one()
        change(document)
        session.add(document)
        session.commit()


@pytest.mark.parametrize("case,final,stage1,stage2,expected_codes", [
    ("age-and-income", "FAIL", "PASS", "FAIL", {"AGE_OUT_OF_RANGE", "INCOME_UNDETERMINED"}),
    ("region-and-household", "FAIL", "PASS", "FAIL",
     {"NOT_TARGET_REGION", "HEALTH_INSURANCE_HOUSEHOLD_SIZE_UNCONFIRMED", "INCOME_UNDETERMINED"}),
    ("document-and-income", "FAIL", "FAIL", "NEEDS_REVIEW", {"MISSING_REQUIRED_DOC", "INCOME_UNDETERMINED"}),
    ("income-only", "NEEDS_REVIEW", "PASS", "NEEDS_REVIEW", {"INCOME_UNDETERMINED"}),
    ("age-only", "FAIL", "PASS", "FAIL", {"AGE_OUT_OF_RANGE"}),
    ("all-pass", "PASS", "PASS", "PASS", set()),
])
def test_real_pipeline_merges_independent_results_and_keeps_reasons(
        isolated_db, case, final, stage1, stage2, expected_codes):
    app = make_application(premium=0, payment_problem={
        "age-and-income": "missing-month", "region-and-household": "no-household",
        "document-and-income": "missing-month", "income-only": "missing-month",
    }.get(case))
    if case in {"age-and-income", "age-only"}:
        birth = (PROGRAMS[DOUBLE_SAVINGS].birth_range[0] - timedelta(days=1)).isoformat()
        app.form1_json = {**app.form1_json, "birth": birth}
        app.identity_json = {**app.identity_json, "birth": birth}
    if case == "region-and-household":
        app.form1_json = {**app.form1_json, "address": "서울특별시 가상구 시험로 0"}
    if case == "document-and-income":
        with models.get_session() as session:
            required = session.exec(select(models.Document).where(
                models.Document.application_id == app.id,
                models.Document.doc_type == str(DocType.RESIDENT_ABSTRACT))).one()
            session.delete(required)
            session.commit()
    review = _run_review(app)
    assert_status(review, final, stage2)
    assert review.stage1_status == stage1
    codes = {row["code"] for row in review.review_payload_json["reasons"]}
    assert expected_codes <= codes
    if case == "all-pass":
        assert not codes
    if case == "document-and-income":
        assert all(row["stage"] == "stage1_document" for row in review.review_payload_json["reasons"]
                   if row["code"] == "MISSING_REQUIRED_DOC")


def store_submitted(app, review, number):
    app.application_no = number
    app.status = models.STATUS_SUBMITTED
    with models.get_session() as session:
        session.add(app)
        session.add(review)
        session.commit()
        session.refresh(review)
        session.refresh(app)


def assert_officer_views(client, application_id, final, stage2):
    listing = client.get("/api/officer/applications", params={"role": "province"})
    assert listing.status_code == 200
    row = next(row for row in listing.json()["rows"] if row["application_id"] == application_id)
    detail = client.get(f"/api/officer/applications/{application_id}", params={"role": "province"})
    assert detail.status_code == 200
    ai = detail.json()["ai"]
    assert row["ai_status"] == ai["final_status"] == final
    assert ai["stage2_status"] == stage2
    assert ai["recommended_action"] == ACTIONS[final]
    return detail.json()


@pytest.mark.parametrize("previous_failure", ["none", "stage1", "stage2"])
@pytest.mark.parametrize("current_failure", [False, True])
def test_overlap_preserves_existing_review_and_warns_officer(
        client, monkeypatch, previous_failure, current_failure):
    authenticate_officer(client, monkeypatch)
    previous = make_application(premium=0)
    old_review = _run_review(previous)
    if previous_failure != "none":
        old_review.final_status = "FAIL"
        old_review.stage1_status = "FAIL" if previous_failure == "stage1" else "PASS"
        old_review.stage2_status = "FAIL" if previous_failure == "stage2" else "PASS"
        old_review.review_payload_json = {"final_status": "FAIL", "recommended_action": ACTIONS["FAIL"],
                                         "reasons": [{"code": "FAKE_EXISTING_FAILURE", "message": "가상 확정 실패"}]}
    old_review.officer_role = "province"
    old_review.officer_decision = "reject" if previous_failure != "none" else "approve"
    old_review.officer_memo = "가상 담당자 메모"
    old_review.decided_at = datetime(2026, 6, 1)
    store_submitted(previous, old_review, "FAKE-PREVIOUS-000")
    current = make_application(premium=0, payment_problem="missing-month")
    if current_failure:
        current.form1_json = {**current.form1_json, "address": "서울특별시 가상구 시험로 0"}
    members = [{"성명": "가상공통가구원", "생년월일": "2001-01-01"}]

    def put_members(document):
        raw = document.ocr_json
        document.ocr_json = {**raw, "fields": {**raw["fields"], "가구원목록": json.dumps(members)}}

    for application in (previous, current):
        alter_document(application, DocType.NHIS_QUALIFICATION, put_members)
    current_review = _run_review(current)
    before = old_review.model_dump()
    _link_overlapping_households(current, current_review)
    # Repeat discovery to check that reason/link deduplication keeps every other reason.
    _link_overlapping_households(current, current_review)
    current_status = "FAIL" if current_failure else "NEEDS_REVIEW"
    assert_status(current_review, current_status, current_status)
    store_submitted(current, current_review, "FAKE-CURRENT-000")
    with models.get_session() as session:
        saved = session.get(models.Review, old_review.id)
        assert saved.model_dump() == before
        assert session.get(models.Application, previous.id).status == models.STATUS_SUBMITTED
        payload = current_review.review_payload_json
        assert len(payload["related_applications"]) == len(payload["household_overlap_details"]) == 1
        assert [r["code"] for r in payload["reasons"]].count("HEALTH_INSURANCE_HOUSEHOLD_OVERLAP") == 1
        assert "INCOME_UNDETERMINED" in {r["code"] for r in payload["reasons"]}
    previous_status = "PASS" if previous_failure == "none" else "FAIL"
    detail = assert_officer_views(client, previous.id, previous_status, old_review.stage2_status)
    assert any(r["code"] == "HEALTH_INSURANCE_HOUSEHOLD_RECHECK" for r in detail["ai"]["reasons"])
    assert_officer_views(client, current.id, current_status, current_status)


@pytest.mark.parametrize("problem,expected", [(None, "PASS"), ("missing-month", "NEEDS_REVIEW")])
def test_new_review_list_detail_and_payload_agree(client, monkeypatch, problem, expected):
    authenticate_officer(client, monkeypatch)
    app = make_application(premium=0, payment_problem=problem)
    review = _run_review(app)
    assert_status(review, expected, expected)
    store_submitted(app, review, "FAKE-VIEWS-000")
    assert_officer_views(client, app.id, expected, expected)


@pytest.mark.parametrize("address,status,code,region", [
    ("전북특별자치도 완산구 가상로 1", "NEEDS_REVIEW", "REGION_UNCONFIRMED", ""),
    ("전북", "NEEDS_REVIEW", "REGION_UNCONFIRMED", ""),
    ("가상주소 전주로 12", "NEEDS_REVIEW", "REGION_UNCONFIRMED", ""),
    ("서울특별시 가상구 전주로 12", "FAIL", "NOT_TARGET_REGION", ""),
    ("전북특별자치도 전주시 가상로 1", "PASS", None, "전주시"),
    ("전라북도전주시완산구 가상로 1", "PASS", None, "전주시"),
])
def test_residence_is_not_inferred_from_road_name(isolated_db, address, status, code, region):
    from demo.backend.rules.facts import extract_region
    app = make_application(premium=0)
    app.form1_json = {**app.form1_json, "address": address}
    assert extract_region(address, PROGRAMS[DOUBLE_SAVINGS].target_regions) == region
    review = _run_review(app)
    assert_status(review, status, status)
    assert {r["code"] for r in review.review_payload_json["reasons"]} == ({code} if code else set())


def test_unconfirmed_residence_stays_neutral_in_officer_views(client, monkeypatch):
    from demo.backend.officer_summary import summary_payload
    authenticate_officer(client, monkeypatch)
    app = make_application(premium=0)
    app.form1_json = {**app.form1_json, "address": "전북특별자치도 덕진구 가상로 1"}
    review = _run_review(app)
    store_submitted(app, review, "FAKE-REGION-000")
    detail = assert_officer_views(client, app.id, "NEEDS_REVIEW", "NEEDS_REVIEW")
    assert next(row for row in detail["eligibility"] if row["key"] == "residence")["ok"] is None
    summary = summary_payload(detail)
    codes = {item["code"] for item in summary["evidence_codes"]}
    assert "REGION_UNCONFIRMED" in codes and "ELIGIBILITY_RESIDENCE" not in codes


def test_region_conflict_never_overrides_independent_failure(isolated_db):
    app = make_application(premium=0)
    def outside(document):
        raw = document.ocr_json
        document.ocr_json = {**raw, "fields": {**raw["fields"], "현주소시도": "서울"}}
    alter_document(app, DocType.RESIDENT_ABSTRACT, outside)
    assert_status(_run_review(app), "NEEDS_REVIEW", "NEEDS_REVIEW")
    birth = (PROGRAMS[DOUBLE_SAVINGS].birth_range[0] - timedelta(days=1)).isoformat()
    app.form1_json = {**app.form1_json, "birth": birth}
    app.identity_json = {**app.identity_json, "birth": birth}
    assert_status(_run_review(app), "FAIL", "FAIL")


def test_decomposed_and_invisible_characters_in_address():
    import unicodedata
    from demo.backend.rules.facts import extract_region
    addr = unicodedata.normalize("NFD", "전북특별자치도 전\u200b주시 덕진구 가상로")
    assert extract_region(addr, PROGRAMS[DOUBLE_SAVINGS].target_regions) == "전주시"


@pytest.mark.parametrize("field", ["transferIn", "employedAt"])
def test_prebirth_period_rejected_even_if_draft_predates_validation(client, field):
    from demo.backend.api.review import _blockers
    from demo.backend.tests.security_support import claim_synthetic_application

    app = make_application(premium=0)
    claim_synthetic_application(client, app.id)
    form = {**app.form1_json, field: {"y": "1998", "m": "12", "d": "31"}}
    assert client.patch(f"/api/applications/{app.id}", json={"form1": form}).status_code == 400
    app.form1_json = form
    assert any(i["target"] == field and "생년월일" in i["message"] for i in _blockers(app))


@pytest.mark.parametrize("start,code", [
    ("2020-01-01", None), ("2020-03-01", None),
    ("2025-09-01", "EMPLOYMENT_BAND_MISMATCH"), ("2026-03-04", "EMPLOYMENT_PERIOD_UNCONFIRMED"),
])
def test_verified_work_and_claimed_period_are_independent(isolated_db, start, code):
    from demo.backend.api.officer import Entry, _rank_by_region
    app = make_application(premium=0)
    app.form1_json = {**app.form1_json, "employedAt": start}
    review = _run_review(app)
    assert review.review_payload_json["work_continuity"]["status"] == "MET"
    assert {row["code"] for row in review.review_payload_json["reasons"]} == ({code} if code else set())
    entry = Entry(app, review)
    assert _rank_by_region([entry]) == ({} if code else {app.id: 1})
    assert review.final_status == ("NEEDS_REVIEW" if code else "PASS")
    if code == "EMPLOYMENT_PERIOD_UNCONFIRMED":
        assert review.tiebreak_json[3] == 0


@pytest.mark.parametrize("city,moved,code", [
    ("전주시", "2020-01-01", None), ("익산시", "2020-01-01", "REGION_UNCONFIRMED"),
    ("전주시", "2026-03-04", "RESIDENCE_PERIOD_UNCONFIRMED"),
])
def test_verified_municipality_and_continuous_residence(isolated_db, city, moved, code):
    from demo.backend.api.officer import Entry, _eligibility
    app = make_application(premium=0)
    app.form1_json = {**app.form1_json, "address": "전북전주시 가상동 0"}

    def update(d):
        d.ocr_json = {**d.ocr_json, "fields": {**d.ocr_json["fields"], "현주소시도": "전북",
                                               "현주소시군": city, "전입일": moved}}

    alter_document(app, DocType.RESIDENT_ABSTRACT, update)
    review = _run_review(app)
    entry = Entry(app, review)
    assert {r["code"] for r in review.review_payload_json["reasons"]} == ({code} if code else set())
    assert review.final_status == ("NEEDS_REVIEW" if code else "PASS")
    assert entry.rankable is (not code)
    assert entry.region == ("" if code == "REGION_UNCONFIRMED" else "전주시")
    assert _eligibility(entry, {})[0]["ok"] is (None if code else True)


@pytest.mark.parametrize("shared", [True, False])
def test_unassigned_qualification_cannot_create_or_hide_household_overlap(isolated_db, shared):
    def members(name):
        return json.dumps([{"성명": name, "생년월일": "1999-01-01"}])

    def update(d):
        d.ocr_json = {**d.ocr_json, "fields": {**d.ocr_json["fields"], "가구원목록": members("가상하나")}}

    previous = make_application(premium=0)
    alter_document(previous, DocType.NHIS_QUALIFICATION, update)
    store_submitted(previous, _run_review(previous), "FAKE-PREVIOUS")
    app = make_application(premium=0)
    with models.get_session() as session:
        original = session.exec(select(models.Document).where(
            models.Document.application_id == app.id, models.Document.slot_key == "nhis_qualification")).one()
        # Retain the older record as an unassigned page and insert the assigned form second.
        current = models.Document(**original.model_dump(exclude={"id"}))
        original.slot_key = models.UNASSIGNED_SLOT
        original.ocr_json = {**original.ocr_json, "fields": {**original.ocr_json["fields"],
            "가구원목록": members("가상다른" if shared else "가상하나")}}
        current.ocr_json = {**current.ocr_json, "fields": {**current.ocr_json["fields"],
            "가구원목록": members("가상하나" if shared else "가상다른")}}
        session.add(original)
        session.flush()
        session.add(current)
        session.commit()
    review = _run_review(app)
    _link_overlapping_households(app, review)
    codes = {row["code"] for row in review.review_payload_json["reasons"]}
    assert ("HEALTH_INSURANCE_HOUSEHOLD_OVERLAP" in codes) is shared
    assert review.final_status == ("NEEDS_REVIEW" if shared else "PASS")


@pytest.mark.parametrize("addr,expected", [
    ("전북, 전주시 가상동 1", "전주시"),
    ("전북특별자치도전주시가상동 1", "전주시"),
    ("전북특별자치도전주시민로 1", ""),
    ("전북전주시민로 1", ""),
])
def test_municipality_needs_an_address_boundary(addr, expected):
    from demo.backend.rules.facts import extract_region
    assert extract_region(addr, PROGRAMS[DOUBLE_SAVINGS].target_regions) == expected


def test_only_complete_provisional_score_can_be_confirmed(isolated_db):
    from demo.backend.api.officer import Entry, DECISION_APPROVE
    app = make_application(premium=0)
    for start, rankable in [("2025-09-01", True), ("2026-03-04", False)]:
        app.form1_json = {**app.form1_json, "employedAt": start}
        review = _run_review(app)
        entry = Entry(app, review)
        assert not entry.rankable
        review.officer_decision = DECISION_APPROVE
        assert entry.rankable is rankable


@pytest.mark.parametrize("confidence", [1.0001, 1.5, 95])
def test_out_of_range_ocr_never_establishes_income(isolated_db, confidence):
    app = make_application(premium=500000)

    def corrupt(d):
        d.ocr_json = {**d.ocr_json, "confidence": confidence}

    alter_document(app, DocType.NHIS_PAYMENT, corrupt)
    review = _run_review(app)
    assert review.score_json["income_status"] == "UNDETERMINED"
    assert review.final_status == "NEEDS_REVIEW"


@pytest.mark.parametrize("identity,title", [
    ({"name": "가상 신청", "birth": "1999-01-01", "phone": "FAKE-OTHER"}, "본인 중복 신청 가능성"),
    ({"name": "가상신청", "birth": "1999-01-02"}, "다른 신청자와 건강보험 가구원 겹침"),
    ({"name": "가상타인", "birth": "1999-01-01"}, "다른 신청자와 건강보험 가구원 겹침"),
    ({"name": "가상신청", "birth": "invalid"}, "가구원 겹침 · 신청자 대조 필요"),
    ({"name": " ", "birth": "1999-01-01"}, "가구원 겹침 · 신청자 대조 필요"),
    (None, "가구원 겹침 · 신청자 대조 필요"),
])
def test_household_guidance_uses_verified_applicants_in_both_directions(client, monkeypatch, identity, title):
    from demo.backend.api.review import _append_household_link
    from demo.backend.officer_summary import summary_payload, rule_summary

    authenticate_officer(client, monkeypatch)
    previous = make_application(premium=0)
    old = _run_review(previous)
    # The two manually entered forms stay identical, even if verified identities differ.
    previous.identity_json = identity
    store_submitted(previous, old, "FAKE-EARLIER")
    current = make_application(premium=0)
    review = _run_review(current)
    _append_household_link(review, previous, [{"성명": "가상공통", "생년월일": "2000-02-03"}])
    store_submitted(current, review, "FAKE-LATER")
    for app, saved, other, code in (
        (current, review, previous, "HEALTH_INSURANCE_HOUSEHOLD_OVERLAP"),
        (previous, old, current, "HEALTH_INSURANCE_HOUSEHOLD_RECHECK"),
    ):
        detail = assert_officer_views(client, app.id, saved.final_status, saved.stage2_status)
        row, = [r for r in detail["ai"]["reasons"] if r["code"] == code]
        assert row["title"] == title
        assert other.application_no in row["message"]
        assert "가상타인" not in row["message"] and "1999-01-02" not in row["message"]
        if app.id == current.id:
            stored = detail["ai"]["stored_reasons"][0]
            assert stored["message"] == row["origin"]["message"] != row["message"]
        else:
            assert "기존 결정" in row["message"] and not detail["ai"]["stored_reasons"]
        payload = summary_payload(detail)
        evidence = next(e for e in payload["evidence_codes"] if e["code"] == code)
        assert evidence["label"] == title
        summary = rule_summary(payload)
        assert title in summary["headline"]
        assert "때문에 적합" not in summary["status_explanation"]
        text = json.dumps(payload, ensure_ascii=False)
        assert all(s not in text for s in ("FAKE-EARLIER", "FAKE-LATER", "가상타인", "가상공통", "2000-02-03"))
        with models.get_session() as session:
            assert session.get(models.Review, saved.id).model_dump() == saved.model_dump()


def test_mixed_household_summary_does_not_generalize_the_first_match():
    from demo.backend.officer_summary import summary_payload, rule_summary

    code = "HEALTH_INSURANCE_HOUSEHOLD_OVERLAP"
    titles = ["본인 중복 신청 가능성", "다른 신청자와 건강보험 가구원 겹침"]
    rows = [{"code": code, "title": title, "message": "FAKE-SECRET"} for title in [titles[0]] * 31 + titles[1:]]
    detail = {"ai": {"final_status": "NEEDS_REVIEW", "reasons": rows},
              "documents": [{"slot_key": "nhis_qualification", "ocr_confidence": .99}]}
    payload = summary_payload(detail)
    assert len(payload["ai"]["reasons"]) == 1 and len(rows) == 32
    point, = rule_summary(payload)["check_points"]
    assert point["title"] == "연관 신청별 가구원 대조 필요"
    assert all(title in point["detail"] for title in titles)
    assert "FAKE-SECRET" not in json.dumps(payload)


@pytest.mark.parametrize("count,transfer,expected", [
    ("1인", {"y": "2020", "m": "1", "d": "1"}, set()),
    ("2인", "2020-01-01", {"APPLICATION_HOUSEHOLD_SIZE_DIFFERS"}),
    ("1인", {"y": "2020", "m": "1", "d": "2"}, {"APPLICATION_TRANSFER_IN_DIFFERS"}),
    ("3인", "2025-01-01", {"APPLICATION_HOUSEHOLD_SIZE_DIFFERS", "APPLICATION_TRANSFER_IN_DIFFERS"}),
])
def test_savings_form_discrepancies_keep_document_scores_and_reach_officer(
        client, monkeypatch, count, transfer, expected):
    from demo.backend.officer_summary import rule_summary, summary_payload

    authenticate_officer(client, monkeypatch)
    app = make_application(premium=0)
    baseline = _run_review(app)
    app.form1_json = {**app.form1_json, "householdSize": count, "transferIn": transfer}
    review = _run_review(app)
    status = "NEEDS_REVIEW" if expected else "PASS"
    assert_status(review, status, status)
    assert review.stage1_status == "PASS"
    assert review.supplement_deadline is None
    assert review.total_score == baseline.total_score
    assert review.tiebreak_json == baseline.tiebreak_json
    reasons = review.review_payload_json["reasons"]
    assert {r["code"] for r in reasons} == expected
    assert all(r["severity"] == "NEEDS_REVIEW" and r["stage"] == "stage2_eligibility" for r in reasons)
    store_submitted(app, review, "FAKE-DIFFERENCE-000")
    detail = assert_officer_views(client, app.id, status, status)
    payload = summary_payload(detail, app.form1_json, app.identity_json)
    evidence = {e["code"]: e["kind"] for e in payload["evidence_codes"]}
    assert all(evidence[code] == "rule" for code in expected)
    assert "OBS_TRANSFER_IN_DIFFERS" not in evidence
    points = rule_summary(payload)["check_points"]
    assert {code for point in points for code in point["codes"]} == expected


def test_form_discrepancies_do_not_waive_an_independent_failure(isolated_db):
    app = make_application(premium=0)
    birth = (PROGRAMS[DOUBLE_SAVINGS].birth_range[0] - timedelta(days=1)).isoformat()
    app.form1_json = {**app.form1_json, "birth": birth, "householdSize": "2인", "transferIn": "2021-01-01"}
    app.identity_json = {**app.identity_json, "birth": birth}
    review = _run_review(app)
    assert_status(review, "FAIL", "FAIL")
    assert {"AGE_OUT_OF_RANGE", "APPLICATION_HOUSEHOLD_SIZE_DIFFERS", "APPLICATION_TRANSFER_IN_DIFFERS"} <= {
        row["code"] for row in review.review_payload_json["reasons"]}


def test_unverified_values_do_not_create_confirmed_discrepancies(isolated_db):
    app = make_application(premium=0, payment_problem="no-household")
    app.form1_json = {**app.form1_json, "householdSize": "2인", "transferIn": "2021-01-01"}
    alter_document(app, DocType.RESIDENT_ABSTRACT, lambda d: setattr(d, "stage1_status", "NEEDS_REVIEW"))
    review = _run_review(app)
    assert_status(review, "NEEDS_REVIEW", "NEEDS_REVIEW")
    assert not {"APPLICATION_HOUSEHOLD_SIZE_DIFFERS", "APPLICATION_TRANSFER_IN_DIFFERS"} & {
        row["code"] for row in review.review_payload_json["reasons"]}


def test_job_package_form_values_do_not_trigger_savings_review(isolated_db):
    from demo.backend.rules.programs import JOB_PACKAGE

    app = make_application(program_code=JOB_PACKAGE, premium=0)
    app.form1_json = {**app.form1_json, "householdSize": "2인", "transferIn": "2021-01-01"}
    review = _run_review(app)
    assert review.final_status == "PASS"
    assert not {"APPLICATION_HOUSEHOLD_SIZE_DIFFERS", "APPLICATION_TRANSFER_IN_DIFFERS"} & {
        row["code"] for row in review.review_payload_json["reasons"]}


@pytest.mark.parametrize("count,expected", [("10", "PASS"), ("11", "NEEDS_REVIEW")])
def test_large_household_compares_the_entered_count(isolated_db, count, expected):
    app = make_application(premium=0, size=10)
    app.form1_json = {**app.form1_json, "householdSize": "10인 이상", "householdSizeCount": count}
    review = _run_review(app)
    assert_status(review, expected, expected)
    note = review.review_payload_json.get("household_reference_note")
    if count == "11":
        assert (note["application_count"], note["certificate_count"]) == (11, 10)
    else:
        assert note is None


def test_replaced_evidence_clears_form_difference_on_rejudgment(isolated_db):
    from demo.backend.api.review import rejudge_submitted

    app = make_application(premium=0)
    app.form1_json = {**app.form1_json, "transferIn": "2020-02-01"}
    review = _run_review(app)
    assert_status(review, "NEEDS_REVIEW", "NEEDS_REVIEW")
    store_submitted(app, review, "FAKE-RECHECK-000")

    def replace_date(doc):
        doc.ocr_json = {**doc.ocr_json, "fields": {**doc.ocr_json["fields"], "전입일": "2020-02-01"}}

    alter_document(app, DocType.RESIDENT_ABSTRACT, replace_date)
    rejudge_submitted(app.id)
    with models.get_session() as session:
        updated = session.get(models.Review, review.id)
        assert updated.revision == review.revision + 1
        assert_status(updated, "PASS", "PASS")
        assert not updated.review_payload_json["reasons"]


def test_payment_hold_preserves_independent_household_difference(client, monkeypatch):
    from demo.backend.officer_summary import rule_summary, summary_payload

    authenticate_officer(client, monkeypatch)
    app = make_application(premium=0, size=2)
    app.form1_json = {**app.form1_json, "householdSize": "1인"}

    def hold_payment(doc):
        doc.stage1_status = "NEEDS_REVIEW"
        doc.ocr_json = {**doc.ocr_json, "tier": "localocr", "engine": "pdftext",
                        "confidence": .4, "fallback_reason": "TEXT_NOT_SHOWN:1"}

    alter_document(app, DocType.NHIS_PAYMENT, hold_payment)
    review = _run_review(app)
    code = "APPLICATION_HOUSEHOLD_SIZE_DIFFERS"
    assert code in {r["code"] for r in review.review_payload_json["reasons"]}
    store_submitted(app, review, "FAKE-PAYMENT-HOLD")
    detail = assert_officer_views(client, app.id, "NEEDS_REVIEW", "NEEDS_REVIEW")
    assert detail["score_sheet"]["income_unverified"]
    reasons = {r["code"] for r in detail["ai"]["reasons"]}
    assert {code, "HISTORICAL_INCOME_SOURCE_REVIEW"} <= reasons
    payload = summary_payload(detail, app.form1_json, app.identity_json)
    assert code in {r["code"] for r in payload["ai"]["reasons"]}
    assert code in {c for point in rule_summary(payload)["check_points"] for c in point["codes"]}


@pytest.mark.parametrize("documents", [[], [{"slot_key": "nhis_qualification", "ocr_confidence": .4}]])
def test_unverified_household_count_is_not_a_confirmed_difference(documents):
    from demo.backend.officer_summary import summary_payload

    code = "APPLICATION_HOUSEHOLD_SIZE_DIFFERS"
    detail = {"ai": {"reasons": [{"code": code, "message": "FAKE-HOUSEHOLD"}]},
              "eligibility": [{"key": "income", "unverified_ocr_source": True}], "documents": documents}
    payload = summary_payload(detail)
    assert code not in {r["code"] for r in payload["ai"]["reasons"]}
