"""전처리: 업로드 파일 → 페이지별 OCR 입력 이미지.

실측(2026-11-10, 브라우저 인쇄 초본 PDF) 기준 설계
- 텍스트 레이어 없음. 페이지마다 전체를 덮는 본문 이미지 1장(250dpi)
  + 하단 가로 띠(바코드 추정) + 우상단 작은 마크가 **별도 이미지**로 들어 있다.
- 그래서 페이지를 통째로 렌더링하지 않고 **본문 이미지만 원본 해상도로 꺼낸다.**
  → 재샘플링 손실 없음, 바코드·마크가 OCR 입력에서 자동으로 빠짐.

경로 우선순위 (페이지별)
  1. text_layer : 텍스트가 충분하면 OCR 생략 (정부24 원본 PDF 등)
  2. embedded   : 페이지를 거의 덮는 이미지가 있으면 그것만 추출
  3. render     : 그 외(조각난 구성 등)는 페이지 전체를 렌더링
  업로드가 이미지 파일(jpg/png)이면 upload 경로.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import pymupdf
from . import limits
from .limits import OcrWorkload, check_page_images, release_page_cache
from .privacy import mask_rrn

TEXT_LAYER_MIN_CHARS = 50      # 이 이상이면 텍스트 레이어 신뢰
MAIN_IMAGE_MIN_COVERAGE = 0.90  # 페이지 면적의 90% 이상 덮으면 본문 이미지로 간주
RENDER_DPI = 300
MIN_OCR_DPI = 200               # 이보다 낮으면 low_resolution 경고


class PageSource(str, Enum):
    TEXT_LAYER = "text_layer"
    EMBEDDED = "embedded"
    RENDER = "render"
    UPLOAD = "upload"


class AuxRole(str, Enum):
    FOOTER_STRIP = "footer_strip"  # 하단 가로 띠 (바코드 추정)
    CORNER_MARK = "corner_mark"    # 모서리 작은 정사각형 (QR·보안마크 추정)
    OTHER = "other"


@dataclass
class AuxRegion:
    """본문 외 부가 이미지. OCR에서는 빼고, 위치만 기록 (추후 진위확인 등에 활용 가능)."""
    role: AuxRole
    bbox_pt: tuple[float, float, float, float]
    xref: int


@dataclass
class PageImage:
    page: int
    source: PageSource
    page_size_pt: tuple[float, float]
    png: bytes | None = None            # OCR 입력 (text_layer면 None)
    pixel_size: tuple[int, int] | None = None
    dpi: float | None = None
    text: str | None = None             # text_layer일 때 본문
    aux: list[AuxRegion] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: EMBEDDED: xref of the main image read as this page (11-19 D10). Two pages of one PDF with
    #: the same xref give the same OCR input even when their rendered pages differ.
    image_xref: int | None = None
    #: Only for a page whose image_xref is shared with another page: digest of its 72 dpi render,
    #: telling a page shown twice (same render) from different pages drawn over one image.
    render_digest: str | None = None

    def px_to_pt(self, x: float, y: float) -> tuple[float, float]:
        """OCR 좌표(픽셀) → PDF 좌표(pt). 근거 하이라이트 bbox 변환용."""
        if not self.pixel_size:
            return x, y
        sx = self.page_size_pt[0] / self.pixel_size[0]
        sy = self.page_size_pt[1] / self.pixel_size[1]
        return x * sx, y * sy


def _classify_aux(bbox, page_w, page_h) -> AuxRole:
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    if w > page_w * 0.6 and h < page_h * 0.15 and y0 > page_h * 0.7:
        return AuxRole.FOOTER_STRIP
    if w < page_w * 0.15 and h < page_h * 0.15 and abs(w - h) < max(w, h) * 0.3:
        return AuxRole.CORNER_MARK
    return AuxRole.OTHER


def _is_plain_rgb(pix: pymupdf.Pixmap) -> bool:
    """알파 없는 8비트 RGB Pixmap인가. 성분이 셋이어도 RGB가 아닌 색공간(Lab, 3색 분판 등)은 아니다."""
    if pix.alpha or pix.n != 3 or pix.colorspace is None:
        return False
    try:
        return bool(pymupdf.mupdf.fz_colorspace_is_rgb(pix.colorspace.this))
    except Exception:  # noqa: BLE001 - 바인딩이 달라져도 기본 RGB는 가려낸다
        return pix.colorspace.name == "DeviceRGB"


def encode_png(pix: pymupdf.Pixmap) -> bytes:
    """RGB Pixmap → OCR 입력 PNG. 화소는 MuPDF 인코더(``pix.tobytes("png")``)와 같다(무손실, 시험으로 고정).

    11-28: OpenCV가 있으면 OpenCV로 인코딩한다. MuPDF 인코더는 GIL을 쥔 채 돌아, 판독을 작업 스레드로 옮긴 뒤에도 그
    동안 서버의 다른 요청이 멈춘다(잡음 있는 300dpi 스캔 한 쪽 약 1.1초, 30쪽이면 연달아 30번). OpenCV는 GIL을 놓고
    돌며 같은 쪽을 약 0.12초에 만든다(압축 단계가 낮아 바이트는 커진다: 잡음 쪽 4.3MB → 6.3MB, 깨끗한 쪽 0.1 → 0.2MB).
    그 밖의 경우는 전과 똑같이 MuPDF에 맡긴다(결과도 오류도 그대로): OpenCV·numpy가 없는 환경(OCR 엔진을 쓰지 않는
    서버), 알파·회색·RGB가 아닌 색공간의 Pixmap(MuPDF가 PNG로 쓰지 못하는 Lab 등은 전처럼 오류).
    """
    if not _is_plain_rgb(pix):
        return pix.tobytes("png")
    try:
        import cv2
        import numpy as np
    except ImportError:
        return pix.tobytes("png")
    rows = np.frombuffer(pix.samples_mv, dtype=np.uint8).reshape(pix.height, pix.stride)
    rgb = np.ascontiguousarray(rows[:, :pix.width * 3]).reshape(pix.height, pix.width, 3)
    encoded, data = cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    return data.tobytes() if encoded else pix.tobytes("png")


def _process_pdf_page(doc: pymupdf.Document, i: int, workload: OcrWorkload | None = None) -> PageImage:
    """``workload``: 문서의 누적 OCR 작업량(11-27). 그림을 꺼내거나 렌더링하기 전에 그 쪽의 화소 수를 더해
    한도(limits)를 넘으면 OcrWorkloadExceeded를 낸다. 글자층 쪽은 세지 않는다."""
    page = doc[i]
    pw, ph = page.rect.width, page.rect.height
    result = PageImage(page=i, source=PageSource.RENDER, page_size_pt=(pw, ph))

    # 1) 텍스트 레이어
    text = mask_rrn(page.get_text("text")).strip()
    if len(text) >= TEXT_LAYER_MIN_CHARS:
        result.source = PageSource.TEXT_LAYER
        result.text = text
        return result

    # 2) 본문 이미지 찾기
    if workload is not None:
        # 11-27: 아래 xrefs=True는 쪽 자원 목록의 모든 그림을 펼친다(그리지 않은 그림 포함). 그 전에 크기만 읽어 확인한다.
        check_page_images(page, resources=True)
    infos = page.get_image_info(xrefs=True)
    main = None
    for info in infos:
        x0, y0, x1, y1 = info["bbox"]
        coverage = (x1 - x0) * (y1 - y0) / (pw * ph)
        if coverage >= MAIN_IMAGE_MIN_COVERAGE and info.get("xref"):
            if main is None or info["width"] * info["height"] > main["width"] * main["height"]:
                main = info

    for info in infos:
        if main is not None and info is main:
            continue
        if info.get("xref"):
            result.aux.append(AuxRegion(
                role=_classify_aux(info["bbox"], pw, ph),
                bbox_pt=tuple(round(v, 1) for v in info["bbox"]),
                xref=info["xref"],
            ))

    if main is not None:
        if workload is not None:
            workload.add(main["width"], main["height"])
        pix = pymupdf.Pixmap(doc, main["xref"])
        if pix.alpha or pix.n - pix.alpha != 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)  # RGB로 통일
        result.source = PageSource.EMBEDDED
        result.image_xref = main["xref"]
        result.png = encode_png(pix)
        result.pixel_size = (pix.width, pix.height)
        result.dpi = pix.width / ((main["bbox"][2] - main["bbox"][0]) / 72)
    else:
        # 3) 렌더링 폴백
        if workload is not None:
            workload.add(pw * RENDER_DPI / 72, ph * RENDER_DPI / 72)
        pix = page.get_pixmap(dpi=RENDER_DPI)
        result.source = PageSource.RENDER
        result.png = encode_png(pix)
        result.pixel_size = (pix.width, pix.height)
        result.dpi = RENDER_DPI
        result.warnings.append("본문 이미지를 찾지 못해 페이지 전체 렌더링 (바코드 등 포함 가능)")

    del pix
    release_page_cache()  # 11-27: 쪽마다 디코딩한 그림이 MuPDF 전역 캐시에 쌓이지 않게 한다.
    if result.dpi and result.dpi < MIN_OCR_DPI:
        result.warnings.append(f"low_resolution: {result.dpi:.0f}dpi")
    return result


SHARED_RENDER_DPI = 72


def _mark_shared_images(doc: pymupdf.Document, pages: list[PageImage]) -> None:
    """Render (72 dpi) only the pages whose main image xref is also another page's (11-19 D10)."""
    counts: dict[int, int] = {}
    for page in pages:
        if page.image_xref is not None:
            counts[page.image_xref] = counts.get(page.image_xref, 0) + 1
    for page in pages:
        if page.image_xref is not None and counts[page.image_xref] > 1:
            import hashlib
            rect = doc[page.page].rect  # 11-27: 큰 용지 쪽은 72dpi 렌더도 한도를 넘을 수 있다(본문 그림이 작아도).
            limits.check_page_size(rect.width * SHARED_RENDER_DPI / 72, rect.height * SHARED_RENDER_DPI / 72)
            pix = doc[page.page].get_pixmap(dpi=SHARED_RENDER_DPI)
            page.render_digest = hashlib.sha256(pix.samples).hexdigest()


