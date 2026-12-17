"""적립금 납입 확인(묶음 B4) 시연·개발용 합성 파일 생성기.

모든 값은 가상이다: 실제 사람이 아닌 이름, 999로 시작하는 계좌번호, 가상 시군 담당 명부. 실제 은행 파일·명부를 쓰지 않는다.
출력은 git이 무시하는 `demo/fixtures/samples/arrears/`에 둔다(커밋하지 않음).

    python -m demo.fixtures.make_arrears_samples            # 2026-12, 기준일 15일
    python -m demo.fixtures.make_arrears_samples --month 2027-01 --out /tmp/arrears

만드는 것
- 참여자명부_가상.xlsx / .csv: 20명(전주시 8, 군산시 6, 익산시 6). 성명·생년월일·시군·읍면동·적립계좌번호(+ 신청번호).
- 입금내역_<월>_계좌별_가상.xlsx / .csv(cp949): 농협 계좌별 일괄 자료를 가정한 표(제목 줄 + 머리글). 계좌번호로 맞춘다.
- 입금내역_<월>_통장거래_가상.csv: 한 통장 거래내역을 가정한 표(의뢰인 이름만, 계좌번호 없음). 성명으로 맞춘다.
- 입금내역_<월>_인쇄본_가상.pdf: 같은 자료를 인쇄한 모양의 PDF. 지금은 '사진·PDF 판독은 개발 중' 안내를 보이는 데 쓴다.
- README.txt: 파일 조합·역할별로 나와야 하는 결과(이 생성기가 실제 대조 코드로 계산해 적는다).
"""
from __future__ import annotations

import argparse
import calendar
import csv
import io
from dataclasses import dataclass
from pathlib import Path

from demo.backend.arrears_files import read_table
from demo.backend.rules import arrears as rules
from demo.backend.xlsx_sheet import build_xlsx

ROOT = Path(__file__).resolve().parent / "samples" / "arrears"


@dataclass(frozen=True)
class Member:
    no: str
    name: str
    birth: str
    region: str
    town: str
    account: str


MEMBERS = (
    Member("P01", "김가람", "1998-06-15", "전주시", "효자동", "999-1001-0001-01"),
    Member("P02", "이나래", "1997-01-02", "전주시", "삼천동", "999-1001-0002-01"),
    Member("P03", "박다솜", "1999-03-04", "전주시", "서신동", "999-1001-0003-01"),
    Member("P04", "최라온", "2000-05-06", "전주시", "인후동", "999-1001-0004-01"),
    Member("P05", "정마루", "1996-07-08", "전주시", "송천동", "999-1001-0005-01"),
    Member("P06", "강바다", "1995-09-10", "전주시", "평화동", "999-1001-0006-01"),
    Member("P07", "조새벽", "2001-11-12", "전주시", "우아동", "999-1001-0007-01"),
    Member("P08", "윤아라", "1994-12-13", "전주시", "효자동", "999-1001-0008-01"),
    Member("P09", "장보람", "1993-02-14", "군산시", "나운동", "999-1002-0009-01"),
    Member("P10", "임솔빛", "1992-04-16", "군산시", "수송동", "999-1002-0010-01"),
    Member("P11", "한여울", "1998-08-18", "군산시", "조촌동", "999-1002-0011-01"),
    Member("P12", "오하람", "1999-10-20", "군산시", "미성동", "999-1002-0012-01"),
    Member("P13", "서이든", "2002-01-22", "군산시", "소룡동", "999-1002-0013-01"),
    Member("P14", "신은솔", "1991-03-24", "군산시", "나운동", "999-1002-0014-01"),
    Member("P15", "권초롱", "1997-05-26", "익산시", "영등동", "999-1003-0015-01"),
    Member("P16", "황푸름", "1996-07-28", "익산시", "모현동", "999-1003-0016-01"),
    Member("P17", "안하늘", "1995-09-30", "익산시", "어양동", "999-1003-0017-01"),
    Member("P18", "이나래", "2003-11-01", "익산시", "부송동", "999-1003-0018-01"),  # P02와 동명이인
    Member("P19", "송다온", "1990-12-03", "익산시", "마동", "999-1003-0019-01"),
    Member("P20", "유가온", "1989-02-05", "익산시", "남중동", "999-1003-0020-01"),
)


