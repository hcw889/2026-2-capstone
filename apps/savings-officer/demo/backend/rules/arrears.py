"""적립금 납입 확인(묶음 B4, 2026-12-17): 참여자 명부와 입금 내역을 맞춰 미납·금액 차이·확인 필요·납입을 가린다.

도청 요청(12-08 통화): 매월 1~15일 납입 → 15일까지 입금 확인 → 미납자에게 한 번 안내 → 20일 최종 마감. 이 모듈은
15일(또는 20일) 확인 단계에서 '누가 안 냈는가'를 가린다. 문자 발송은 하지 않는다(도청이 직접 보낸다).

- 순수 함수만 둔다. 파일은 `arrears_files.read_table`(작업 프로세스)이 칸 격자로 바꿔 주고, 역할·경로는 `api/arrears.py`.
- 판정은 아래 정한 규칙이 한다. 애매하면 '확인 필요'로 넘기고 단정하지 않는다. 파일 이름은 보지 않는다.
- 참여자 명단은 도청 명부 파일만 쓴다(12-17 사용자 결정). 시스템에는 적립 계좌번호가 없다(신청서 계좌는 '입금받을 계좌').
- 입금 한 줄은 계좌번호 → 성명+생년월일 → 성명 순서로 사람에게 붙인다. 성명만 맞고 명부에 그 이름이 한 명이면 '납입'으로
  세되 근거를 '성명만 일치'로 보인다(12-17 사용자 결정).
- 열 이름(별칭)과 월 납입액·기준일은 도청 확인 전 **가정값**이다(기관 결정 D19). 바꿀 곳은 이 파일 한 곳이다.
- 결과에는 이름·생년월일·시군·읍면동과 계좌번호 뒤 4자리만 싣는다. 명부의 다른 열(연락처·주소 등)은 읽지 않는다.

적립금 내역 확인서(12-17 밤, 도청 예시 양식): 입금 파일에 '최종납입일' 열이 있으면 거래 한 건씩이 아니라 사람마다 한 줄인
확인서(선정연도·시군·이름·청년납입계좌·납입횟수·최종납입일·납입금액)로 읽는다. 12-17 사용자 결정에 따라 명부 없이 확인서만으로
판정하고(명부를 함께 올리면 계좌번호 → 성명(가린 성명 포함) 순서로 맞춘다), 이번 달 납입은 최종납입일로 가리며 납입횟수는
같은 선정연도의 가장 많은 횟수보다 적을 때 메모로만 알린다. 거래 내역 형식은 지금처럼 명부가 있어야 한다.

설계: apps/savings-officer/.trellis/spec/backend/officer-arrears.md. 시험: demo/backend/tests/test_officer_arrears.py.
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterable

from .programs import DOUBLE_SAVINGS_DETAIL, DOUBLE_SAVINGS_QUOTA

#: 월 본인 납입액(공고문: 청년이 매월 10만 원 납입). 신청자 화면의 monthlyDeposit 안내와 같은 값이다.
MONTHLY_DEPOSIT: int = DOUBLE_SAVINGS_DETAIL.savings_plan.monthly_self if DOUBLE_SAVINGS_DETAIL.savings_plan else 100_000
#: 확인 기준일. 15일 = 납입 확인(미납 안내 전), 20일 = 최종 마감.
DUE_DAYS: dict[int, str] = {15: "15일 납입 확인", 20: "20일 최종 마감"}
DEFAULT_DUE_DAY = 15
#: 시군 이름(정원 표 순서). 시군 역할의 범위와 표 순서에 쓴다.
REGIONS: tuple[str, ...] = tuple(DOUBLE_SAVINGS_QUOTA)

STATUS_UNPAID = "unpaid"
STATUS_MISMATCH = "amount_mismatch"
STATUS_REVIEW = "needs_review"
STATUS_PAID = "paid"
STATUS_ORDER: tuple[str, ...] = (STATUS_UNPAID, STATUS_MISMATCH, STATUS_REVIEW, STATUS_PAID)
STATUS_LABELS = {STATUS_UNPAID: "미납", STATUS_MISMATCH: "금액 차이", STATUS_REVIEW: "확인 필요", STATUS_PAID: "납입"}

MATCH_ACCOUNT = "account"
MATCH_NAME_BIRTH = "name_birth"
MATCH_NAME = "name"
MATCH_MASKED = "masked_name"
MATCH_LEDGER = "ledger"
MATCH_LABELS = {MATCH_ACCOUNT: "계좌번호 일치", MATCH_NAME_BIRTH: "성명·생년월일 일치", MATCH_NAME: "성명만 일치",
                MATCH_MASKED: "가린 성명 일치", MATCH_LEDGER: "확인서 기준"}

#: 입금 파일 종류. 거래 내역 = 입금마다 한 줄(명부 필요), 확인서 = 사람마다 한 줄(최종납입일 열, 명부 선택).
KIND_TRANSACTIONS = "transactions"
KIND_CONFIRMATION = "confirmation"
KIND_LABELS = {KIND_TRANSACTIONS: "입금 내역(입금마다 한 줄)", KIND_CONFIRMATION: "적립금 내역 확인서(사람마다 한 줄)"}

PERIOD_IN = "in"
PERIOD_AFTER_DUE = "after_due"
PERIOD_OTHER_MONTH = "other_month"
#: 확인서의 최종납입일만 쓰는 나눔: 대상 월 전 / 대상 월 뒤 / 날짜 없음.
PERIOD_BEFORE_MONTH = "before_month"
PERIOD_AFTER_MONTH = "after_month"
PERIOD_NO_DATE = "no_date"

#: 입금 내역 머리글 별칭(앞이 우선). 실제 농협 양식은 도청 확인 전이라 가정값이다.
DEPOSIT_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("입금일자", "입금일", "거래일자", "거래일", "거래일시", "일자", "날짜"),
    "amount": ("입금액", "입금금액", "맡기신금액", "납입액", "납입금액", "월납입액", "월납입금액", "입금", "금액"),
    "withdrawal": ("출금액", "출금금액", "찾으신금액", "지급액", "출금"),
    "name": ("입금자명", "입금자", "의뢰인", "의뢰인명", "보낸분", "송금인", "입금인", "거래기록사항", "기록사항",
             "성명", "이름", "고객명"),
    "account": ("적립계좌번호", "계좌번호", "적립계좌", "입금계좌번호", "청년납입계좌", "청년납입계좌번호", "납입계좌",
                "납입계좌번호", "계좌"),
    "birth": ("생년월일", "생일"),
    # 적립금 내역 확인서(12-17 도청 예시). '최종납입일' 열이 있으면 확인서로 읽는다(deposit_kind).
    "last_date": ("최종납입일", "최종납입일자", "최근납입일", "최근납입일자", "마지막납입일", "최종입금일", "최종입금일자"),
    "count": ("납입횟수", "납입회차", "납입회수", "입금횟수", "누적납입횟수", "총납입횟수"),
    "cohort": ("선정연도", "선정년도", "사업연도", "가입연도", "가입년도", "참여연도"),
    "region": ("시군", "시군명", "거주시군", "지역"),
}
#: 참여자 명부 머리글 별칭.
ROSTER_ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("성명", "이름", "참여자명", "가입자명", "고객명"),
    "birth": ("생년월일", "생일"),
    "region": ("시군", "시군명", "거주시군", "지역"),
    "town": ("읍면동", "행정동"),
    "account": ("적립계좌번호", "적립계좌", "계좌번호", "청년납입계좌", "청년납입계좌번호", "납입계좌", "납입계좌번호", "계좌"),
    "roster_no": ("신청번호", "관리번호"),
}
DEPOSIT_FIELD_LABELS = {"date": "입금일", "amount": "입금액", "withdrawal": "출금액", "name": "입금자", "account": "계좌번호",
                        "birth": "생년월일", "last_date": "최종납입일", "count": "납입횟수", "cohort": "선정연도",
                        "region": "시군"}
ROSTER_FIELD_LABELS = {"name": "성명", "birth": "생년월일", "region": "시군", "town": "읍면동", "account": "적립계좌번호",
                       "roster_no": "명부 번호"}
HEADER_SCAN_ROWS = 30
#: 합계 줄 표시. 그 줄은 입금으로 세지 않는다.
_SUMMARY_WORDS = ("합계", "총계", "소계", "누계")

SHEET_HEADER = ("상태", "성명", "생년월일", "시군", "읍면동", "명부 번호", "대상 월", "기준일까지 입금액", "월 납입액과 차이",
                "맞춘 근거", "확인할 점")
#: 확인서로 대조한 결과의 엑셀 열. 연락처·계좌번호는 없다.
SHEET_HEADER_CONFIRMATION = ("상태", "성명", "생년월일", "시군", "읍면동", "명부 번호", "선정연도", "대상 월", "납입횟수",
                             "최종납입일", "납입금액", "월 납입액과 차이", "맞춘 근거", "확인할 점")
#: 거래 내역에 명부가 없을 때의 안내.
ROSTER_NEEDED = ("거래 내역(입금마다 한 줄) 형식의 입금 파일은 참여자 명부가 함께 있어야 미납을 가릴 수 있습니다. "
                 "참여자 명부 파일도 올려 주세요(적립금 내역 확인서는 명부 없이 대조합니다).")


class ArrearsInputError(ValueError):
    """담당자에게 그대로 보일 입력 오류(400)."""


# ---------------------------------------------------------------- 값 풀기


def header_key(value: Any) -> str:
    """머리글 비교용: 괄호 속 단위·공백·가운뎃점·기호를 지운다. '입금금액(원)' → '입금금액', '시·군' → '시군'."""
    text = unicodedata.normalize("NFC", str(value or ""))
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    return re.sub(r"[\s*·.:/_\-]", "", text)


def name_key(value: Any) -> str:
    """이름 비교용: 괄호 속 글자·공백·기호를 지운 한글·영문(대문자). '김하늘 (12월)' → '김하늘'."""
    text = unicodedata.normalize("NFC", str(value or ""))
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    return "".join(ch for ch in text if "가" <= ch <= "힣" or ch.isascii() and ch.isalpha()).upper()


#: 이름을 가릴 때 쓰는 표시. '홍*동'·'홍○동'.
_MASKS = "*＊∗○●◯"


def masked_name_key(value: Any) -> str:
    """가린 이름 비교용: 한글·영문(대문자)과 가림 표시('*'로 통일)만 남긴다. '홍*동' → '홍*동', '홍 ○ 동' → '홍*동'."""
    text = unicodedata.normalize("NFC", str(value or ""))
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    return "".join("*" if ch in _MASKS else ch.upper() for ch in text
                   if ch in _MASKS or "가" <= ch <= "힣" or ch.isascii() and ch.isalpha())


def masked_name_matches(masked: str, full: str) -> bool:
    """가린 이름('홍*동')과 가리지 않은 이름('홍길동'): 길이가 같고 보이는 글자(2자 이상)가 모두 같으면 같은 이름으로 본다."""
    if "*" not in masked or "*" in full or len(masked) != len(full):
        return False
    shown = [(a, b) for a, b in zip(masked, full) if a != "*"]
    return len(shown) >= 2 and all(a == b for a, b in shown)


def parse_count(value: Any) -> tuple[int | None, bool]:
    """납입횟수 → (횟수, 읽음). 8·'8'·'8회'. 빈 칸은 (None, True), 읽을 수 없으면 (None, False)."""
    if value is None or value == "":
        return None, True
    if isinstance(value, bool):
        return None, False
    if isinstance(value, (int, float)):
        return (int(value), True) if float(value).is_integer() and value >= 0 else (None, False)
    match = re.fullmatch(r"\s*(\d{1,4})\s*(?:회|번|차)?\s*", str(value))
    return (int(match.group(1)), True) if match else (None, False)


def cohort_text(value: Any) -> str:
    """선정연도 → '2026'(네 자리 연도가 보이면). 없으면 글자 그대로, 빈 칸은 ''."""
    if value is None or value == "":
        return ""
    text = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value).strip()
    match = re.search(r"(?:19|20)\d{2}", text)
    return match.group(0) if match else text


def parse_amount(value: Any) -> tuple[int | None, bool]:
    """금액 → (원, 읽음). 빈 칸은 (None, True), 읽을 수 없으면 (None, False). '100,000원'·'₩100,000'·숫자 칸."""
    if value is None or value == "":
        return None, True
    if isinstance(value, bool):
        return None, False
    if isinstance(value, (int, float)):
        return (int(value), True) if float(value).is_integer() else (None, False)
    text = re.sub(r"[\s,원₩]|KRW", "", str(value)).lstrip("+")
    if text in ("", "-"):
        return None, True
    match = re.fullmatch(r"(-?\d+)(?:\.0+)?", text)
    return (int(match.group(1)), True) if match else (None, False)


_EXCEL_EPOCH = date(1899, 12, 30)


def parse_date(value: Any) -> tuple[date | None, bool]:
    """날짜 → (날짜, 읽음). '2026.12.03'·'2026-12-03 10:21'·'2026/12/3'·'20261203'·'2026년 12월 3일'·엑셀 날짜 수."""
    if value is None or value == "":
        return None, True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 20000 <= value <= 80000:
            return _EXCEL_EPOCH + timedelta(days=int(value)), True
        text = str(int(value)) if float(value).is_integer() else str(value)
    else:
        text = str(value).strip()
    match = re.match(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", text) or re.match(r"(\d{4})(\d{2})(\d{2})(?!\d)", text)
    if not match:
        return None, False
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3))), True
    except ValueError:
        return None, False


def normalize_birth(value: Any) -> str | None:
    """생년월일 → 'YYYY-MM-DD'. 8자리·6자리(30 이상은 19xx)·구분자·엑셀 날짜 수. 읽을 수 없으면 None."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 20000 <= value <= 80000:
        return (_EXCEL_EPOCH + timedelta(days=int(value))).isoformat()
    text = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
    digits = re.findall(r"\d+", text)
    if len(digits) >= 3:
        year, month, day = digits[0], digits[1], digits[2]
    else:
        joined = "".join(digits)
        if len(joined) == 8:
            year, month, day = joined[:4], joined[4:6], joined[6:8]
        elif len(joined) == 6:
            year, month, day = joined[:2], joined[2:4], joined[4:6]
        else:
            return None
    if len(year) == 2:
        year = ("19" if int(year) >= 30 else "20") + year
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def normalize_account(value: Any) -> str | None:
    """계좌번호 → 숫자(가린 자리는 '*'). 숫자가 6자리 미만이면 None."""
    if value is None or value == "":
        return None
    text = str(int(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
    kept = "".join(ch for ch in text if ch.isdigit() or ch == "*")
    return kept if sum(ch.isdigit() for ch in kept) >= 6 else None


def accounts_match(left: str | None, right: str | None) -> bool:
    """같은 길이에서 보이는 숫자가 모두 같으면 같은 계좌로 본다('*'는 가린 자리). 보이는 숫자가 서로 6자리 이상 겹쳐야 한다."""
    if not left or not right or len(left) != len(right):
        return False
    shared = 0
    for a, b in zip(left, right):
        if a == "*" or b == "*":
            continue
        if a != b:
            return False
        shared += 1
    return shared >= 6


def account_tail(account: str | None) -> str:
    """화면용 계좌 뒤 4자리('…1234'). 계좌번호 전체는 응답에 싣지 않는다."""
    return f"…{account[-4:]}" if account else ""


def normalize_region(value: Any) -> str | None:
    """명부 시군 → 정원 표의 시군 이름. '전주'·'전주시'·'전북특별자치도 전주시'를 같게 본다. 모르면 None."""
    text = re.sub(r"\s", "", str(value or ""))
    if not text:
        return None
    for region in REGIONS:
        if text == region or text == region[:-1] or text.endswith(region):
            return region
    return None


def period_of(day: date | None, month: str, due_day: int) -> str:
    """기간 나눔: 대상 월 1일~기준일 → in, 기준일 다음 날~말일 → after_due, 다른 달 → other_month. 날짜가 없으면 in."""
    if day is None:
        return PERIOD_IN
    year, mon = (int(part) for part in month.split("-"))
    if (day.year, day.month) != (year, mon):
        return PERIOD_OTHER_MONTH
    return PERIOD_IN if day.day <= due_day else PERIOD_AFTER_DUE


def ledger_period(day: date | None, month: str, due_day: int) -> str:
    """확인서 최종납입일 나눔: 대상 월 1일~기준일 → in, 기준일 뒤 → after_due, 대상 월 전 → before_month,
    대상 월 뒤 → after_month, 날짜 없음 → no_date."""
    if day is None:
        return PERIOD_NO_DATE
    year, mon = (int(part) for part in month.split("-"))
    if (day.year, day.month) < (year, mon):
        return PERIOD_BEFORE_MONTH
    if (day.year, day.month) > (year, mon):
        return PERIOD_AFTER_MONTH
    return PERIOD_IN if day.day <= due_day else PERIOD_AFTER_DUE


def won(amount: int) -> str:
    return f"{amount:,}원"


def month_day(day: date | None) -> str:
    return f"{day.month}월 {day.day}일" if day else "날짜 없음"


# ---------------------------------------------------------------- 머리글


@dataclass
class Table:
    """머리글을 찾은 표 하나."""

    format: str
    encoding: str | None
    sheet: str
    header_row: int
    columns: dict[str, int]
    headers: dict[str, str]
    rows: list[tuple[int, list[Any]]]
    header_keys: tuple[str, ...] = ()


def _match_header(cells: list[Any], aliases: dict[str, tuple[str, ...]]) -> tuple[dict[str, int], dict[str, str]]:
    columns: dict[str, int] = {}
    headers: dict[str, str] = {}
    ranks: dict[str, int] = {}
    for index, cell in enumerate(cells):
        if cell is None:
            continue
        key = header_key(cell)
        for fieldname, names in aliases.items():
            if key in names:
                rank = names.index(key)
                if fieldname not in columns or rank < ranks[fieldname]:
                    columns[fieldname], headers[fieldname], ranks[fieldname] = index, str(cell).strip(), rank
                break
    return columns, headers


def _required_ok(kind: str, columns: dict[str, int]) -> bool:
    if kind == "roster":
        return "name" in columns
    who = "name" in columns or "account" in columns
    return who and ("amount" in columns or "last_date" in columns)


def find_table(raw: dict[str, Any], kind: str) -> Table:
    """작업 프로세스가 돌려준 격자에서 머리글 줄을 찾는다(시트마다 앞 30행, 별칭과 맞는 칸이 가장 많은 줄).

    ``kind``: roster | deposits. 못 찾으면 ArrearsInputError(필요한 열 이름 안내).
    """
    aliases = ROSTER_ALIASES if kind == "roster" else DEPOSIT_ALIASES
    for sheet in raw.get("sheets") or []:
        rows = [(int(number), list(cells)) for number, cells in sheet.get("rows") or []]
        best: tuple[int, int, dict[str, int], dict[str, str]] | None = None
        for position, (_number, cells) in enumerate(rows[:HEADER_SCAN_ROWS]):
            columns, headers = _match_header(cells, aliases)
            if _required_ok(kind, columns) and (best is None or len(columns) > len(best[2])):
                best = (position, _number, columns, headers)
        if best is not None:
            position, number, columns, headers = best
            header_cells = rows[position][1]
            return Table(raw.get("format") or "", raw.get("encoding"), sheet.get("name") or "", number, columns, headers,
                         rows[position + 1:], tuple(header_key(cell) for cell in header_cells if cell is not None))
    if kind == "roster":
        raise ArrearsInputError("참여자 명부에서 '성명' 열을 찾지 못했습니다. 첫 줄(또는 제목 아래 줄)에 성명·생년월일·시군·읍면동·"
                                "적립계좌번호 같은 열 이름이 있는지 확인해 주세요.")
    raise ArrearsInputError("입금 내역에서 '입금액'과 '입금자명(또는 계좌번호)' 열을 찾지 못했습니다. 거래 내역이면 거래일자·입금액·"
                            "입금자명(의뢰인)·계좌번호, 적립금 내역 확인서면 이름(또는 청년납입계좌)·최종납입일·납입금액 같은 열 "
                            "이름이 있는지 확인해 주세요(실제 농협 양식은 도청 확인 전 가정값입니다).")


def deposit_kind(table: Table) -> str:
    """입금 파일 종류(내용으로 가림): '최종납입일' 열이 있으면 적립금 내역 확인서, 아니면 거래 내역."""
    if "last_date" in table.columns:
        return KIND_CONFIRMATION
    if "count" in table.columns:
        raise ArrearsInputError("적립금 내역 확인서로 보이지만 '최종납입일' 열을 찾지 못했습니다. 최종납입일 열이 있어야 대상 월 "
                                "납입을 가릴 수 있습니다.")
    return KIND_TRANSACTIONS


def _cell(cells: list[Any], columns: dict[str, int], fieldname: str) -> Any:
    index = columns.get(fieldname)
    return cells[index] if index is not None and index < len(cells) else None


# ---------------------------------------------------------------- 명부·입금 줄


@dataclass
class Deposit:
    row: int
    day: date | None
    amount: int | None
    name: str
    name_key: str
    account: str | None
    birth: str | None
    period: str = PERIOD_IN
    problem: str = ""  # 읽지 못한 까닭(있으면 세지 않는다)
    match: str = ""
    counted: bool = False
    name_differs: bool = False

    def view(self) -> dict[str, Any]:
        return {"row": self.row, "date": self.day.isoformat() if self.day else None, "amount": self.amount,
                "name": self.name, "account_tail": account_tail(self.account)}


@dataclass
class Person:
    row: int
    name: str
    name_key: str
    birth: str | None
    region: str | None
    region_text: str
    town: str
    account: str | None
    roster_no: str
    deposits: list[Deposit] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    ledgers: list[Ledger] = field(default_factory=list)


def read_roster(table: Table) -> tuple[list[Person], list[str]]:
    """명부 행 → 사람 목록과 명부 경고. 성명이 빈 줄은 빼고 경고한다."""
    people: list[Person] = []
    warnings: list[str] = []
    blank_names = 0
    for number, cells in table.rows:
        name = str(_cell(cells, table.columns, "name") or "").strip()
        if not name_key(name):
            if any(_cell(cells, table.columns, key) not in (None, "") for key in table.columns):
                blank_names += 1
            continue
        if any(word in name for word in _SUMMARY_WORDS):
            continue
        region_text = str(_cell(cells, table.columns, "region") or "").strip()
        people.append(Person(
            row=number, name=name, name_key=name_key(name), birth=normalize_birth(_cell(cells, table.columns, "birth")),
            region=normalize_region(region_text), region_text=region_text,
            town=str(_cell(cells, table.columns, "town") or "").strip(),
            account=normalize_account(_cell(cells, table.columns, "account")),
            roster_no=str(_cell(cells, table.columns, "roster_no") or "").strip(),
        ))
    if blank_names:
        warnings.append(f"명부에서 성명이 빈 줄 {blank_names}개는 뺐습니다.")
    accounts: dict[str, list[Person]] = {}
    for person in people:
        if person.account:
            accounts.setdefault(person.account, []).append(person)
    for same in accounts.values():
        if len(same) > 1:
            for person in same:
                person.review.append(f"명부에 같은 계좌번호가 {len(same)}명")
    identities: dict[tuple[str, str], list[Person]] = {}
    for person in people:
        if person.birth:
            identities.setdefault((person.name_key, person.birth), []).append(person)
    duplicates = [same for same in identities.values() if len(same) > 1]
    for same in duplicates:
        for person in same:
            person.review.append("명부에 같은 성명·생년월일이 두 번 이상")
    if duplicates:
        warnings.append(f"명부에 같은 성명·생년월일이 두 번 이상 나온 사람이 {len(duplicates)}명 있습니다.")
    unknown = sorted({p.region_text for p in people if "region" in table.columns and p.region is None and p.region_text})
    if unknown:
        warnings.append("명부의 시군 가운데 14개 시군에 없는 값이 있습니다: " + ", ".join(unknown[:5]))
    missing_region = sum(1 for p in people if "region" in table.columns and not p.region_text)
    if missing_region:
        warnings.append(f"명부에서 시군이 빈 사람이 {missing_region}명 있습니다(시군 역할 범위에서는 빠집니다).")
    return people, warnings


@dataclass
class DepositSummary:
    rows: int = 0
    counted: int = 0
    after_due: int = 0
    other_month: int = 0
    withdrawals: int = 0
    not_deposit: int = 0
    summary_rows: int = 0
    unreadable: int = 0
    out_of_scope: int = 0


def read_deposits(table: Table, month: str, due_day: int) -> tuple[list[Deposit], DepositSummary]:
    """입금 내역 행 → 입금 줄. 출금·0원·합계 줄은 세지 않고 개수만 남긴다."""
    deposits: list[Deposit] = []
    summary = DepositSummary()
    has_date = "date" in table.columns
    for number, cells in table.rows:
        mapped = [_cell(cells, table.columns, key) for key in table.columns]
        if all(value in (None, "") for value in mapped):
            continue
        summary.rows += 1
        name = str(_cell(cells, table.columns, "name") or "").strip()
        if any(word in " ".join(str(c) for c in cells if isinstance(c, str)) for word in _SUMMARY_WORDS) and not name_key(name):
            summary.summary_rows += 1
            continue
        if any(word in name for word in _SUMMARY_WORDS):
            summary.summary_rows += 1
            continue
        amount, amount_ok = parse_amount(_cell(cells, table.columns, "amount"))
        withdrawal, _ = parse_amount(_cell(cells, table.columns, "withdrawal"))
        day, day_ok = parse_date(_cell(cells, table.columns, "date")) if has_date else (None, True)
        deposit = Deposit(row=number, day=day, amount=amount, name=name, name_key=name_key(name),
                          account=normalize_account(_cell(cells, table.columns, "account")),
                          birth=normalize_birth(_cell(cells, table.columns, "birth")))
        if amount_ok and (amount is None or amount <= 0):
            if withdrawal and withdrawal > 0:
                summary.withdrawals += 1
            else:
                summary.not_deposit += 1
            continue
        if not amount_ok:
            deposit.problem = "금액을 읽을 수 없음"
        elif has_date and (day is None or not day_ok):
            deposit.problem = "날짜를 읽을 수 없음"
        elif not deposit.name_key and not deposit.account:
            deposit.problem = "입금자를 알 수 없음"
        if deposit.problem:
            summary.unreadable += 1
        else:
            deposit.period = period_of(day, month, due_day)
        deposits.append(deposit)
    return deposits, summary


# ---------------------------------------------------------------- 대조


@dataclass
class Unmatched:
    deposit: Deposit
    reason: str
    candidates: list[Person] = field(default_factory=list)


def _attach(deposit: Deposit, people: list[Person], by_name: dict[str, list[Person]],
            has_accounts: bool, has_births: bool) -> tuple[Person | None, str, Unmatched | None]:
    """입금 한 줄 → (사람, 맞춘 방법, 맞지 않음). 설계 표(design.md §5) 순서 그대로."""
    name_hits = by_name.get(deposit.name_key, []) if deposit.name_key else []
    if deposit.account and has_accounts:
        hits = [person for person in people if accounts_match(person.account, deposit.account)]
        if len(hits) > 1:
            narrowed = [person for person in hits if person.name_key == deposit.name_key]
            if len(narrowed) == 1:
                return narrowed[0], MATCH_ACCOUNT, None
            return None, "", Unmatched(deposit, f"계좌번호가 명부의 {len(hits)}명과 맞음", hits)
        if hits:
            return hits[0], MATCH_ACCOUNT, None
        if name_hits and any(person.account for person in name_hits):
            return None, "", Unmatched(deposit, "계좌번호가 명부와 다름(성명은 명부에 있음)", name_hits)
        if not name_hits:
            return None, "", Unmatched(deposit, "계좌번호가 명부에 없음")
        # 이름이 같은 사람의 명부에 계좌번호가 없다: 아래 성명 대조로 넘어간다.
    if deposit.birth and has_births and name_hits:
        both = [person for person in name_hits if person.birth == deposit.birth]
        if len(both) == 1:
            return both[0], MATCH_NAME_BIRTH, None
        if len(both) > 1:
            return None, "", Unmatched(deposit, f"명부에 같은 성명·생년월일이 {len(both)}명", both)
        if all(person.birth for person in name_hits):
            return None, "", Unmatched(deposit, "생년월일이 명부와 다름(성명은 명부에 있음)", name_hits)
    if len(name_hits) == 1:
        return name_hits[0], MATCH_NAME, None
    if len(name_hits) > 1:
        return None, "", Unmatched(deposit, f"동명이인(명부 {len(name_hits)}명)", name_hits)
    return None, "", Unmatched(deposit, "명부에 없는 이름" if deposit.name_key else "입금자를 알 수 없음")


def _in_scope(person: Person, region: str | None) -> bool:
    return region is None or person.region == region


def check(roster: Table | None, deposits_table: Table, *, month: str, due_day: int, region: str | None) -> dict[str, Any]:
    """명부와 입금 파일을 맞춘 결과(api/arrears.py가 그대로 응답에 싣는다). ``region``이 있으면 그 시군 사람만 남긴다.

    입금 파일이 적립금 내역 확인서면 명부 없이도 판정한다(``check_confirmation``). 거래 내역은 명부가 있어야 한다.
    """
    if deposit_kind(deposits_table) == KIND_CONFIRMATION:
        return check_confirmation(roster, deposits_table, month=month, due_day=due_day, region=region)
    if roster is None:
        raise ArrearsInputError(ROSTER_NEEDED)
    if region is not None and "region" not in roster.columns:
        raise ArrearsInputError("참여자 명부에 '시군' 열이 없어 시군별로 볼 수 없습니다. 도·청년허브센터 역할로 보거나 명부에 시군 열을 넣어 주세요.")
    people, roster_warnings = read_roster(roster)
    if not people:
        raise ArrearsInputError("참여자 명부에 사람이 없습니다. 머리글 아래에 성명이 있는 줄이 있는지 확인해 주세요.")
    rows, summary = read_deposits(deposits_table, month, due_day)
    by_name: dict[str, list[Person]] = {}
    for person in people:
        by_name.setdefault(person.name_key, []).append(person)
    has_accounts = any(person.account for person in people)
    has_births = any(person.birth for person in people)

    unmatched: list[Unmatched] = []
    for deposit in rows:
        person, how, missed = _attach(deposit, people, by_name, has_accounts, has_births)
        if deposit.problem:
            # 읽지 못한 줄은 세지 않는다. 누구 것인지 보이면 그 사람을 '확인 필요'로 둔다.
            target = [person] if person else (missed.candidates if missed else [])
            for candidate in target:
                candidate.review.append(f"읽지 못한 입금 줄 있음(행 {deposit.row}: {deposit.problem})")
            unmatched.append(Unmatched(deposit, deposit.problem, target))
            continue
        if missed is not None:
            for candidate in missed.candidates:
                candidate.review.append(f"{missed.reason} — 행 {deposit.row} 입금을 누구 것으로 볼지 확인")
            unmatched.append(missed)
            continue
        assert person is not None
        deposit.match = how
        deposit.counted = deposit.period == PERIOD_IN
        deposit.name_differs = bool(deposit.name_key) and deposit.name_key != person.name_key
        person.deposits.append(deposit)

    scoped = [person for person in people if _in_scope(person, region)]
    summary.out_of_scope = sum(len(p.deposits) for p in people if not _in_scope(p, region))
    shown_unmatched = [item for item in unmatched
                       if not item.candidates or any(_in_scope(p, region) for p in item.candidates)]
    summary.out_of_scope += len(unmatched) - len(shown_unmatched)
    summary.counted = sum(1 for p in scoped for d in p.deposits if d.counted)
    summary.after_due = sum(1 for p in scoped for d in p.deposits if d.period == PERIOD_AFTER_DUE)
    summary.other_month = sum(1 for p in scoped for d in p.deposits if d.period == PERIOD_OTHER_MONTH)

    loose = sum(1 for item in shown_unmatched if not item.candidates)
    participants = [_classify(person, due_day, loose) for person in scoped]
    region_rank = {name: index for index, name in enumerate(REGIONS)}
    participants.sort(key=lambda item: (STATUS_ORDER.index(item["status"]), region_rank.get(item["region"] or "", 99),
                                        item["town"], item["name"]))
    counts = {status: sum(1 for item in participants if item["status"] == status) for status in STATUS_ORDER}

    warnings: list[str] = []
    if shown_unmatched:
        warnings.append(f"명단과 맞지 않은 입금이 {len(shown_unmatched)}건 있습니다. 가족 명의 입금일 수 있으니 미납 안내 전에 확인하세요.")
    name_only = sum(1 for item in participants if MATCH_LABELS[MATCH_NAME] in item["match_label"])
    if name_only:
        warnings.append(f"계좌번호·생년월일 없이 성명만으로 맞춘 사람이 {name_only}명 있습니다(근거 '성명만 일치').")
    if summary.unreadable:
        warnings.append(f"입금 내역에서 읽지 못한 줄이 {summary.unreadable}개 있습니다(아래 '명단과 맞지 않은 입금').")
    if any(key in DEPOSIT_ALIASES["amount"] for key in roster.header_keys):
        warnings.append("참여자 명부 파일에 입금액 열이 있습니다. 명부와 입금 내역 파일을 바꿔 올리지 않았는지 확인하세요.")
    warnings.extend(roster_warnings)

    assumptions = [f"월 납입액 {won(MONTHLY_DEPOSIT)}(공고문 기준), 기준일 {due_day}일.",
                   "열 이름은 별칭으로 찾았습니다. 실제 농협 파일 양식은 도청 확인 전 가정값입니다."]
    if "date" not in deposits_table.columns:
        assumptions.append("입금 내역에 날짜 열이 없어 파일 전체를 대상 월 기준일까지의 입금으로 봤습니다.")
    return {
        "kind": KIND_TRANSACTIONS,
        "month": month,
        "due_day": due_day,
        "period": _period_view(month, due_day),
        "monthly_amount": MONTHLY_DEPOSIT,
        "roster": _roster_view(roster, len(people), len(scoped)),
        "deposits": {"kind": KIND_TRANSACTIONS, "format": deposits_table.format, "encoding": deposits_table.encoding,
                     "rows": summary.rows,
                     "counted": summary.counted, "after_due": summary.after_due, "other_month": summary.other_month,
                     "withdrawals": summary.withdrawals, "not_deposit": summary.not_deposit,
                     "summary_rows": summary.summary_rows, "unreadable": summary.unreadable,
                     "out_of_scope": summary.out_of_scope,
                     "columns": {key: deposits_table.headers[key] for key in DEPOSIT_ALIASES if key in deposits_table.headers},
                     "header_row": deposits_table.header_row},
        "summary": {**counts, "unmatched_deposits": len(shown_unmatched), "total": len(participants)},
        "warnings": warnings,
        "assumptions": assumptions,
        "participants": participants,
        "unmatched": [{**item.deposit.view(), "reason": item.reason} for item in sorted(shown_unmatched, key=lambda u: u.deposit.row)],
    }


def _classify(person: Person, due_day: int, loose_unmatched: int) -> dict[str, Any]:
    counted = [d for d in person.deposits if d.counted]
    paid = sum(d.amount or 0 for d in counted)
    notes: list[str] = []
    kinds = sorted({d.match for d in counted}, key=list(MATCH_LABELS).index)
    if len(counted) > 1:
        notes.append(f"{len(counted)}번에 나눠 입금(합계 {won(paid)})")
    if any(d.name_differs for d in counted):
        notes.append("입금자명이 명부 성명과 다름(가족 명의 입금 등)")
    for d in person.deposits:
        if d.period == PERIOD_AFTER_DUE:
            notes.append(f"기준일({due_day}일) 뒤 입금 {won(d.amount or 0)}({month_day(d.day)}) — 이번 확인에 세지 않음")
        elif d.period == PERIOD_OTHER_MONTH:
            notes.append(f"대상 월 밖 입금 {won(d.amount or 0)}({d.day.isoformat() if d.day else '날짜 없음'}) — 세지 않음")
    if person.review:
        status = STATUS_REVIEW
        notes = [*dict.fromkeys(person.review), *notes]
    elif paid == 0:
        status = STATUS_UNPAID
        if loose_unmatched:
            notes.append(f"누구 것인지 모르는 입금 {loose_unmatched}건이 있어 안내 전에 확인")
    elif paid == MONTHLY_DEPOSIT:
        status = STATUS_PAID
    else:
        status = STATUS_MISMATCH
    difference = paid - MONTHLY_DEPOSIT
    if status in (STATUS_MISMATCH, STATUS_REVIEW) and paid and difference:
        notes.insert(0, f"{'부족' if difference < 0 else '초과'} {won(abs(difference))}")
    match_label = " · ".join(MATCH_LABELS[kind] for kind in kinds)
    if MATCH_ACCOUNT in kinds and person.account:
        match_label = match_label.replace(MATCH_LABELS[MATCH_ACCOUNT], f"{MATCH_LABELS[MATCH_ACCOUNT]}({account_tail(person.account)})")
    return {
        "status": status,
        "status_label": STATUS_LABELS[status],
        "row": person.row,
        "name": person.name,
        "birth": person.birth,
        "region": person.region or person.region_text or None,
        "town": person.town,
        "roster_no": person.roster_no,
        "paid": paid,
        "difference": difference,
        "match": kinds[0] if len(kinds) == 1 else ("mixed" if kinds else None),
        "match_label": match_label,
        "deposits": [{**d.view(), "counted": d.counted, "period": d.period} for d in person.deposits],
        "notes": notes,
    }


def sheet_header(result: dict[str, Any]) -> tuple[str, ...]:
    """결과 종류에 맞는 엑셀 머리글(거래 내역 → SHEET_HEADER, 확인서 → SHEET_HEADER_CONFIRMATION)."""
    return SHEET_HEADER_CONFIRMATION if result.get("kind") == KIND_CONFIRMATION else SHEET_HEADER


def sheet_rows(result: dict[str, Any]) -> list[list[Any]]:
    """엑셀 한 시트의 행(sheet_header 순서). 연락처·계좌번호는 없다."""
    month = result["month"]
    if result.get("kind") == KIND_CONFIRMATION:
        return [[
            item["status_label"], item["name"], item["birth"] or "", item["region"] or "", item["town"], item["roster_no"],
            item.get("cohort") or "", month, _blank_none(item.get("count")), item.get("last_date") or "",
            _blank_none(item.get("amount")), item["difference"], item["match_label"], " / ".join(item["notes"]),
        ] for item in result["participants"]]
    return [[
        item["status_label"], item["name"], item["birth"] or "", item["region"] or "", item["town"], item["roster_no"],
        month, item["paid"], item["difference"], item["match_label"], " / ".join(item["notes"]),
    ] for item in result["participants"]]


def month_ok(value: str) -> bool:
    match = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", value or "")
    return bool(match) and 2020 <= int(match.group(1)) <= 2100


def _blank_none(value: Any) -> Any:
    return "" if value is None else value


def _period_view(month: str, due_day: int) -> dict[str, str]:
    year, mon = (int(part) for part in month.split("-"))
    return {"from": date(year, mon, 1).isoformat(),
            "to": date(year, mon, min(due_day, calendar.monthrange(year, mon)[1])).isoformat()}


def _roster_view(roster: Table, rows: int, in_scope: int) -> dict[str, Any]:
    return {"format": roster.format, "encoding": roster.encoding, "rows": rows, "in_scope": in_scope,
            "columns": {key: roster.headers[key] for key in ROSTER_ALIASES if key in roster.headers},
            "header_row": roster.header_row}


# ---------------------------------------------------------------- 적립금 내역 확인서(사람마다 한 줄)


@dataclass
class Ledger:
    """확인서 한 줄: 한 사람의 납입 요약(선정연도·시군·이름·계좌·납입횟수·최종납입일·납입금액)."""

    row: int
    name: str
    name_key: str
    mask_key: str
    account: str | None
    birth: str | None
    region: str | None
    region_text: str
    cohort: str
    count: int | None
    last_date: date | None
    amount: int | None
    period: str = PERIOD_NO_DATE
    problems: list[str] = field(default_factory=list)
    match: str = ""

    @property
    def masked(self) -> bool:
        return "*" in self.mask_key

    def view(self) -> dict[str, Any]:
        return {"row": self.row, "date": self.last_date.isoformat() if self.last_date else None, "amount": self.amount,
                "name": self.name, "account_tail": account_tail(self.account)}


def read_ledgers(table: Table, month: str, due_day: int) -> tuple[list[Ledger], int]:
    """확인서 행 → 사람별 줄과 합계 줄 개수. 읽지 못한 칸은 그 줄의 문제로 남긴다(그 사람은 '확인 필요')."""
    ledgers: list[Ledger] = []
    summary_rows = 0
    for number, cells in table.rows:
        if all(_cell(cells, table.columns, key) in (None, "") for key in table.columns):
            continue
        name = str(_cell(cells, table.columns, "name") or "").strip()
        texts = " ".join(str(c) for c in cells if isinstance(c, str))
        if any(word in name for word in _SUMMARY_WORDS) or (
                not name_key(name) and any(word in texts for word in _SUMMARY_WORDS)):
            summary_rows += 1
            continue
        region_text = str(_cell(cells, table.columns, "region") or "").strip()
        last_date, date_ok = parse_date(_cell(cells, table.columns, "last_date"))
        amount, amount_ok = parse_amount(_cell(cells, table.columns, "amount"))
        count, count_ok = parse_count(_cell(cells, table.columns, "count"))
        ledger = Ledger(row=number, name=name, name_key=name_key(name), mask_key=masked_name_key(name),
                        account=normalize_account(_cell(cells, table.columns, "account")),
                        birth=normalize_birth(_cell(cells, table.columns, "birth")),
                        region=normalize_region(region_text), region_text=region_text,
                        cohort=cohort_text(_cell(cells, table.columns, "cohort")),
                        count=count, last_date=last_date, amount=amount)
        if not date_ok:
            ledger.problems.append("최종납입일을 읽을 수 없음")
        if not amount_ok:
            ledger.problems.append("납입금액을 읽을 수 없음")
        if not count_ok:
            ledger.problems.append("납입횟수를 읽을 수 없음")
        if not ledger.name_key and not ledger.account:
            ledger.problems.append("이름·계좌번호가 없어 누구인지 알 수 없음")
        ledger.period = ledger_period(last_date, month, due_day)
        ledgers.append(ledger)
    return ledgers, summary_rows


class _RosterIndex:
    """명부 찾기용 색인: 계좌번호(그대로) · 성명 · 가린 성명(길이·첫 글자·끝 글자)."""

    def __init__(self, people: list[Person]) -> None:
        self.people = people
        self.by_account: dict[str, list[Person]] = {}
        self.masked_accounts = [person for person in people if person.account and "*" in person.account]
        self.by_name: dict[str, list[Person]] = {}
        self.by_shape: dict[tuple[int, str, str], list[Person]] = {}
        for person in people:
            if person.account and "*" not in person.account:
                self.by_account.setdefault(person.account, []).append(person)
            self.by_name.setdefault(person.name_key, []).append(person)
            key = masked_name_key(person.name)
            if key and "*" not in key:
                self.by_shape.setdefault((len(key), key[0], key[-1]), []).append(person)
        self.has_accounts = any(person.account for person in people)
        self.has_births = any(person.birth for person in people)

    def accounts(self, account: str) -> list[Person]:
        if "*" in account:
            return [person for person in self.people if accounts_match(person.account, account)]
        exact = [person for person in self.by_account.get(account, []) if accounts_match(person.account, account)]
        return exact + [person for person in self.masked_accounts if accounts_match(person.account, account)]

    def names(self, ledger: Ledger) -> list[Person]:
        if not ledger.masked:
            return list(self.by_name.get(ledger.name_key, [])) if ledger.name_key else []
        key = ledger.mask_key
        if key[0] != "*" and key[-1] != "*":
            pool = self.by_shape.get((len(key), key[0], key[-1]), [])
        else:
            pool = [person for (length, _first, _last), same in self.by_shape.items() if length == len(key) for person in same]
        return [person for person in pool if masked_name_matches(key, masked_name_key(person.name))]


def _attach_ledger(ledger: Ledger, index: _RosterIndex) -> tuple[Person | None, str, str, list[Person]]:
    """확인서 한 줄 → (사람, 맞춘 방법, 맞지 않은 까닭, 후보). 계좌번호 → 성명+생년월일 → 성명(가린 성명 포함).

    확인서와 명부에 모두 시군이 있으면 성명 후보를 같은 시군으로 좁힌다(다른 시군의 동명이인).
    """
    name_hits = [person for person in index.names(ledger)
                 if not ledger.region or not person.region or person.region == ledger.region]
    how_name = MATCH_MASKED if ledger.masked else MATCH_NAME
    if ledger.account and index.has_accounts:
        hits = index.accounts(ledger.account)
        if len(hits) > 1:
            narrowed = [person for person in hits if any(person is other for other in name_hits)]
            if len(narrowed) == 1:
                return narrowed[0], MATCH_ACCOUNT, "", []
            return None, "", f"계좌번호가 명부의 {len(hits)}명과 맞음", hits
        if hits:
            return hits[0], MATCH_ACCOUNT, "", []
        if name_hits and any(person.account for person in name_hits):
            return None, "", "계좌번호가 명부와 다름(성명은 명부에 있음)", name_hits
        if not name_hits:
            return None, "", "계좌번호가 명부에 없음", []
    if ledger.birth and index.has_births and name_hits:
        both = [person for person in name_hits if person.birth == ledger.birth]
        if len(both) == 1:
            return both[0], MATCH_NAME_BIRTH, "", []
        if len(both) > 1:
            return None, "", f"명부에 같은 성명·생년월일이 {len(both)}명", both
        if all(person.birth for person in name_hits):
            return None, "", "생년월일이 명부와 다름(성명은 명부에 있음)", name_hits
    if len(name_hits) == 1:
        return name_hits[0], how_name, "", []
    if len(name_hits) > 1:
        reason = f"가린 성명과 맞는 사람이 명부에 {len(name_hits)}명" if ledger.masked else f"동명이인(명부 {len(name_hits)}명)"
        return None, "", reason, name_hits
    return None, "", "명부에 없는 이름" if ledger.name_key else "누구인지 알 수 없음", []


def check_confirmation(roster: Table | None, table: Table, *, month: str, due_day: int,
                       region: str | None) -> dict[str, Any]:
    """적립금 내역 확인서(사람마다 한 줄)로 대상 월 납입을 가린다(12-17 사용자 결정).

    - 명부가 없으면 확인서의 사람이 곧 명단이다. 명부가 있으면 확인서 줄을 명부 사람에게 붙이고, 확인서에 없는 명부 인원은
      '확인 필요'로 둔다.
    - 이번 달 납입은 최종납입일로 가린다: 대상 월 1일~기준일 → 납입(납입금액이 월 납입액과 다르면 금액 차이), 기준일 뒤·대상 월 전
      → 미납, 대상 월 뒤 → 확인 필요(이 파일로 알 수 없음).
    - 납입횟수는 판정에 쓰지 않는다. 같은 선정연도에서 가장 많은 횟수보다 적으면 '이전 달 미납 의심' 메모만 단다.
    """
    ledgers, summary_rows = read_ledgers(table, month, due_day)
    if not ledgers:
        raise ArrearsInputError("적립금 내역 확인서에 사람이 없습니다. 머리글 아래에 이름(또는 계좌번호)이 있는 줄이 있는지 확인해 주세요.")
    unmatched: list[tuple[Ledger, str, list[Person]]] = []
    roster_warnings: list[str] = []
    if roster is None:
        if region is not None and "region" not in table.columns:
            raise ArrearsInputError("적립금 내역 확인서에 '시군' 열이 없어 시군별로 볼 수 없습니다. 도·청년허브센터 역할로 보거나 "
                                    "시군 열이 있는 참여자 명부를 함께 올려 주세요.")
        people: list[Person] = []
        for ledger in ledgers:
            if not ledger.name_key and not ledger.account:
                unmatched.append((ledger, "이름·계좌번호가 없어 누구인지 알 수 없음", []))
                continue
            person = Person(row=ledger.row, name=ledger.name, name_key=ledger.name_key, birth=ledger.birth,
                            region=ledger.region, region_text=ledger.region_text, town="", account=ledger.account,
                            roster_no="")
            ledger.match = MATCH_LEDGER
            person.ledgers.append(ledger)
            people.append(person)
        same_account: dict[str, list[Person]] = {}
        for person in people:
            if person.account:
                same_account.setdefault(person.account, []).append(person)
        for same in same_account.values():
            if len(same) > 1:
                for person in same:
                    person.review.append(f"확인서에 같은 계좌번호가 {len(same)}줄")
        if "region" in table.columns:
            unknown = sorted({p.region_text for p in people if p.region is None and p.region_text})
            if unknown:
                roster_warnings.append("확인서의 시군 가운데 14개 시군에 없는 값이 있습니다: " + ", ".join(unknown[:5]))
            missing_region = sum(1 for p in people if not p.region_text)
            if missing_region:
                roster_warnings.append(f"확인서에서 시군이 빈 사람이 {missing_region}명 있습니다(시군 역할 범위에서는 빠집니다).")
    else:
        if region is not None and "region" not in roster.columns:
            raise ArrearsInputError("참여자 명부에 '시군' 열이 없어 시군별로 볼 수 없습니다. 도·청년허브센터 역할로 보거나 명부에 시군 열을 넣어 주세요.")
        people, roster_warnings = read_roster(roster)
        if not people:
            raise ArrearsInputError("참여자 명부에 사람이 없습니다. 머리글 아래에 성명이 있는 줄이 있는지 확인해 주세요.")
        index = _RosterIndex(people)
        for ledger in ledgers:
            person, how, reason, candidates = _attach_ledger(ledger, index)
            if person is None:
                for candidate in candidates:
                    candidate.review.append(f"{reason} — 확인서 행 {ledger.row}을 누구 것으로 볼지 확인")
                unmatched.append((ledger, reason, candidates))
                continue
            ledger.match = how
            person.ledgers.append(ledger)

    cohort_max: dict[str, int] = {}
    for ledger in ledgers:
        if ledger.count is not None:
            cohort_max[ledger.cohort] = max(cohort_max.get(ledger.cohort, 0), ledger.count)

    scoped = [person for person in people if _in_scope(person, region)]

    def shown(item: tuple[Ledger, str, list[Person]]) -> bool:
        ledger, _reason, candidates = item
        if candidates:
            return any(_in_scope(person, region) for person in candidates)
        return region is None or ledger.region is None or ledger.region == region

    shown_unmatched = [item for item in unmatched if shown(item)]
    loose = sum(1 for _ledger, _reason, candidates in shown_unmatched if not candidates)
    # 맞지 않은 확인서 줄의 후보로 이미 '확인 필요'인 사람은 '확인서에서 찾지 못함'으로 또 적지 않는다.
    pointed = {id(person) for _ledger, _reason, candidates in unmatched for person in candidates}
    participants = [_classify_ledger(person, due_day, cohort_max, "amount" in table.columns,
                                     roster is not None and id(person) not in pointed, loose)
                    for person in scoped]
    region_rank = {name: index for index, name in enumerate(REGIONS)}
    participants.sort(key=lambda item: (STATUS_ORDER.index(item["status"]), region_rank.get(item["region"] or "", 99),
                                        item["town"], item["name"]))
    counts = {status: sum(1 for item in participants if item["status"] == status) for status in STATUS_ORDER}

    scoped_ledgers = [ledger for person in scoped for ledger in person.ledgers]
    out_of_scope = sum(len(person.ledgers) for person in people if not _in_scope(person, region))
    out_of_scope += len(unmatched) - len(shown_unmatched)

    def periods(kind: str) -> int:
        return sum(1 for ledger in scoped_ledgers if ledger.period == kind)

    warnings: list[str] = []
    if shown_unmatched:
        warnings.append(f"명단과 맞지 않은 확인서 줄이 {len(shown_unmatched)}개 있습니다. 미납 안내 전에 확인하세요.")
    not_found = sum(1 for person in scoped if not person.ledgers and id(person) not in pointed)
    if roster is not None and not_found:
        warnings.append(f"확인서에서 찾지 못한 명부 인원이 {not_found}명 있습니다('확인 필요').")
    if periods(PERIOD_AFTER_MONTH):
        warnings.append(f"최종납입일이 대상 월보다 뒤인 사람이 {periods(PERIOD_AFTER_MONTH)}명 있습니다. 대상 월을 맞게 골랐는지 확인하세요.")
    short = sum(1 for item in participants if any("이전 달 미납 의심" in note for note in item["notes"]))
    if short:
        warnings.append(f"납입횟수가 같은 선정연도에서 가장 많은 횟수보다 적은 사람이 {short}명 있습니다"
                        "(이전 달 미납 의심, '확인할 점' 메모).")
    masked = sum(1 for ledger in scoped_ledgers if ledger.masked)
    if masked and roster is None:
        warnings.append(f"확인서 이름 {masked}개가 가려져 있습니다(예: 홍*동). 참여자 명부를 함께 올리면 명부 성명으로 맞춥니다.")
    masked_matches = sum(1 for ledger in scoped_ledgers if ledger.match == MATCH_MASKED)
    if masked_matches:
        warnings.append(f"계좌번호 없이 가린 성명으로 맞춘 사람이 {masked_matches}명 있습니다(근거 '가린 성명 일치').")
    unreadable = sum(1 for ledger in ledgers if ledger.problems)
    if unreadable:
        warnings.append(f"확인서에서 읽지 못한 칸이 있는 줄이 {unreadable}개 있습니다('확인 필요').")
    if roster is not None and any(key in DEPOSIT_ALIASES["amount"] for key in roster.header_keys):
        warnings.append("참여자 명부 파일에 입금액 열이 있습니다. 명부와 입금 파일을 바꿔 올리지 않았는지 확인하세요.")
    warnings.extend(roster_warnings)

    assumptions = [f"월 납입액 {won(MONTHLY_DEPOSIT)}(공고문 기준), 기준일 {due_day}일.",
                   "적립금 내역 확인서(사람마다 한 줄)로 읽었습니다. 최종납입일이 대상 월 1일~기준일 안이면 이번 달 납입으로 봅니다.",
                   "납입금액은 월 납입액으로 봅니다(납입횟수 × 월 납입액과 같으면 누계로 봅니다).",
                   "납입횟수는 판정에 쓰지 않고, 같은 선정연도에서 가장 많은 횟수보다 적으면 메모로만 알립니다.",
                   "열 이름은 별칭으로 찾았습니다. 확인서 양식은 12-17 도청 예시 기준이고, 열의 뜻은 도청 확인 전 가정값입니다."]
    if roster is None:
        assumptions.insert(1, "참여자 명단은 확인서에 있는 사람으로 정했습니다(명부를 함께 올리면 확인서에 없는 명부 인원도 찾습니다).")
    if "amount" not in table.columns:
        assumptions.append("확인서에 납입금액 열이 없어 금액은 확인하지 않았습니다.")
    if "count" not in table.columns:
        assumptions.append("확인서에 납입횟수 열이 없어 이전 달 미납 의심 메모는 만들지 않았습니다.")
    return {
        "kind": KIND_CONFIRMATION,
        "month": month,
        "due_day": due_day,
        "period": _period_view(month, due_day),
        "monthly_amount": MONTHLY_DEPOSIT,
        "roster": None if roster is None else _roster_view(roster, len(people), len(scoped)),
        "deposits": {"kind": KIND_CONFIRMATION, "format": table.format, "encoding": table.encoding, "rows": len(ledgers),
                     "counted": periods(PERIOD_IN), "after_due": periods(PERIOD_AFTER_DUE),
                     "other_month": periods(PERIOD_BEFORE_MONTH) + periods(PERIOD_AFTER_MONTH),
                     "before_month": periods(PERIOD_BEFORE_MONTH), "after_month": periods(PERIOD_AFTER_MONTH),
                     "no_date": periods(PERIOD_NO_DATE), "withdrawals": 0, "not_deposit": 0, "summary_rows": summary_rows,
                     "unreadable": unreadable, "out_of_scope": out_of_scope,
                     "columns": {key: table.headers[key] for key in DEPOSIT_ALIASES if key in table.headers},
                     "header_row": table.header_row},
        "summary": {**counts, "unmatched_deposits": len(shown_unmatched), "total": len(participants)},
        "warnings": warnings,
        "assumptions": assumptions,
        "participants": participants,
        "unmatched": [{**ledger.view(), "reason": reason}
                      for ledger, reason, _candidates in sorted(shown_unmatched, key=lambda item: item[0].row)],
    }


def _classify_ledger(person: Person, due_day: int, cohort_max: dict[str, int], has_amount: bool, not_found_note: bool,
                     loose_unmatched: int) -> dict[str, Any]:
    notes: list[str] = []
    review = list(person.review)
    ledger = person.ledgers[0] if person.ledgers else None
    if ledger is None and (not_found_note or not review):
        review.append("확인서에서 찾지 못함(계좌번호·성명)")
    elif len(person.ledgers) > 1:
        rows = ", ".join(str(item.row) for item in person.ledgers)
        review.append(f"확인서에 이 사람으로 보이는 줄이 {len(person.ledgers)}개(행 {rows})")
    paid = 0
    status = STATUS_REVIEW
    if ledger is not None:
        review.extend(ledger.problems)
        best = cohort_max.get(ledger.cohort)
        if ledger.count and best and ledger.count < best:  # 0회는 아래 '납입 기록 없음'이 말한다
            group = f"선정연도 {ledger.cohort}" if ledger.cohort else "확인서"
            notes.append(f"납입횟수 {ledger.count}회 — {group} 최다 {best}회보다 {best - ledger.count}회 적음(이전 달 미납 의심)")
        day = ledger.last_date
        if ledger.period == PERIOD_NO_DATE:
            if "최종납입일을 읽을 수 없음" in ledger.problems:
                pass  # 읽지 못한 까닭은 위 review에 이미 있다
            elif not ledger.count:
                status = STATUS_UNPAID
                notes.insert(0, "납입 기록 없음(최종납입일 빈 칸)")
            else:
                review.append("최종납입일이 비어 있음(납입횟수는 있음)")
        elif ledger.period == PERIOD_IN:
            amount = ledger.amount
            if amount is None:
                if has_amount:
                    review.append("납입금액이 비어 있음")
                else:
                    status, paid = STATUS_PAID, MONTHLY_DEPOSIT
            elif amount == MONTHLY_DEPOSIT:
                status, paid = STATUS_PAID, amount
            elif ledger.count and ledger.count > 1 and amount == ledger.count * MONTHLY_DEPOSIT:
                status, paid = STATUS_PAID, MONTHLY_DEPOSIT
                notes.append(f"납입금액 {won(amount)}을 누계(납입횟수 {ledger.count}회 × {won(MONTHLY_DEPOSIT)})로 봄")
            elif amount > 0:
                status, paid = STATUS_MISMATCH, amount
            else:
                review.append("납입금액이 0원 이하")
        elif ledger.period == PERIOD_AFTER_DUE:
            status = STATUS_UNPAID
            notes.insert(0, f"기준일({due_day}일) 뒤 납입({month_day(day)}) — 이번 확인에 세지 않음")
        elif ledger.period == PERIOD_BEFORE_MONTH:
            status = STATUS_UNPAID
            notes.insert(0, f"최종납입일 {day.isoformat() if day else ''} — 대상 월 납입 없음")
        else:
            review.append(f"최종납입일({day.isoformat() if day else ''})이 대상 월 뒤라 이 확인서로는 대상 월 납입을 알 수 없음")
    if review:
        status = STATUS_REVIEW
        notes = [*dict.fromkeys(review), *notes]
    elif status == STATUS_UNPAID and loose_unmatched:
        notes.append(f"누구 것인지 모르는 확인서 줄 {loose_unmatched}개가 있어 안내 전에 확인")
    difference = paid - MONTHLY_DEPOSIT
    if status in (STATUS_MISMATCH, STATUS_REVIEW) and paid and difference:
        notes.insert(0, f"{'부족' if difference < 0 else '초과'} {won(abs(difference))}")
    match_label = MATCH_LABELS[ledger.match] if ledger is not None and ledger.match else ""
    if match_label and ledger is not None and ledger.match in (MATCH_ACCOUNT, MATCH_LEDGER) and ledger.account:
        match_label = f"{match_label}({account_tail(ledger.account)})"
    return {
        "status": status,
        "status_label": STATUS_LABELS[status],
        "row": person.row,
        "name": person.name,
        "birth": person.birth,
        "region": person.region or person.region_text or None,
        "town": person.town,
        "roster_no": person.roster_no,
        "paid": paid,
        "difference": difference,
        "match": ledger.match if ledger is not None and ledger.match else None,
        "match_label": match_label,
        "deposits": [{**item.view(), "counted": bool(paid) and item.period == PERIOD_IN, "period": item.period}
                     for item in person.ledgers],
        "notes": notes,
        "cohort": ledger.cohort or None if ledger is not None else None,
        "count": ledger.count if ledger is not None else None,
        "last_date": ledger.last_date.isoformat() if ledger is not None and ledger.last_date else None,
        "amount": ledger.amount if ledger is not None else None,
    }
