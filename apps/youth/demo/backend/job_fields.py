"""취업패키지의 작성본과 보완 정정 내역. 서명한 원본은 그대로 둔다."""
from datetime import date
import re

from fastapi import HTTPException

from .rules.criteria import for_application, read_criteria
from .rules.facts import parse_ymd
from .rules.subsidy import granted_amount
from .rules.supplement import MESSAGE_SLOT


def cost_key(item):
    if item.item_type == "photo":
        return "job.photo.cost"
    suffix = "detail" if item.item_type == "suit" else "cost"
    return f"job.{item.item_type}.{item.count_index}.{suffix}"


def current_values(form, history, targets):
    """서명한 최초 신청서에 제출 완료된 보완만 순서대로 반영한다."""
    values = dict(form or {})
    for record in [*(history or []), {"targets": targets}]:
        for row in record.get("targets") or []:
            if row.get("slot_key") == MESSAGE_SLOT:
                for change in row.get("changes", []):
                    values[change["key"]] = change["after"]
    return values


def job_fields(app, items, review=None):
    values = current_values(app.form1_json, review and review.supplement_history_json,
                            review and review.supplement_targets_json)
    birth = parse_ymd(values.get("birth"))
    values["birth"] = birth.isoformat() if birth else ""
    result = []

    def add(key, label, kind="text", editable=True):
        result.append(dict(key=key, label=label, group=group, kind=kind, editable=editable,
                           value=str(values.get(key) or "")))

    group = "신청인"
    add("name", "성명", editable=False)
    add("birth", "생년월일", editable=False)
    add("mobile", "휴대전화", editable=False)
    add("address", "주소")
    add("email", "이메일")
    group = "입금 계좌"
    add("bankName", "은행")
    add("accountNo", "계좌번호")
    add("accountHolder", "예금주", editable=False)
    interviews = {item.count_index for item in items if item.item_type == "interview"}
    for item in items:
        kind, index = item.item_type, item.count_index
        prefix = f"job.{kind}.{index}."
        if kind == "photo":
            group = "면접사진촬영비"
            add("job.photo.paymentDate", "결제일", "date")
        elif kind == "certificate":
            group = f"자격증 응시료 {index}차"
            add(prefix + "exam", "시험명")
            add(prefix + "organizer", "시행처")
            add(prefix + "date", "응시일", "date")
        elif kind in ("interview", "suit"):
            group = ("면접비" if kind == "interview" else "면접정장비") + f" {index}차"
            if kind == "suit" and item.linked_interview_index in interviews:
                group += f" (면접비 {item.linked_interview_index}차와 동일)"
            else:
                add(prefix + "company", "면접기업")
                add(prefix + "location", "소재지")
                add(prefix + "date", "면접일", "date")
            if kind == "interview":
                add(prefix + "detail", "응시직군")
                continue
        else:
            continue
        key = cost_key(item)
        # 작성본에 금액이 빠진 경우에도 변경 전 비용은 해당 회차의 한도 적용 전 금액이다.
        if not str(values.get(key) or "").strip() and item.receipt_amount:
            values[key] = f"{item.receipt_amount:,}원"
        add(key, {"photo": "사진비용", "certificate": "시험비용", "suit": "대여비용"}[kind], "money")
    return result


def validate_changes(app, items, review, changes):
    fields = {f["key"]: f for f in job_fields(app, items, review) if f["editable"]}
    amounts = {cost_key(item): item for item in items if item.item_type != "interview"}
    result = []
    for key, raw in changes.items():
        field = fields.get(key)
        if not field or not isinstance(raw, str) or not raw.strip() or len(raw) > 250:
            raise HTTPException(400, "수정할 수 있는 신청서 항목과 내용을 확인해 주세요.")
        value = raw.strip()
        if field["kind"] == "date":
            match = re.fullmatch(r"(\d{4})[.-](\d\d)[.-](\d\d)", value)
            try:
                if not match:
                    raise ValueError()
                date(*map(int, match.groups()))
            except ValueError:
                raise HTTPException(400, "날짜는 실제 달력에 있는 YYYY.MM.DD로 입력해 주세요.") from None
            value = ".".join(match.groups())
        if key == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise HTTPException(400, "이메일 주소를 확인해 주세요.")
        if key == "accountNo" and not re.fullmatch(r"[0-9]+(?:-[0-9]+)*", value):
            raise HTTPException(400, "계좌번호를 확인해 주세요.")
        if field["kind"] == "money":
            if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)원?", value):
                raise HTTPException(400, "비용을 원 단위로 입력해 주세요.")
            digits = value.removesuffix("원").replace(",", "")
            if len(digits) > 9 or int(digits) <= 0:
                raise HTTPException(400, "비용을 확인해 주세요.")
            value = f"{int(digits):,}원"
            item = amounts[key]
            if item.receipt_amount != int(digits):
                catalog = read_criteria(for_application(app))["subsidy_catalog"]
                item.receipt_amount = int(digits)
                item.granted_amount = granted_amount(item.item_type, item.receipt_amount, catalog)
        if value != field["value"]:
            result.append(dict(key=key, label=f"{field['group']} · {field['label']}", before=field["value"], after=value))
    return result
