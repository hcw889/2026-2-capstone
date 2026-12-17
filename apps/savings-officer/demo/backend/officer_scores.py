"""Officer-only Form 6 adjustments. The automatic review remains immutable."""
from datetime import datetime

from engine_v2.pipeline.privacy import mask_data
from fastapi import HTTPException

from .rules.roles import ROLE_ORDER, get_role
from .rules.scoring import AGE_BANDS, INCOME_BANDS, RESIDENCE_BANDS, WORK_BANDS

BANDS = {
    "income": {points: label for _, points, label in INCOME_BANDS},
    "residence": dict(RESIDENCE_BANDS),
    "work": dict(WORK_BANDS),
    "age": {points: label for _, points, label in AGE_BANDS},
}
KIND = "form6_score"


def original_points(review):
    sheet = review.score_json or {}
    items = sheet.get("items") or []
    if not isinstance(items, list) or len(items) != len(BANDS) or sheet.get("max_total") != 100:
        return None
    points = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            return None
        key, value = item.get("key"), item.get("score")
        if (key not in BANDS or type(value) is not int or
                not (value in BANDS[key] or value == 0 and item.get("incomplete"))):
            return None
        points[key] = value
    if (points.keys() == BANDS.keys() and sum(points.values()) == sheet.get("total")
            and sheet.get("total") == review.total_score):
        return points
    return None


def valid(points, original):
    return (isinstance(points, dict) and points.keys() == original.keys()
            and all(type(v) is int and (v == original[k] or v in BANDS[k]) for k, v in points.items()))


def history(review):
    return [item for item in review.field_corrections_json or []
            if isinstance(item, dict) and item.get("kind") == KIND]


def active(review):
    last = next((item for item in reversed(review.field_corrections_json or [])
                 if isinstance(item, dict) and item.get("kind") == KIND), None)
    if not last or not last.get("points"):
        return None
    original = original_points(review)
    if (original and last.get("original") == original and last.get("role") in ROLE_ORDER
            and valid(last["points"], original)):
        return last["points"]
    return None


def view(review):
    if not review or not original_points(review):
        return None
    entries = []
    for item in history(review):
        role = item.get("role")
        if ((role not in ROLE_ORDER and role != "rejudge")
                or not isinstance(item.get("reason"), str) or not isinstance(item.get("at"), str)
                or not all(isinstance(item.get(key), dict) and item[key].keys() == BANDS.keys()
                           and all(type(v) is int for v in item[key].values())
                           for key in ("original", "before"))
                or "points" not in item
                or item["points"] is not None and not valid(item["points"], item["original"])):
            continue
        entries.append({
            "role": get_role(role).name if role in ROLE_ORDER else "자동 재심사",
            "at": item["at"], "reason": mask_data(item["reason"]),
            "before": item["before"], "after": item["points"] or item["original"],
        })
    return {"points": active(review), "history": entries}


def correction(review, points, reason, role):
    original = original_points(review)
    if not original:
        raise HTTPException(400, "정정할 서식6 심사표가 없습니다.")
    if not reason:
        raise HTTPException(400, "점수 정정 사유를 입력해 주세요.")
    if points is not None and not valid(points, original):
        raise HTTPException(400, "서식6의 네 항목별 배점을 확인해 주세요.")
    before = active(review) or original
    if (points or original) == before:
        raise HTTPException(400, "바뀐 점수가 없습니다.")
    return {"kind": KIND, "role": role, "at": datetime.now().isoformat(timespec="seconds"),
            "reason": mask_data(reason), "original": original, "before": before,
            "points": points if points != original else None}


def on_rejudge(review):
    """Expire the override even if a new assessment yields identical automatic points."""
    if not active(review):
        return {}
    reset = correction(review, None, "보완 재심사로 이전 점수 정정 종료", "rejudge")
    return {"field_corrections_json": [*review.field_corrections_json, reset]}
