# Common OCR parity (savings-officer ↔ youth, 11-27)

두배적금(savings-officer 백엔드)과 youth 백엔드는 **같은 검증된 공통 OCR 기술**을 쓰고, 행정 판정 규칙(Document AI)은
사업별로 둔다. 두 저장소는 독립 저장소로 남고, 공통 부분은 같은 소스를 각 저장소에 둔다(외부 패키지·모노레포 아님).

## 공통 (두 저장소에서 같아야 함)

- 파일 전체: `engine_v2/pipeline/**`(PDF 렌더링·글자층·전처리·공유 그림 표시·PP-OCRv5 ONNX 검출·인식·스레드 배분·
  짧은 글자 상자 방향 보정·쪽 동시 읽기), `engine_v2/extractors/resident_abstract.py`·`address_dates.py`(초본 구조 추출),
  `engine_v2/pipeline/limits.py`(11-27 OCR 작업량 한도, `ocr-resource-limits.md`),
  `engine_v2/tools/fetch_own_models.py`(모델 출처·SHA-256 고정), 백엔드 OCR 계층 `demo/backend/ocr/__init__.py`·`base.py`·
  `file_evidence.py`·`fixture.py`·`jbai.py`·`upstage.py`.
- 섞인 파일의 공통 블록: `localocr.py`(엔진 선택, 모델 미리 불러오기 `preload_own`, 300dpi 대체 판독 `render_pages`·
  `LocalOcr._render_retry`, 초본 변환 `_from_resident`와 완결성 신호, 공유 그림 쪽 묶음 `_shared_image_groups`, 스캔 초본
  안전장치 `SCAN_ABSTRACT_REVIEW_GUARD`), `pdftext.py`(종류 판별 `classify_with_evidence` 등), `doc_check.py`의 초본 쪽
  완전성 검사 `_check_resident_pages`·`_repeats_from_shared_image`·`CODE_PAGE_IMAGE_SHARED`·`RESIDENT_HISTORY_REASON_LEGEND`,
  11-30 초본 자동 PASS 보류 `RESIDENT_ABSTRACT_AUTO_PASS_HOLD`·`CODE_RESIDENT_ABSTRACT_MANUAL_REVIEW`·`RESIDENT_ABSTRACT_HOLD_DETAIL`·
  `_resident_abstract_hold`([resident-auto-pass-hold](./resident-auto-pass-hold.md)).
- 모델: det `ch_PP-OCRv5_det_mobile`, rec `korean_PP-OCRv5_rec_mobile`, 사전 `ppocrv5_korean_dict` (해시는 manifest).

## 사업별 (달라도 됨, manifest에 '제외'로만 기록)

- `localocr._business_resident_marks`: 두배적금은 인쇄된 '열람용' 표시를 담당자 확인으로 남긴다(11-18 S3). youth는 없음.
- `localocr._from_nhis`·`_from_insurance4`·`_from_supported_form`, `pdftext.read_page_text`의 열람용 표시, 그 밖의
  `doc_check`·`facts`·`upload_assessment`·`engine_adapter`·`engine/` 규칙(납부확인서 쪽수·고지금액, 4대보험 사업장명,
  동의 표시 확실성, 화질 정책, 부재 FAIL 완화, 영수증·범용 사업 수동 검토 등)은 각 사업의 판정 규칙이다.

## 검사

- `engine_v2/common_ocr_manifest.json`은 두 저장소에서 바이트 단위로 같다. 공통 파일 SHA-256과 섞인 파일의 공통 블록
  SHA-256(앞 주석 포함 원문), 모델 해시를 담는다.
- `demo/backend/tests/test_common_ocr_parity.py`(CI 필수 목록 `common_ocr_parity`)가 현재 코드와 manifest를 비교한다.
  모델 없이 돈다.
- 공통 코드를 고칠 때: 두 저장소에 같은 변경 → 각 저장소에서
  `python -m engine_v2.tools.common_ocr_parity --write` → 두 manifest가 같은지 확인
  (`python -m engine_v2.tools.common_ocr_parity --compare <다른 저장소>`가 `COMMON_OCR_IDENTICAL`).
- 실제 ONNX 동등성(같은 모델·같은 CPU·같은 문서에서 상자·글자·신뢰도·종류 판별 입력·공통 필드가 같음)은 시험 밖의
  검증 환경에서 확인한다(PR 본문에 결과 기록).