def _image_file_size(path: Path) -> tuple[int, int]:
    """그림 파일의 (너비, 높이) 화소. 머리 정보만 읽고 화소는 펼치지 않는다. 못 읽으면 (0, 0) — 뒤의 판독이 오류를 낸다."""
    from PIL import Image

    try:
        with Image.open(path) as image:
            return image.size
    except Image.DecompressionBombError:
        return limits.MAX_PAGE_PIXELS + 1, 1  # PIL이 열기를 거부하는 크기(약 1.8억 화소 초과): 한도 초과로 센다.
    except Exception:  # noqa: BLE001 - PIL이 못 여는 형식: MuPDF의 그림 머리 정보로 한 번 더 본다.
        try:
            with pymupdf.open(path) as document:
                info = max(document[0].get_image_info(), key=lambda item: item["width"] * item["height"])
                return info["width"], info["height"]
        except Exception:  # noqa: BLE001
            return 0, 0


def _check_workload_before_decoding(doc: pymupdf.Document) -> None:
    """11-27: 그림을 하나도 펼치지 않고 문서 전체의 OCR 작업량을 먼저 어림해 한도를 넘으면 OcrWorkloadExceeded를 낸다.

    쪽마다 글자 수와 그림 머리 정보만 읽는다. 쪽을 처리하면서 세는 것만으로는 한도를 넘는 쪽에 이르기 전의 쪽들을
    이미 펼친 뒤라(31쪽 스캔이면 30쪽을 디코딩·PNG 인코딩) 보호가 되지 않는다. 쪽 처리와 같은 기준으로 센다: 쪽을 덮는
    그림 가운데 자원 목록에 있는(xref가 있는) 가장 큰 그림의 화소, 없으면(인라인 그림뿐이면) 300dpi 렌더 화소.
    정확한 집계는 쪽 처리(_process_pdf_page)가 한 번 더 한다.
    """
    workload = OcrWorkload()
    for page in doc:
        if len(mask_rrn(page.get_text("text")).strip()) >= TEXT_LAYER_MIN_CHARS:
            continue
        check_page_images(page, resources=True)
        pw, ph = page.rect.width, page.rect.height
        rendered = (pw * RENDER_DPI / 72, ph * RENDER_DPI / 72)
        covering = [info for info in page.get_image_info() if pw * ph > 0 and
                    (info["bbox"][2] - info["bbox"][0]) * (info["bbox"][3] - info["bbox"][1]) / (pw * ph)
                    >= MAIN_IMAGE_MIN_COVERAGE]
        # 쪽 처리는 xref가 있는 그림만 본문 그림으로 꺼내고, 인라인 그림뿐이면 쪽을 렌더링한다. 여기서는 자원 목록에
        # 같은 크기의 그림이 있는지로 xref 유무를 가린다(크기만 읽음).
        stored = {(item[2], item[3]) for item in page.get_images(full=True)}
        covering = [info for info in covering if (info["width"], info["height"]) in stored]
        if covering:
            main = max(covering, key=lambda info: info["width"] * info["height"])
            workload.add(main["width"], main["height"])
        else:
            workload.add(*rendered)


