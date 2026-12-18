/**
 * 캔버스 전자서명.
 *
 * 신청서와 동의서의 서명 입력을 전자서명으로
 * 대체해 "수기 0건"을 보여주되, 현행 지침과 다르다는 점을 화면에 드러낸다.
 * 전자서명 대체 가능 여부는 TF 확인사항이다.
 */

import { useEffect, useRef, useState } from 'react'
import { signaturePng } from '../lib/signature-image.ts'
import ConfirmDialog from './ConfirmDialog.tsx'

interface Props {
  /** data:image/png;base64,... 또는 빈 문자열 */
  value: string
  onChange: (dataUrl: string) => void
  width?: number
  height?: number
  cropOnSave?: boolean
}

export default function SignaturePad({ value, onChange, width = 260, height = 90, cropOnSave = false }: Props) {
  const ref = useRef<HTMLCanvasElement>(null)
  const drawing = useRef(false)
  const lastDrawn = useRef('')
  const canvasSize = useRef('')
  const imageRequest = useRef(0)
  const [clearing, setClearing] = useState(false)
  const [drawingInk, setDrawingInk] = useState(false)
  const empty = !value && !drawingInk
  // 고해상도 화면에서 획이 흐려지지 않게 캔버스를 화면 배율만큼 크게 잡는다.
  const [dpr] = useState(() => Math.max(1, Math.round(window.devicePixelRatio || 1)))

  // 저장된 서명이 있으면 되살린다 (임시저장 후 복귀 등).
  useEffect(() => {
    const size = `${width}:${height}:${dpr}`
    const sameSize = canvasSize.current === size
    canvasSize.current = size
    if (sameSize && value && value === lastDrawn.current) return
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, height)
    if (!value) { lastDrawn.current = ''; return }
    const img = new Image()
    const request = ++imageRequest.current
    img.onload = () => {
      if (request !== imageRequest.current) return
      const fit = Math.min(width / img.naturalWidth, height / img.naturalHeight)
      const w = img.naturalWidth * fit, h = img.naturalHeight * fit
      ctx.drawImage(img, (width - w) / 2, (height - h) / 2, w, h)
    }
    img.src = value
    return () => { imageRequest.current++ }
  }, [value, width, height, dpr])

  const pos = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: (e.clientX - r.left) * width / r.width, y: (e.clientY - r.top) * height / r.height }
  }

  const start = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const ctx = ref.current?.getContext('2d')
    if (!ctx) return
    imageRequest.current += 1
    e.currentTarget.setPointerCapture(e.pointerId)
    drawing.current = true
    const { x, y } = pos(e)
    ctx.lineWidth = cropOnSave ? 3.2 : 2.2
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = '#111'
    ctx.beginPath()
    ctx.moveTo(x, y)
  }

  const move = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawing.current) return
    const ctx = ref.current?.getContext('2d')
    if (!ctx) return
    const { x, y } = pos(e)
    ctx.lineTo(x, y)
    ctx.stroke()
    setDrawingInk(true)
  }

  const end = () => {
    if (!drawing.current) return
    drawing.current = false
    setDrawingInk(false)
    const canvas = ref.current
    if (!canvas) return
    const png = cropOnSave ? signaturePng(canvas, 8 * dpr) : canvas.toDataURL('image/png')
    if (!png || png === lastDrawn.current) return
    lastDrawn.current = png
    onChange(png)
  }

  const clear = () => {
    const canvas = ref.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    imageRequest.current += 1
    ctx.clearRect(0, 0, width, height)
    setClearing(false)
    lastDrawn.current = ''
    setDrawingInk(false)
    onChange('')
  }

  return (
    <span className="signature-box">
      <span className="signature-frame" style={{ width, height }}>
        <canvas
          ref={ref}
          className="signature-pad"
          width={width * dpr}
          height={height * dpr}
          style={{ width, height }}
          onPointerDown={start}
          onPointerMove={move}
          onPointerUp={end}
          onPointerLeave={end}
          onPointerCancel={end}
          aria-label="전자서명 입력란"
        />
        {empty && (
          <span className="signature-placeholder" aria-hidden="true">
            여기에 서명해 주세요
          </span>
        )}
      </span>
      <span className="signature-actions">
        <button type="button" className="btn btn--quiet btn--small signature-clear" onClick={() => setClearing(true)} disabled={empty}>
          지우기
        </button>
        <span className={empty ? 'signature-state' : 'signature-state signature-state--done'}>
          {empty ? '서명 전' : '서명 완료'}
        </span>
      </span>
      {clearing && <ConfirmDialog title="작성하신 서명을 지우시겠습니까?" confirmLabel="서명 지우기" tone="danger" onCancel={() => setClearing(false)} onConfirm={clear} />}
    </span>
  )
}
