"""사업별로 버전 관리하는 심사 기준."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import select

from ..models import Application, ProgramCriteriaVersion, get_session
from .programs import DOUBLE_SAVINGS, PROGRAMS
from .subsidy import criteria_catalog_defaults

CRITERIA_SCHEMA_VERSION = 5


def default_criteria(program_code: str) -> dict[str, Any]:
    program = PROGRAMS[program_code]
    subsidy_catalog = criteria_catalog_defaults() if program.has_subsidy_items else []
    date_bases = {
        "application_form": "none", "resident_abstract": "issue_date",
        "bank_account": "none", "confirmation": "issue_date",
        "receipt": "issue_date", "photo": "issue_date", "exam": "issue_date",
    }
    for item in subsidy_catalog:
        for doc in item["extra_docs"]:
            date_bases[f"{item['item_type']}_{doc['suffix']}"] = doc["date_basis"]
    if program_code == "double_savings":
        fallback = {"mode": "after_notice"}
        rules = {
            key: {"mode": "after_notice"} for key in (
                "resident_abstract", "nhis_payment", "nhis_qualification",
                "nhis_acquisition_loss", "work_proof", "work_proof_1", "work_proof_2",
            )
        }
    else:
        fallback = {"mode": "after_date", "date": program.document_cutoff.isoformat()}
        rules = {"resident_abstract": {"mode": "after_date", "date": program.document_cutoff.isoformat()}}
    doc_keys = (
        "resident_abstract", "nhis_payment", "nhis_qualification", "nhis_acquisition_loss",
        "admin_info_consent", "work_proof", "work_proof_1", "work_proof_2",
        "interview_confirmation", "receipt", "exam_result", "labor_contract",
        "insurance_4", "daily_work_record", "biz_reg_proof", "farm_biz_cert",
        "fishery_biz_cert", "job_search_plan",
    )
    for key in doc_keys:
        rules.setdefault(key, dict(fallback))
    return {
        "schema_version": CRITERIA_SCHEMA_VERSION,
        "announcement_date": program.announcement_date.isoformat(),
        "application_period": [d.isoformat() for d in program.apply_period],
        "application_period_2": [d.isoformat() for d in program.apply_period_2] if program.apply_period_2 else None,
        "document_issue_rules": rules,
        "document_issue_fallback": fallback,
        "document_date_bases": date_bases,
        "nhis_payment_months": ["2025-10", "2025-11", "2025-12"],
        "nhis_acquisition_loss_years": 5,
        "supplement": {
            "allowed": program.allows_supplement,
            "days": program.supplement_days,
            # 묶음 B1: 기한이 시작되는 때와 일수 표시는 사업 구조라 기준 버전으로 바꾸지 않는다.
            "trigger": program.supplement_trigger,
            "days_note": program.supplement_days_note,
        },
        # 취업패키지 지원 항목의 금액·지급 방식·횟수·필요 서류·날짜 종류는
        # 신규 기준 버전에 스냅샷으로 저장한다. 기본값은 기존 룰팩에서 만든다.
        "subsidy_catalog": subsidy_catalog,
        "paper_forms": (
            {"서식1": False, "서식2": False, "서식3": False, "서식4": False, "서식5": True}
            if program_code == "double_savings"
            else {"job_application": False, "job_consent": False}
        ),
    }


def read_criteria(row: ProgramCriteriaVersion) -> dict[str, Any]:
    """읽을 때만 저장 형식을 현재 스키마로 보정한다. DB 스냅샷은 변경하지 않는다."""
    defaults = default_criteria(row.program_code)
    stored = row.criteria_json if isinstance(row.criteria_json, dict) else {}
    merged = {**defaults, **stored, "schema_version": CRITERIA_SCHEMA_VERSION}

    # 구버전에서 문서별 규칙이 일부만 저장된 경우 기본 문서 규칙도 유지한다.
    merged["document_issue_rules"] = {
        **defaults["document_issue_rules"],
        **(stored.get("document_issue_rules") or {}),
    }
    merged["document_issue_fallback"] = {
        **defaults["document_issue_fallback"],
        **(stored.get("document_issue_fallback") or {}),
    }
    merged["document_date_bases"] = {
        **defaults["document_date_bases"],
        **(stored.get("document_date_bases") or {}),
    }
    merged["supplement"] = {
        **defaults["supplement"],
        **(stored.get("supplement") or {}),
        # 허용 여부·일수만 기준 버전 값이다. 시작 시점과 표시는 늘 현재 사업 설정을 따른다(묶음 B1).
        "trigger": defaults["supplement"]["trigger"],
        "days_note": defaults["supplement"]["days_note"],
    }
    merged["subsidy_catalog"] = stored.get("subsidy_catalog") or defaults["subsidy_catalog"]
    merged["paper_forms"] = {
        **defaults["paper_forms"],
        **(stored.get("paper_forms") or {}),
    }
    return merged


def ensure_defaults() -> None:
    """새 DB에는 v1을 만들고, 과거 신청서는 현재 최초 버전에 연결한다."""
    with get_session() as session:
        for code in PROGRAMS:
            latest = session.exec(
                select(ProgramCriteriaVersion)
                .where(ProgramCriteriaVersion.program_code == code)
                .order_by(ProgramCriteriaVersion.version.desc())
            ).first()
            if latest is None:
                session.add(ProgramCriteriaVersion(
                    program_code=code, version=1, criteria_json=default_criteria(code),
                    changed_role="system",
                ))
        session.commit()
        versions = {
            code: session.exec(
                select(ProgramCriteriaVersion)
                .where(ProgramCriteriaVersion.program_code == code)
                .order_by(ProgramCriteriaVersion.version.desc())
            ).first().version
            for code in PROGRAMS
        }
        for app in session.exec(select(Application).where(Application.criteria_version.is_(None))).all():
            app.criteria_version = versions.get(app.program_code, 1)
            session.add(app)
        session.commit()


def history(program_code: str) -> list[ProgramCriteriaVersion]:
    with get_session() as session:
        return list(session.exec(
            select(ProgramCriteriaVersion)
            .where(ProgramCriteriaVersion.program_code == program_code)
            .order_by(ProgramCriteriaVersion.version.desc())
        ).all())


def latest(program_code: str) -> ProgramCriteriaVersion:
    rows = history(program_code)
    if rows:
        return rows[0]
    # API tests may create a database without going through FastAPI lifespan.
    row = ProgramCriteriaVersion(program_code=program_code, version=1,
                                 criteria_json=default_criteria(program_code), changed_role="system")
    with get_session() as session:
        session.add(row)
        session.commit()
        session.refresh(row)
    return row


def for_application(app: Application) -> ProgramCriteriaVersion:
    if app.criteria_version is None:
        return latest(app.program_code)
    with get_session() as session:
        row = session.exec(
            select(ProgramCriteriaVersion)
            .where(ProgramCriteriaVersion.program_code == app.program_code)
            .where(ProgramCriteriaVersion.version == app.criteria_version)
        ).first()
    return row or latest(app.program_code)


def supplement_for_application(app: Application) -> dict[str, Any]:
    row = for_application(app)
    # 기준이 누락된 과거 신청에는 새 버전의 보완 허용을 소급하지 않는다.
    if app.program_code == DOUBLE_SAVINGS and app.criteria_version != row.version:
        return default_criteria(app.program_code)["supplement"]
    return read_criteria(row)["supplement"]


def issue_rule_for(criteria: dict[str, Any], slot_key: str) -> dict[str, Any]:
    rules = criteria.get("document_issue_rules") or {}
    if slot_key in rules:
        return rules[slot_key]
    # Work slots and itemized expense slots include a sequence number. Match their
    # stable document family setting so new rows follow the same rule.
    for key, rule in rules.items():
        if key == "work_proof" and slot_key.startswith("work_proof_"):
            return rule
        if key in {"confirmation", "receipt", "photo", "exam"} and slot_key.endswith(f"_{key}"):
            return rule
    return criteria.get("document_issue_fallback", {"mode": "none"})


def issue_bounds(criteria: dict[str, Any], slot_key: str, application_date: date) -> tuple[date | None, date | None]:
    rule = issue_rule_for(criteria, slot_key)
    mode = rule.get("mode", "none")
    if mode == "after_notice":
        return date.fromisoformat(criteria["announcement_date"]), None
    if mode == "after_date":
        return date.fromisoformat(rule["date"]), None
    if mode == "within_days":
        return application_date - timedelta(days=int(rule["days"])), application_date
    return None, None


def issue_rule_label(criteria: dict[str, Any], slot_key: str, date_basis: str = "issue_date") -> str:
    date_label = {
        "issue_date": "발급일", "payment_date": "결제일",
        "interview_date": "면접일", "exam_date": "응시일", "none": "날짜",
    }.get(date_basis, "발급일")
    if date_basis == "none":
        return "날짜 기준 없음"
    rule = issue_rule_for(criteria, slot_key)
    mode = rule.get("mode", "none")
    if mode == "after_date":
        return f"{rule.get('date', '')} 이후 {date_label}"
    if mode == "after_notice":
        return f"{criteria['announcement_date']} 공고일 이후 {date_label}"
    if mode == "within_days":
        return f"신청일 기준 {int(rule.get('days', 0))}일 이내 {date_label}"
    return f"{date_label} 기준 없음"


def public_criteria(row: ProgramCriteriaVersion) -> dict[str, Any]:
    data = read_criteria(row)
    return {
        "version": row.version,
        "schema_version": data["schema_version"],
        "announcement_date": data["announcement_date"],
        "application_period": data["application_period"],
        "application_period_2": data.get("application_period_2"),
        "document_issue_rules": data.get("document_issue_rules", {}),
        "document_issue_fallback": data.get("document_issue_fallback", {"mode": "none"}),
        "document_date_bases": data["document_date_bases"],
        "nhis_payment_months": data["nhis_payment_months"],
        "nhis_acquisition_loss_years": data["nhis_acquisition_loss_years"],
        "supplement": data["supplement"],
        "subsidy_catalog": data["subsidy_catalog"],
        "paper_forms": data["paper_forms"],
    }


def officer_criteria(row: ProgramCriteriaVersion) -> dict[str, Any]:
    return {
        **public_criteria(row),
        "changed_at": row.changed_at.isoformat(timespec="seconds"),
        "changed_role": row.changed_role,
    }
