"""데모 본인인증 신원과 맞는 합성 주민등록초본 업로드 파일을 만든다. officer 또는 youth 저장소 루트에서 그 저장소의 .venv로 실행한다.

usage: python <이 파일> OUTDIR [--name 김전북]   (apps/savings-officer 또는 apps/youth 폴더에서 그 앱의 .venv로)
  OUTDIR/초본-글자층.pdf   그림 없는 글자층 1쪽 초본(쪽표기 1/1, 끝 표시, 발급일 2026-03-03). 자체 OCR 대조 성공 시 기대 PASS.
  OUTDIR/초본-스캔.png     같은 내용을 200dpi 그림으로. 기대 NEEDS_REVIEW(스캔 초본 안전장치).
가상 인물·가상 주소·예시 주민번호만 쓴다(engine_v2/tests의 합성 표본 도우미). 생년월일은 1999-01-01 고정 — 데모 본인인증에
같은 생년월일을 넣는다. 글꼴은 PyMuPDF 내장 CJK 글꼴(korea)이라 다른 기기에서도 같은 파일이 나온다.
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, '.')
from engine_v2.tests import p2_resident_samples as rs  # noqa: E402
from engine_v2.tests import test_resident_abstract as T  # noqa: E402

args = sys.argv[1:]
OUT = Path(args[0])
NAME = args[args.index('--name') + 1] if '--name' in args else '김전북'
ISSUE, LABEL = '2026년 03월 03일', '발급일자 : 2026년 03월 03일'
PW, PH = 595, 842
ROWS = [
    ('서울특별시 관악구 신림동 123-4', '2005-03-02', '2005-03-01', '전입'),
    ('경기도 수원시 팔달구 인계동 9', '2012-03-02', '2012-03-01', '전입'),
    ('전라북도 전주시 덕진구 금암동 78', '2019-08-30', '2019-08-28', '전입'),
    ('전북특별자치도 전주시 덕진구 금암동 10,', '2024-01-18', None, '행정변경'),
]


def words():
    ws = T.header(1, 1, issue=ISSUE, name=NAME, applicant=f'신청인: {NAME} ({rs.BIRTH})') + T.table_head(31.8)
    ws.append(T.wd(7.0, 24.0, LABEL, 1.0, 40))
    y = 34.4
    for no, (addr, rep, occ, reason) in enumerate(ROWS, 1):
        ws += T.row(y, no, addr, rep, occ, reason=reason)
        y += 3.5
    return ws + [T.wd(42.8, y + 0.5, '== 이하 여백==', 0.5, 12)] + T.footer()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pdf = OUT / '초본-글자층.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=PW, height=PH)
        for w in words():
            x0, y0, x1, y1 = w.bbox_px
            size = max(5.0, (y1 - y0) / T.H * PH * 0.55)
            page.insert_text((x0 / T.W * PW, y1 / T.H * PH - 1), w.text, fontsize=size, fontname='korea')
        doc.save(pdf, deflate=True, garbage=3)
        doc[0].get_pixmap(dpi=200).save(OUT / '초본-스캔.png')
    print(pdf, OUT / '초본-스캔.png', f'성명={NAME} 생년월일={rs.BIRTH}')


main()