def _reduced_jpeg_scan(doc: pymupdf.Document) -> PageImage | None:
    """Decode a single oversized, unaltered A4 JPEG directly at 1/4 resolution.

    Do not ask MuPDF for xrefs, image hashes or a pixmap here. Each can expand
    the original before the normal pixel budget is checked.
    """
    import io
    from PIL import Image

    if len(doc) != 1:
        return None
    page = doc[0]
    pw, ph = page.rect.width, page.rect.height
    if (not 590 <= pw <= 600 or not 837 <= ph <= 847 or page.rotation
            or page.first_annot or page.first_widget or page.cropbox != page.mediabox):
        return None
    images = page.get_images(full=True)
    if len(images) != 1:
        return None
    ref, mask, w, h, bits, space, _, name, codec, parent = images[0]
    if (not ref or mask or parent or bits != 8 or space != 'DeviceRGB' or codec != 'DCTDecode'
            or not limits.MAX_PAGE_PIXELS < w * h <= 150_000_000
            or abs(w / h - pw / ph) > .01 or not name.isalnum()):
        return None
    if (doc.xref_get_key(ref, 'Filter') != ('name', '/DCTDecode')
            or any(doc.xref_get_key(ref, key)[0] != 'null'
                   for key in ('Decode', 'DecodeParms', 'SMask', 'Mask', 'ImageMask', 'OC'))
            or not 0 < int(doc.xref_get_key(ref, 'Length')[1]) <= 16_000_000):
        return None
    # A single draw with no clipping path, overlays, rotation or reflection.
    tokens = page.read_contents().split()
    if (len(tokens) != 11 or tokens[0] != b'q'
            or tokens[7:] != [b'cm', b'/' + name.encode('ascii'), b'Do', b'Q']
            or tuple(map(float, tokens[1:7])) != (pw, 0, 0, ph, 0, 0)):
        return None
    data = doc.xref_stream_raw(ref)
    if len(data) > 16_000_000:
        return None
    with Image.open(io.BytesIO(data), formats=['JPEG']) as image:
        if (image.size != (w, h) or image.mode != 'RGB' or image.info.get('progressive')
                or image.info.get('progression')):
            return None
        # libjpeg scales during IDCT. Check the negotiated size *before* load.
        image.draft('RGB', (w // 4, h // 4))
        if image.size != ((w + 3) // 4, (h + 3) // 4):
            return None
        OcrWorkload().add(*image.size)
        out = io.BytesIO()
        image.save(out, format='PNG')
        return PageImage(0, PageSource.EMBEDDED, (pw, ph), pixel_size=image.size,
                         dpi=image.width * 72 / pw, image_xref=ref, png=out.getvalue())


def preprocess(file_path: str | Path) -> list[PageImage]:
    path = Path(file_path)
    suffix = path.suffix.lower()

    # 11-27: OCR로 읽을 쪽 수·화소 수가 한도(limits)를 넘으면 그림을 펼치기 전에 OcrWorkloadExceeded를 낸다.
    # 일부 쪽만 돌려주지 않는다 — 호출하는 판독 계층이 문서 전체를 담당자 확인으로 보낸다.
    workload = OcrWorkload()
    if suffix == ".pdf":
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("암호가 걸린 PDF")
            try:
                _check_workload_before_decoding(doc)
            except limits.OcrWorkloadExceeded as exc:
                if exc.code == "PAGE_PIXELS":
                    try:
                        reduced = _reduced_jpeg_scan(doc)
                    except Exception:
                        reduced = None  # retain the workload hold, never fall through to a full decode
                    if reduced is not None:
                        return [reduced]
                raise
            pages = [_process_pdf_page(doc, i, workload) for i in range(doc.page_count)]
            _mark_shared_images(doc, pages)
        return pages

    if suffix in {".png", ".jpg", ".jpeg", ".heic", ".webp", ".bmp", ".tif", ".tiff"}:
        workload.add(*_image_file_size(path))
        pix = pymupdf.Pixmap(str(path))
        if pix.alpha or pix.n - pix.alpha != 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        # 사진은 물리 크기를 모르므로 A4 가정으로 pt 좌표계를 둔다
        return [PageImage(
            page=0, source=PageSource.UPLOAD, page_size_pt=(595.0, 842.0),
            png=encode_png(pix), pixel_size=(pix.width, pix.height),
            dpi=None, warnings=["사진 업로드: 기울기·원근 보정 필요할 수 있음"],
        )]

    raise ValueError(f"지원하지 않는 형식: {suffix}")


if __name__ == "__main__":
    import sys
    for p in preprocess(sys.argv[1]):
        print(p.page, p.source.value, p.pixel_size, f"{p.dpi:.0f}dpi" if p.dpi else "-",
              [(a.role.value, a.bbox_pt) for a in p.aux], p.warnings)
