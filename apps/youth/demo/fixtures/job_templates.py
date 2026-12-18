"""선택한 취업지원패키지 빈 서식 3쪽을 로컬 실행용으로 분리하고 좌표를 확인한다."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from ..form_numbers import JOB_FORM_ORDER
from .build_form_coords import BUILDERS, COORDS, _annotate_choice_geometry, _mask_text, read_sheet
from .cut_templates import TEMPLATES_SPEC, _verify_page

SPECS = {spec.key: spec for spec in TEMPLATES_SPEC if spec.key in JOB_FORM_ORDER}


def expand_application_fields(template: Path, layout: dict, *, allow_placeholder: bool = False) -> None:
    """작성 화면과 출력본에서 전체 소재지와 은행명을 입력할 자리를 확보한다."""
    with pymupdf.open(template) as doc:
        spec = SPECS["job_application"]
        if allow_placeholder and "SYNTHETIC" in "".join(doc[0].get_text().split()):
            return
        _verify_page(doc[0], spec, spec.pages[0])
        sheet = read_sheet(doc[0], 0)
    fields = layout["fields"]
    locations = [key for key in fields if key.endswith(".location")]
    for index, key in enumerate(sorted(locations, key=lambda name: fields[name]["y"])):
        field = fields[key]
        mask = next(m for m in layout["masks"] if m["marker"] == "OO시/군"
                    and m["box"][0] == field["x"] and m["box"][1] < field["y"] < m["box"][3])
        mask["box"] = _mask_text(sheet, "전북특별자치도 OO시/군", index)
        # 예시 문구의 여백은 가림에만 쓰고 입력과 출력은 바로 아래 칸과 맞춘다.
        detail = fields[key.removesuffix(".location") + ".detail"]
        field["box"][0] = field["x"] = detail["box"][0]
    bank = _mask_text(sheet, "은행")
    # PDF 가림 처리 시 오른쪽 괄호와 닿으면 괄호까지 지워진다.
    bank[2] -= 0.8
    layout["masks"].append({"page": 0, "marker": "은행", "box": bank})
    fields["bankName"]["box"][2] = bank[2] - 1


def verify(directory: Path) -> None:
    for key in JOB_FORM_ORDER:
        spec = SPECS[key]
        with pymupdf.open(directory / f"{key}.pdf") as doc:
            if len(doc) != 1:
                raise ValueError(f"{key} 서식은 한 쪽이어야 합니다.")
            _verify_page(doc[0], spec, spec.pages[0])
            fields, masks = BUILDERS[key](doc)
            _annotate_choice_geometry(fields, [read_sheet(doc[0], 0)], key)
            expected = json.loads((COORDS / f"{key}.json").read_text(encoding="utf-8"))
            if fields != expected["fields"] or masks != expected["masks"]:
                raise ValueError(f"{key} 서식과 입력칸 위치가 다릅니다.")
            if key == "job_application":
                expand_application_fields(directory / f"{key}.pdf", expected)
            print(f"{key} 입력칸 {len(fields)}개 일치")


def install(source: Path, directory: Path) -> None:
    if directory.exists():
        raise FileExistsError("기존 서식을 보존하려면 새 디렉터리를 지정하세요.")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as tmp:
        target = Path(tmp) / "forms"
        target.mkdir(mode=0o700)
        with pymupdf.open(source) as doc:
            if not doc.is_pdf or doc.needs_pass or doc.is_form_pdf or len(doc) != len(JOB_FORM_ORDER):
                raise ValueError("취업지원패키지 빈 서식 3쪽짜리 PDF가 필요합니다.")
            for key in JOB_FORM_ORDER:
                index = SPECS[key].pages[0].source_page - 1
                with pymupdf.open() as page:
                    page.insert_pdf(doc, from_page=index, to_page=index, links=False, annots=False, widgets=False)
                    page.save(target / f"{key}.pdf", garbage=4, deflate=True)
        verify(target)
        target.rename(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--install", type=Path, metavar="PDF")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        verify(args.directory)
    else:
        install(args.install, args.directory)