def _member(no: str) -> Member:
    return next(member for member in MEMBERS if member.no == no)


def deposits(month: str) -> list[tuple[str, str, str, int]]:
    """(날짜, 계좌번호, 입금자명, 금액). 경우: 미납 P03·P10, 부족 P05, 초과 P16, 나눠 입금 P07, 가족 명의 P12,
    기준일 뒤 P08, 계좌번호 다름 P14, 다른 달만 P20, 명부에 없는 입금 1건."""
    year, mon = (int(part) for part in month.split("-"))
    prev_year, prev_mon = (year, mon - 1) if mon > 1 else (year - 1, 12)
    prev_last = calendar.monthrange(prev_year, prev_mon)[1]

    def day(d: int) -> str:
        return f"{year}.{mon:02d}.{d:02d}"

    rows: list[tuple[str, str, str, int]] = []
    plain = ["P01", "P02", "P04", "P06", "P09", "P11", "P13", "P15", "P17", "P18", "P19"]
    for index, no in enumerate(plain):
        member = _member(no)
        rows.append((day(1 + index), member.account, member.name, 100_000))
    rows += [
        (day(5), _member("P05").account, _member("P05").name, 50_000),
        (day(6), _member("P16").account, _member("P16").name, 150_000),
        (day(3), _member("P07").account, _member("P07").name, 50_000),
        (day(12), _member("P07").account, _member("P07").name, 50_000),
        (day(9), _member("P12").account, "오부모", 100_000),
        (day(17), _member("P08").account, _member("P08").name, 100_000),
        (day(8), "999-1002-0014-99", _member("P14").name, 100_000),
        (f"{prev_year}.{prev_mon:02d}.{prev_last:02d}", _member("P20").account, _member("P20").name, 100_000),
        (day(10), "999-9999-0000-01", "나모름", 100_000),
    ]
    return sorted(rows)


def _csv(rows: list[list[object]], encoding: str) -> bytes:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)
    return buffer.getvalue().encode(encoding)


def _xlsx(title: str, rows: list[list[object]]) -> bytes:
    width = max(len(row) for row in rows)
    padded = [list(row) + [""] * (width - len(row)) for row in rows]
    return build_xlsx(title, padded[0], padded[1:])


def roster_rows() -> list[list[object]]:
    header = ["신청번호", "성명", "생년월일", "시군", "읍면동", "적립계좌번호"]
    return [["두배적금 참여자 명부(가상 자료 · 시연용)"], header,
            *[[m.no, m.name, m.birth, m.region, m.town, m.account] for m in MEMBERS]]


def account_rows(month: str) -> list[list[object]]:
    data = deposits(month)
    year, mon = month.split("-")
    body = [[d, acct, name, amount, "", "타행이체"] for d, acct, name, amount in data]
    body.insert(4, [f"{year}.{mon}.04", "999-1001-0001-01", "", "", 30_000, "출금(가상)"])
    total = sum(amount for *_rest, amount in data)
    return [["적립계좌별 입금 내역(가상 자료 · 시연용)"], [f"조회기간 {year}.{mon}.01 ~ {year}.{mon}.20 · 주관은행 가정 양식"],
            ["거래일자", "적립계좌번호", "입금자명", "입금금액(원)", "출금금액(원)", "적요"], *body,
            ["합계", "", "", total, 30_000, ""]]


def passbook_rows(month: str) -> list[list[object]]:
    """한 통장 거래내역(계좌번호 없음, 의뢰인 이름만). 잔액은 입금을 차례로 더한 값."""
    rows: list[list[object]] = [["거래일자", "적요", "의뢰인", "출금액", "입금액", "거래후잔액", "거래점"]]
    balance = 0
    for d, _acct, name, amount in deposits(month):
        balance += amount
        rows.append([d, "타행이체", name, "", f"{amount:,}", f"{balance:,}", "전주금융센터"])
    return rows