## 공통 동작 메모

- 스레드(11-19): `OWN_OCR_INTRA_THREADS`·`OWN_OCR_PAGE_WORKERS`가 둘 다 비어 있으면 자동. 한 쪽씩 읽을 때 intra 4(논리
  코어 이내), 2쪽 이상은 intra 2 × 최대 4(11-27: 2쪽 intra 4 × 2는 이 M2에서 35% 느려
  `TWO_PAGE_INTRA_THREADS` = 2로 되돌림). 둘 중 하나라도 설정하면 고정값.
- 공유 그림(11-19 D10): 판독기는 쪽을 덮는 본문 그림을 그대로 읽으므로, 한 그림(xref)을 여러 쪽이 쓰면 같은 OCR 입력이
  된다. 전처리는 그런 쪽에만 72dpi 렌더 해시를 남기고, 같은 그림·서로 다른 렌더에서 되풀이된 쪽표기는
  `PAGE_IMAGE_SHARED`(확인필요)다. 같은 그림·같은 렌더(실제로 같은 쪽 두 번)·다른 그림의 반복은 `PAGES_DUPLICATED`(FAIL).
  OCR 입력 그림 자체는 바꾸지 않는다.
- 300dpi 대체 판독(11-18 O1): 1차 경로가 종류를 정하지 못한 PDF만 화면과 같은 합성 렌더로 한 번 더 읽고, 종류를 찾았을
  때만 그 결과와 `RENDER_RETRY:<코드>`를 남긴다. 글자층 길 사유(`TEXT_RECLASS_NONE`·`TEXT_RECLASS_DISCARD`)는
  쪽 면적 90% 이상을 그림이 덮는 쪽이 있거나(`page_has_cover_image`, 11-27) 보이지 않게 그린 글자(숨은 글자층,
  `page_has_hidden_text`, 11-27 혼합 PDF 검증)가 있을 때만 다시 읽는다. 그림 없는 글자층 PDF를 모든 쪽 OCR하던 비용
  (10쪽 0.1초 → 32초)을 막되, 그림이 쪽보다 작은 숨은 글자층 스캔(87%·60%)의 회복은 유지한다. 그림 길 사유는 그대로.
  90% 기준은 다시 읽을지(비용)만 정하며 PASS 근거로 쓰지 않는다.
- 글자층 초본 판독 경계(11-27, `resident-scan-completeness.md` '글자층·그림 혼합 PDF'): 첫 쪽 글자층이 초본이어도 그림·숨은
  글자·보이는 글자 없는 쪽이 하나라도 있으면(`raster_content_pages`, 면적 기준 없음) 모든 쪽을 300dpi 렌더 OCR로 읽고
  (`RENDER_RETRY:TEXT_RASTER_CONTENT`), 그림 없는 글자층 초본에는 모든 쪽 쪽표기를 붙인다(`_with_text_page_markers`).
  11-29: 보이지 않아 글자층이 버리는 글자(crop box·쪽 밖·클립 경로)가 있는 쪽도 그런 쪽으로 보고(`_CLIPPED_TEXT`), 띄어 쓴
  쪽표기 `1 / 3`은 글자층 단어 조각을 합쳐 읽는다(`_join_page_marks`).
- 자원 보호(11-27, `ocr-resource-limits.md`): 쪽 그림은 읽을 차례에 만들고 놓는다(`render_pages` 컨텍스트 관리자,
  `run_ocr_pages`의 늦은 쪽 입력, 작업 수 × 2쪽까지만 앞서 만듦). 쪽 그림을 만들 때마다 MuPDF 전역 캐시를 비우고, 세션은
  CPU arena를 쓰지 않는다(`own.CPU_MEM_ARENA`). OCR 쪽 수 30·쪽당 6,000만 화소·문서 2.7억 화소·판독 180초를 넘는 문서는
  `OcrWorkloadExceeded` → 읽은 쪽이 있어도 버리고 문서 전체를 담당자 확인으로 보낸다(`RESOURCE_LIMIT:<코드>`, Tier2로 넘기지 않음).
  한도 안 문서의 OCR 입력과 판독 결과는 전과 같다.

### 2026-12-17 스캔 서식 검증

