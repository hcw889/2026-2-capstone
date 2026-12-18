/**
 * 원본 뷰어 — 분할 심사 뷰의 좌측 55% (R4.1/R4.2/R4.3).
 *
 * pdf.js가 권한 검사된 `/api/files/{id}`의 바이트를 받아 브라우저에서 그린다.
 * 응답은 inline/no-store지만, 이것이 기기로 바이트가 전송되지 않거나 사용자가
 * 내용을 보관할 수 없다는 보장은 아니다. 기관의 보관·접근 정책은 별도로 정한다.
 *
 * 12-17 사용자 결정(기관 결정 D20 전 기본값): 도구줄의 '내려받기' 링크 하나로 보고 있는
 * 원본을 이 PC에 저장할 수 있다. 같은 inline 주소를 브라우저 download 속성으로 받을 뿐이라
 * 새 서버 경로나 blob 저장은 없다(P4 `OFFICER_ORIGINAL_DOWNLOAD_ALLOWLIST`, R4.1의 유일한 예외).
 *
 * bbox 하이라이트는 판독값 좌표를 화면 좌표로 옮겨 얹는다. 좌표계는 PyMuPDF와
 * 같은 **좌상단 원점 PDF 포인트**이므로 y를 뒤집지 않는다. 회전은 오버레이에서
 * 같이 돌린다 — 원본을 돌려놓고 근거를 클릭해도 자리가 맞아야 한다.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

import { pdfjsOptions } from '../../lib/pdfjs-options.ts'
import { fitDocumentScale, pdfCanvasSize } from './viewer-layout.ts'
import type { BBox, OfficerDocument } from '../../api.ts'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

type Rotation = 0 | 90 | 180 | 270

const ZOOM_STEPS = [0.6, 0.8, 1, 1.25, 1.5, 2, 2.5, 3]
const FIT = ZOOM_STEPS.indexOf(1)

interface Props {
  doc: OfficerDocument
  iconOnlySave?: boolean
  /** 심사표 항목 클릭이 채우는 하이라이트 위치. */
  highlight: BBox | null
  /** 하이라이트 옆에 띄울 설명 (어느 항목의 근거인지). */
  highlightLabel?: string
}

interface Box {
  left: number
  top: number
  width: number
  height: number
}

/** 좌상단 원점 좌표 → 회전·배율이 적용된 화면 좌표. */
function place(
  bbox: BBox,
  pageWidth: number,
  pageHeight: number,
  scale: number,
  rotation: Rotation,
): Box {
  const w = (bbox.x1 - bbox.x0) * scale
  const h = (bbox.y1 - bbox.y0) * scale
  switch (rotation) {
    case 90:
      return { left: (pageHeight - bbox.y1) * scale, top: bbox.x0 * scale, width: h, height: w }
    case 180:
      return {
        left: (pageWidth - bbox.x1) * scale,
        top: (pageHeight - bbox.y1) * scale,
        width: w,
        height: h,
      }
    case 270:
      return { left: bbox.y0 * scale, top: (pageWidth - bbox.x1) * scale, width: h, height: w }
    default:
      return { left: bbox.x0 * scale, top: bbox.y0 * scale, width: w, height: h }
  }
}

