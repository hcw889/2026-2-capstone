"""담당자 조회 전용 가구 연관 안내. 저장된 연관 관계와 판정은 변경하지 않는다."""
from typing import Any, Mapping

from .rules.identity import identity_of

OVERLAP = "HEALTH_INSURANCE_HOUSEHOLD_OVERLAP"
RECHECK = "HEALTH_INSURANCE_HOUSEHOLD_RECHECK"

SAME = "본인 중복 신청 가능성"
DIFFERENT = "다른 신청자와 건강보험 가구원 겹침"
UNKNOWN = "가구원 겹침 · 신청자 대조 필요"
GUIDANCE = {
    SAME: "건강보험 가구원 정보가 겹치고 두 신청의 본인인증 성명과 생년월일이 같습니다. 같은 분이 여러 번 신청했는지 확인해 주세요.",
    DIFFERENT: "두 신청의 본인인증 성명 또는 생년월일이 다릅니다. 건강보험 자격확인서에서 겹치는 가구원을 확인해 주세요.",
    UNKNOWN: "건강보험 가구원 정보가 겹치지만 신청자가 같은지는 알 수 없습니다. 두 신청의 본인인증 정보를 확인해 주세요.",
}


def household_notice(current: dict | None, related: dict | None, number: str | None) -> dict[str, str]:
    """신청서 입력값이나 연락처가 아닌 두 건의 본인인증 결과만 대조한다."""
    first, second = identity_of(current), identity_of(related)
    if not (first and first.name and second and second.name):
        title = UNKNOWN
    else:
        title = SAME if first == second else DIFFERENT
    prefix = f"연관 신청 {number} · " if number else ""
    return {"title": title, "message": prefix + GUIDANCE[title]}


def summary_reasons(rows: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """요약은 코드당 근거가 하나다. 여러 연관 건을 첫 건의 유형으로 단정하지 않는다."""
    groups: dict[str, set[str]] = {}
    for row in rows:
        code = row.get("code")
        if code in (OVERLAP, RECHECK):
            title = row.get("title")
            groups.setdefault(code, set()).add(title if isinstance(title, str) and title in GUIDANCE else UNKNOWN)
    result = []
    for row in rows:
        code = row.get("code")
        if code not in (OVERLAP, RECHECK):
            result.append(row)
            continue
        titles = groups.pop(code, None)
        if not titles:
            continue
        # 신청번호나 개별 신청자의 정보를 요약에 넘기지 않는다.
        if len(titles) == 1:
            title = next(iter(titles))
            message = GUIDANCE[title]
        else:
            title = "연관 신청별 가구원 대조 필요"
            message = "연관 신청별로 확인할 내용이 다릅니다. " + ", ".join(t for t in GUIDANCE if t in titles)
        result.append({"code": code, "doc_type": row.get("doc_type"), "title": title, "message": message})
    return result
