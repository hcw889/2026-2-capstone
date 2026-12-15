"""담당자 상세의 '신청서 입력 내용' (묶음 B2, 2026-12-15).

신청자가 참여 신청서(서식1)에 쓴 값을 묶음별 표로 바꾼다. 작성 서식 PDF(`forms`)에 이미 찍혀
나가는 값을 같은 범위(담당자 로그인)에서 표로 보여 줄 뿐이며, 판정·점수에는 쓰지 않는다.

- 이 투영은 담당자 상세(`api/officer.py` `review_detail`)만 부른다. 신청자 응답에는 싣지 않는다.
- 계좌번호·연락처는 작성 서식 PDF와 같이 가리지 않는다(담당자 확인용). 서식1에는 주민등록번호 칸이 없다.
- 선택형 값(성별·근로 형태 등)은 서식 보기 글자 그대로 저장된다(`forms/values.py`의 `묶음.보기` 체크).
- 날짜는 담당자가 원본과 대조하기 쉽게 `YYYY-MM-DD`로 보인다. 빈 값은 None이고 화면이 '입력 없음'으로 그린다.
"""
from __future__ import annotations

from typing import Any

from .rules.facts import parse_ymd

#: (묶음 키, 묶음 이름, ((서식1 키, 칸 이름), ...)). 순서는 서식1 종이 서식의 순서를 따른다.
FORM1_GROUPS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("applicant", "신청인", (
        ("name", "성명"), ("birth", "생년월일"), ("gender", "성별"),
        ("address", "주소"), ("mobile", "휴대전화"), ("email", "이메일"),
    )),
    ("emergency", "비상연락", (
        ("ecName", "성명"), ("ecRelation", "관계"), ("ecContact", "연락처"),
    )),
    ("household", "가구", (
        ("transferIn", "전입일"), ("householdType", "가구 유형"), ("householdSize", "가구원 수"),
    )),
    ("work", "근로", (
        ("workType", "근로 형태"), ("employedAt", "취업일"), ("workplaceRegion", "사업장 소재 시군"),
        ("workplaceName", "사업장명"), ("adminWorkForm", "행정기관 근무 형태"),
        ("workplaceAddress", "사업장 주소"), ("workplaceContact", "사업장 연락처"),
    )),
    ("account", "계좌", (
        ("bankName", "은행"), ("accountNo", "계좌번호"), ("accountHolder", "예금주"),
        ("bankbookFileName", "통장 사본 파일명"),
    )),
    ("other", "기타", (
        ("savingPurpose", "적금 목적"), ("priorJoined", "유사 사업 참여"), ("priorName", "참여 사업명"),
        ("priorPeriod", "참여 기간"), ("priorAmount", "지원 금액"), ("referralPaths", "알게 된 경로"),
    )),
)

#: 서식1의 년·월·일 3분할 입력이나 ISO 문자열로 저장되는 날짜 칸.
DATE_KEYS = frozenset({"birth", "transferIn", "employedAt"})


def _text(value: Any) -> str | None:
    """빈 값·공백·빈 목록은 None, 목록은 ', '로 잇고, 그 밖의 단일 값은 글자로 바꾼다."""
    if value is None or isinstance(value, (dict, bool)):
        return None
    if isinstance(value, (list, tuple)):
        items = [text for item in value if (text := _text(item))]
        return ", ".join(items) or None
    text = str(value).strip()
    return text or None


def _date(value: Any) -> str | None:
    parsed = parse_ymd(value)
    if parsed is not None:
        return parsed.isoformat()
    # 끝까지 쓰지 않은 3분할 입력(예: 연도만)은 날짜가 아니므로 비운다. 글자로 저장된 값은 그대로 보인다.
    return _text(value) if isinstance(value, str) else None


def _value(form1: dict[str, Any], key: str) -> str | None:
    if key in DATE_KEYS:
        return _date(form1.get(key))
    value = _text(form1.get(key))
    if key == "householdSize" and value:
        # 10인 이상이면 서식의 괄호 안 인원 수(householdSizeCount)를 함께 보인다.
        count = _text(form1.get("householdSizeCount"))
        return f"{value} ({count}명)" if count else value
    return value


def application_form_view(form1: dict[str, Any] | None) -> list[dict[str, Any]]:
    """서식1 입력값 → `[{key, label, rows: [{key, label, value}]}]`. 저장값은 바꾸지 않는다."""
    values = form1 if isinstance(form1, dict) else {}
    return [
        {
            "key": group_key,
            "label": group_label,
            "rows": [{"key": key, "label": label, "value": _value(values, key)} for key, label in fields],
        }
        for group_key, group_label, fields in FORM1_GROUPS
    ]