export default function DocumentViewer({ doc, highlight, highlightLabel, iconOnlySave = false }: Props) {
  const stageRef = useRef<HTMLDivElement>(null)
  const [stageWidth, setStageWidth] = useState(0)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const markRef = useRef<HTMLDivElement>(null)
  const [loaded, setLoaded] = useState<{ url: string; pdf: pdfjs.PDFDocumentProxy } | null>(null)
  const [attempt, setAttempt] = useState(0)

  const [pageCount, setPageCount] = useState(1)
  // 원본이 아직 안 열렸을 때 클릭한 근거가 몇 쪽인지 잃지 않도록 **자르지 않은**
  // 희망 쪽수를 들고 있다가, 실제 표시 쪽수는 렌더 때 총 쪽수로 자른다.
  const [desiredPage, setDesiredPage] = useState((highlight?.page ?? 0) + 1)
  const [zoomIndex, setZoomIndex] = useState(FIT)
  const [rotation, setRotation] = useState<Rotation>(0)
  const [pageSize, setPageSize] = useState({ width: 0, height: 0 })
  const [error, setError] = useState('')

  const zoom = ZOOM_STEPS[zoomIndex]
  const isPdf = doc.file_format === 'pdf'
  const scale = stageWidth ? fitDocumentScale([pageSize], stageWidth, rotation, isPdf) * zoom : 0
  const pageNo = Math.min(desiredPage, pageCount)
  const pdf = isPdf && loaded?.url === doc.file_url ? loaded.pdf : null

  // 새 서류는 너비 맞춤으로 연다. 심사표 근거를
  // 클릭해 넘어온 경우엔 그 근거가 있는 쪽을 연다 (R4.3).
  //
  // 이 조정을 effect가 아니라 렌더 중에 하는 이유: effect로 하면 "이전 서류의 1쪽"을
  // 한 번 그린 뒤 다시 그리게 되어 화면이 깜빡인다. 아래는 리액트가 권장하는
  // '프롭이 바뀔 때 상태 조정' 패턴으로, 커밋 없이 곧바로 다시 렌더된다.
  const [prevDocUrl, setPrevDocUrl] = useState(doc.file_url)
  const [prevHighlight, setPrevHighlight] = useState<BBox | null>(highlight)
  const docChanged = prevDocUrl !== doc.file_url
  if (docChanged || prevHighlight !== highlight) {
    setPrevDocUrl(doc.file_url)
    setPrevHighlight(highlight)
    if (highlight) setDesiredPage(highlight.page + 1)
    else if (docChanged) setDesiredPage(1)
    // A → B → A must not revive A's already-destroyed worker proxy.
    // Regression: capstone handoff/verification/review_workflow.e2e.mjs.
    if (docChanged) {
      setError('')
      setLoaded(null)
      setPageSize({ width: 0, height: 0 })
      setPageCount(1)
      setZoomIndex(FIT)
      setRotation(0)
    }
  }

  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setStageWidth(entry.contentRect.width))
    observer.observe(stageRef.current!)
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    stageRef.current?.scrollTo(0, 0)
  }, [doc.file_url, pageNo, rotation])

  // --- PDF 열기. 탭이 바뀔 때마다 이전 문서를 닫아 워커 메모리를 정리한다.
  useEffect(() => {
    if (!isPdf) return
    let cancelled = false
    const task = pdfjs.getDocument({ url: doc.file_url, ...pdfjsOptions() })
    task.promise
      .then((pdf) => {
        if (cancelled) return
        setLoaded({ url: doc.file_url, pdf })
        setPageCount(pdf.numPages)
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e))
      })
    return () => {
      cancelled = true
      void task.destroy()
    }
  }, [doc.file_url, isPdf, attempt])

  // Cancel the old render before reusing the canvas for a page, zoom or document.
  useEffect(() => {
    const canvas = canvasRef.current
    if (!pdf || !canvas || !stageWidth) return
    let cancelled = false
    let task: pdfjs.RenderTask | null = null
    const draw = async () => {
      const page = await pdf.getPage(Math.min(pageNo, pdf.numPages))
      if (cancelled) return
      const base = page.getViewport({ scale: 1, rotation: 0 })
      setPageSize({ width: base.width, height: base.height })
      const pageScale = fitDocumentScale([base], stageWidth, rotation, true) * zoom
      const viewport = page.getViewport({ scale: pageScale, rotation })
      const size = pdfCanvasSize(viewport.width, viewport.height, window.devicePixelRatio || 1)
      canvas.width = size.width
      canvas.height = size.height
      canvas.style.width = `${viewport.width}px`
      canvas.style.height = `${viewport.height}px`
      task = page.render({
        canvas, viewport,
        transform: [size.width / viewport.width, 0, 0, size.height / viewport.height, 0, 0],
      })
      await task.promise
    }
    void draw().catch((e: unknown) => {
      if (!cancelled) setError(e instanceof Error ? e.message : String(e))
    })
    return () => { cancelled = true; task?.cancel() }
  }, [pdf, pageNo, stageWidth, zoom, rotation])

  // --- 하이라이트: 위 렌더 중 조정이 쪽을 옮겨두면 여기서 그 자리로 스크롤한다 (R4.3)
  useEffect(() => {
    if (!highlight) return
    markRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [highlight, pageSize, scale, rotation])

  const box =
    highlight && highlight.page + 1 === pageNo && pageSize.width
      ? place(highlight, pageSize.width, pageSize.height, scale, rotation)
      : null

  return (
    <div className="viewer">
      <div className="viewer__bar">
        <span className="viewer__name">{doc.file_name}</span>
        {isPdf && pageCount > 1 && (
          <span className="viewer__pages">
            <button type="button" aria-label="이전 쪽" onClick={() => setDesiredPage(Math.max(1, pageNo - 1))}>
              ‹
            </button>
            {pageNo} / {pageCount}
            <button
              type="button"
              aria-label="다음 쪽"
              onClick={() => setDesiredPage(Math.min(pageCount, pageNo + 1))}
            >
              ›
            </button>
          </span>
        )}
        <span className="viewer__spacer" />
        <button type="button" onClick={() => setZoomIndex(FIT)}>너비 맞춤</button>
        <button
          type="button"
          disabled={zoomIndex === 0}
          onClick={() => setZoomIndex((i) => Math.max(0, i - 1))}
          aria-label="축소"
        >
          −
        </button>
        <span className="viewer__zoom">{Math.round(zoom * 100)}%</span>
        <button
          type="button"
          disabled={zoomIndex === ZOOM_STEPS.length - 1}
          onClick={() => setZoomIndex((i) => Math.min(ZOOM_STEPS.length - 1, i + 1))}
          aria-label="확대"
        >
          ＋
        </button>
        <button
          type="button"
          onClick={() => setRotation((r) => (((r + 90) % 360) as Rotation))}
          aria-label="회전"
        >
          ↻
        </button>
        {/* R4.1의 예외(12-17 사용자 결정, D20 전 기본값): 보고 있는 원본을 같은 inline 주소로 저장한다.
            Chrome·Edge는 download 속성대로 저장하고, inline을 앞세우는 브라우저는 새 탭에서 연다. */}
        <a
          className={iconOnlySave ? 'viewer__save-icon' : 'viewer__save'}
          href={doc.file_url}
          download={doc.file_name}
          target="_blank"
          rel="noopener noreferrer"
          title={iconOnlySave ? '원본 내려받기 · 보관·파기는 기관 기준을 따릅니다.' : '이 원본 파일을 이 PC에 저장합니다. 보관·파기는 기관 기준을 따릅니다.'}
          aria-label={`${doc.label} 원본 내려받기`}
        >
          {iconOnlySave ? (
            <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor"
              strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" />
            </svg>
          ) : '내려받기'}
        </a>
      </div>

      {isPdf && !pdf && !error && <p role="status">원본을 불러오고 있습니다.</p>}
      {error && <div className="viewer__error" role="alert">
        <p>원본을 열지 못했습니다. 접근 권한과 파일을 확인해 주세요.</p>
        <button type="button" onClick={() => { setError(''); setLoaded(null); setAttempt(a => a + 1) }}>다시 시도</button>
      </div>}

      <div ref={stageRef} className="viewer__stage" tabIndex={0} role="region" aria-label="원본 문서 보기">
        <div key={JSON.stringify([doc.file_url, pageNo, attempt])} className="viewer__paper">
          {isPdf ? (
            <canvas ref={canvasRef} className="viewer__canvas" aria-label={`${pageNo}쪽 원본`} />
          ) : (
            <ImagePage doc={doc} width={pageSize.width * scale} height={pageSize.height * scale}
              rotation={rotation} onSize={setPageSize} onError={() => setError('image')} />
          )}
          {box && (
            <div
              ref={markRef}
              className="viewer__mark"
              style={{
                left: `${box.left}px`,
                top: `${box.top}px`,
                width: `${box.width}px`,
                height: `${box.height}px`,
              }}
            >
              {highlightLabel && <span className="viewer__mark-tag">{highlightLabel}</span>}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

/** 회전 전후 모두 화면에 표시되는 크기만큼만 스크롤 영역을 차지한다. */
function ImagePage({
  doc,
  width,
  height,
  rotation,
  onSize,
  onError,
}: {
  doc: OfficerDocument
  width: number
  height: number
  rotation: Rotation
  onSize: (size: { width: number; height: number }) => void
  onError: () => void
}) {
  const turned = rotation === 90 || rotation === 270
  const x = rotation === 90 ? height : rotation === 180 ? width : 0
  const y = rotation === 180 ? height : rotation === 270 ? width : 0
  return (
    <div style={{ overflow: 'hidden', width: turned ? height : width, height: turned ? width : height }}>
    <img
      className="viewer__image"
      src={doc.file_url}
      alt={`${doc.label} 원본`}
      style={{ width, height, transform: `translate(${x}px, ${y}px) rotate(${rotation}deg)` }}
      onError={onError}
      onLoad={(e) =>
        onSize({
          width: e.currentTarget.naturalWidth,
          height: e.currentTarget.naturalHeight,
        })
      }
    />
    </div>
  )
}
