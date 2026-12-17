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
MATCH_LABELS = {MATCH_ACCOUNT: "계좌번호 일치", MATCH_NAME_BIRTH: "성명·생년월일 일치", MATCH_NAME: "성명만 일치"}

PERIOD_IN = "in"
PERIOD_AFTER_DUE = "after_due"
PERIOD_OTHER_MONTH = "other_month"

#: 입금 내역 머리글 별칭(앞이 우선). 실제 농협 양식은 도청 확인 전이라 가정값이다.
DEPOSIT_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("입금일자", "입금일", "거래일자", "거래일", "거래일시", "일자", "날짜"),
    "amount": ("입금액", "입금금액", "맡기신금액", "납입액", "납입금액", "입금", "금액"),
    "withdrawal": ("출금액", "출금금액", "찾으신금액", "지급액", "출금"),
    "name": ("입금자명", "입금자", "의뢰인", "의뢰인명", "보낸분", "송금인", "입금인", "거래기록사항", "기록사항",
             "성명", "이름", "고객명"),
    "account": ("적립계좌번호", "계좌번호", "적립계좌", "입금계좌번호", "계좌"),
    "birth": ("생년월일", "생일"),
}
#: 참여자 명부 머리글 별칭.
ROSTER_ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("성명", "이름", "참여자명", "가입자명", "고객명"),
    "birth": ("생년월일", "생일"),
    "region": ("시군", "시군명", "거주시군", "지역"),
    "town": ("읍면동", "행정동"),
    "account": ("적립계좌번호", "적립계좌", "계좌번호", "계좌"),
    "roster_no": ("신청번호", "관리번호"),
}
DEPOSIT_FIELD_LABELS = {"date": "입금일", "amount": "입금액", "withdrawal": "출금액", "name": "입금자", "account": "계좌번호",
                        "birth": "생년월일"}
ROSTER_FIELD_LABELS = {"name": "성명", "birth": "생년월일", "region": "시군", "town": "읍면동", "account": "적립계좌번호",
                       "roster_no": "명부 번호"}
HEADER_SCAN_ROWS = 30
#: 합계 줄 표시. 그 줄은 입금으로 세지 않는다.
_SUMMARY_WORDS = ("합계", "총계", "소계", "누계")

SHEET_HEADER = ("상태", "성명", "생년월일", "시군", "읍면동", "명부 번호", "대상 월", "기준일까지 입금액", "월 납입액과 차이",
                "맞춘 근거", "확인할 점")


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
    return "amount" in columns and ("name" in columns or "account" in columns)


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
    raise ArrearsInputError("입금 내역에서 '입금액'과 '입금자명(또는 계좌번호)' 열을 찾지 못했습니다. 열 이름이 거래일자·입금액·"
                            "입금자명(의뢰인)·계좌번호 같은지 확인해 주세요(실제 농협 양식은 도청 확인 전 가정값입니다).")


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


def check(roster: Table, deposits_table: Table, *, month: str, due_day: int, region: str | None) -> dict[str, Any]:
    """명부와 입금 내역을 맞춘 결과(api/arrears.py가 그대로 응답에 싣는다). ``region``이 있으면 그 시군 사람만 남긴다."""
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
    year, mon = (int(part) for part in month.split("-"))
    return {
        "month": month,
        "due_day": due_day,
        "period": {"from": date(year, mon, 1).isoformat(),
                   "to": date(year, mon, min(due_day, calendar.monthrange(year, mon)[1])).isoformat()},
        "monthly_amount": MONTHLY_DEPOSIT,
        "roster": {"format": roster.format, "encoding": roster.encoding, "rows": len(people), "in_scope": len(scoped),
                   "columns": {key: roster.headers[key] for key in ROSTER_ALIASES if key in roster.headers},
                   "header_row": roster.header_row},
        "deposits": {"format": deposits_table.format, "encoding": deposits_table.encoding, "rows": summary.rows,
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


def sheet_rows(result: dict[str, Any]) -> list[list[Any]]:
    """엑셀 한 시트의 행(SHEET_HEADER 순서). 연락처·계좌번호는 없다."""
    month = result["month"]
    return [[
        item["status_label"], item["name"], item["birth"] or "", item["region"] or "", item["town"], item["roster_no"],
        month, item["paid"], item["difference"], item["match_label"], " / ".join(item["notes"]),
    ] for item in result["participants"]]


def month_ok(value: str) -> bool:
    match = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", value or "")
    return bool(match) and 2020 <= int(match.group(1)) <= 2100