def printed_pdf(month: str) -> bytes:
    import pymupdf

    document = pymupdf.open()
    page = document.new_page(width=842, height=595)
    font = pymupdf.Font("cjk")
    writer = pymupdf.TextWriter(page.rect)
    writer.append((40, 40), "적립계좌별 입금 내역 (가상 자료 · 시연용 인쇄본)", font=font, fontsize=15)
    y = 80
    for row in account_rows(month)[2:]:
        for x, value in zip((40, 130, 270, 380, 480, 580), row):
            writer.append((x, y), f"{value:,}" if isinstance(value, int) else str(value), font=font, fontsize=9)
        y += 16
    writer.write_text(page)
    document.subset_fonts()
    return document.tobytes(garbage=3, deflate=True)


def _summary(roster: bytes, deposit: bytes, month: str, region: str | None) -> str:
    table = rules.find_table(read_table(roster), "roster")
    result = rules.check(table, rules.find_table(read_table(deposit), "deposits"), month=month, due_day=15, region=region)
    counts = result["summary"]
    line = (f"미납 {counts['unpaid']} · 금액 차이 {counts['amount_mismatch']} · 확인 필요 {counts['needs_review']} · "
            f"납입 {counts['paid']} · 명단과 맞지 않은 입금 {counts['unmatched_deposits']} (범위 {counts['total']}명)")
    detail = "; ".join(f"{p['status_label']} {p['roster_no']} {p['name']}" for p in result["participants"] if p["status"] != "paid")
    return f"{line}\n    {detail}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="적립금 납입 확인(B4) 합성 시연 파일")
    parser.add_argument("--month", default="2026-12")
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if not rules.month_ok(args.month):
        parser.error("--month는 YYYY-MM")
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    month = args.month
    files = {
        "참여자명부_가상.xlsx": _xlsx("참여자 명부", roster_rows()),
        "참여자명부_가상.csv": _csv(roster_rows(), "utf-8-sig"),
        f"입금내역_{month}_계좌별_가상.xlsx": _xlsx("입금 내역", account_rows(month)),
        f"입금내역_{month}_계좌별_가상.csv": _csv(account_rows(month), "cp949"),
        f"입금내역_{month}_통장거래_가상.csv": _csv(passbook_rows(month), "utf-8-sig"),
        f"입금내역_{month}_인쇄본_가상.pdf": printed_pdf(month),
    }
    for name, content in files.items():
        (out / name).write_bytes(content)
    roster = files["참여자명부_가상.xlsx"]
    account = files[f"입금내역_{month}_계좌별_가상.xlsx"]
    passbook = files[f"입금내역_{month}_통장거래_가상.csv"]
    readme = [
        f"적립금 납입 확인(B4) 합성 시연 파일 — 대상 월 {month}, 기준일 15일. 모든 값은 가상이다(실제 사람·계좌 아님).",
        "",
        "1) 명부 xlsx + 계좌별 입금 xlsx(또는 같은 내용의 CSV, cp949)",
        "  도·청년허브센터(전체): " + _summary(roster, account, month, None),
        "  시군 전주시: " + _summary(roster, account, month, "전주시"),
        "  시군 군산시: " + _summary(roster, account, month, "군산시"),
        "",
        "2) 명부 xlsx + 통장거래 CSV(계좌번호 없이 의뢰인 이름만 → 근거 '성명만 일치')",
        "  도·청년허브센터(전체): " + _summary(roster, passbook, month, None),
        "",
        "3) 인쇄본 PDF를 입금 내역으로 올리면 'PDF 입금 내역 판독은 개발 중입니다' 안내가 나온다(읽지 않음).",
        "",
        "경우: 미납 P03·P10, 부족 P05(5만 원), 초과 P16(15만 원), 나눠 입금 P07(5만+5만), 가족 명의 P12(입금자 '오부모'),",
        "기준일 뒤 입금 P08(17일), 계좌번호 다름 P14, 지난달에만 입금 P20, 동명이인 P02·P18(이나래), 명부에 없는 입금 1건(나모름).",
    ]
    (out / "README.txt").write_text("\n".join(readme) + "\n", encoding="utf-8")
    print("\n".join(readme))
    print(f"\n{len(files) + 1}개 파일: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