- 원본 그림의 PDF 배치 폭으로 150 DPI 경계를 계산할 때 화소 정수화 오차는 최대 0.5픽셀까지 인정한다. 표준 A4 폭 595.28pt에서 1240픽셀은 0.7, 1239픽셀은 0.5다. 화면 확대 해상도를 근거로 쓰지 않는다.
- 자체 OCR이 서류 종류와 쪽표기를 각각 충분한 신뢰도로 확인했고 실제 모든 쪽에서 1/n부터 n/n까지 일치하면 다른 항목의 낮은 점수로 쪽번호 경고를 추가하지 않는다. 출처 보류, 이력 검증과 누락·중복 검사는 유지한다. 한 순번 칸 안의 자릿수 공백만 합친다.
- 스캔 건강보험 서류의 재판독은 고정된 표 머리글과 직인에 겹친 발급기관명만 대상으로 한다. 발급일·금액·신원은 재판독한 문구로 대체하지 않는다. 4대보험 표는 네 보험 행을 순서대로 확인한 뒤에만 발급 확인 문장을 표의 끝으로 본다.

### 2026-12-17 — 인쇄 초본 및 건강보험 양식 대조

- 인쇄 초본의 기본값은 보류다. 새로 읽은 A4 PDF 2~6쪽에서 각 쪽이 별개의 245~255dpi 본문 그림, 하단 띠, 우상단 마크로 구성된 경우에만 두 번째 판독을 시도한다. 그림을 덧붙이거나 자른 쪽, 회전, 주석, 혼합 글자층, 재사용한 본문은 제외한다.
- 본문 원본과 전체 쪽을 250dpi로 렌더링한 화면에서 각각 모든 쪽의 신청인·본인, 발급일, 문서확인번호, 쪽 순서와 전체 쪽 수, 주소 이력의 순번과 날짜, 행의 내용과 마지막 쪽의 ‘이하 여백’을 검증한다. 마지막 행과 끝 표시 간격은 쪽 높이의 3.5% 미만이어야 한다. 두 판독의 이력과 쪽별 배치가 일치할 때만 서버가 `RESIDENT_PRINT_SCAN_MATCH_V1`을 기록한다. 다른 양식이나 검사 오류는 기존 보류를 유지한다.
- 이 검사는 같은 파일의 두 표현을 비교한다. 발급 원본의 진위를 검증하지 않으며, 삭제 후 전체를 다시 조판한 문서나 두 판독에서 같은 오독이 발생한 문서는 구별하지 못할 수 있다. 간격 기준은 지원 범위를 좁히는 조건이며, 발급 경로별 실서류 오판율과 운영 적용 방침은 별도 확인이 필요하다.
- 정부24 자격확인서는 통보번호 대신 문서확인번호가 있는 양식도 처리한다. 가입자 표와 가구원 표를 분리하고, 표 끝과 첫 구성원의 본인 일치를 확인한다. 문서확인번호는 심사 필드로 노출하지 않는다. 쪽표기 없는 한 쪽 양식은 허용하고 충돌하는 표기는 보류한다.
- 워터마크가 있는 건강보험료 납부확인서·자격확인서·자격득실확인서는 한 쪽 PDF에서 최초 대조가 불완전할 때 배경을 약하게 한 화면을 다시 판독한다. 납부확인서 하단의 독립된 A4 용지 크기 문구만 가시성 검사에서 제외한다. 연간 표의 12개 월, 8열의 금액과 합계, 연말정산 행, 쪽번호, 조회기간과 명의가 확인돼야 한다. OCR의 O는 같은 칸의 글자층 0 및 전 열의 합계 검증이 있을 때만 0으로 인정한다.
- 자체 OCR 신뢰도가 낮아도 글자층이 없는 PDF인지 검사해 출처를 기록한다. 이 표시만으로 신뢰도를 올리지 않는다. 저장된 기존 판정은 바꾸지 않는다.
- 화면 대조가 완료된 4대보험 확인서에 한해 네 직인과 겹치는 기관명·직함과 바로 위 문장의 마침표를 가시성 검사에서 제외한다. 인적사항·사업장·날짜·금액이나 투명 글자는 제외하지 않는다. 납부확인서의 용지 문구 예외도 화면 대조 성공을 전제로 한다.
