/**
 * 판독 결과 칸의 '판독 방식 · 판정한 때' 한 줄 (묶음 B5, 2026-12-15).
 *
 * 같은 견본인데 날짜에 따라 결과가 달랐던 일(11-26 저녁 견본 고정 판독을 끈 뒤 실제 판독)을 담당자가
 * 화면에서 바로 알 수 있게, 응답에 이미 있는 ocr_tier·ocr_engine·uploaded_at을 담당자가 읽는 말로 옮긴다.
 * 판정을 다시 하지 않고, 모르는 값은 원문 값을 괄호에 남긴다.
 */

const TIER_LABELS: Record<string, string> = {
  fixture: '시연용 고정 판독(견본 전용, 11-26 저녁 이전)',
  pdftext: 'PDF 글자층',
  own: '자체 OCR',
  jbai: '전북AI OCR',
  manual: '판독 안 함(담당자 확인)',
  none: '읽지 못함',
}

const ENGINE_LABELS: Record<string, string> = {
  pdftext: 'PDF 글자층',
  own: '자체 OCR',
  jbai: '전북AI OCR',
}

export function readingSourceLabel(tier: string | null | undefined, engine: string | null | undefined): string | null {
  const t = (tier ?? '').trim()
  const e = (engine ?? '').trim()
  if (!t && !e) return null
  // localocr는 서버 안 판독 계층이다. 실제로 글자를 읽은 엔진 이름으로 보인다.
  if (t === 'localocr') return ENGINE_LABELS[e] ?? (e ? `서버 판독(${e})` : '서버 판독')
  if (TIER_LABELS[t]) return TIER_LABELS[t]
  if (ENGINE_LABELS[e]) return ENGINE_LABELS[e]
  return `기타(${t || e})`
}

/** 'YYYY-MM-DDTHH:MM:SS' → 'YYYY-MM-DD HH:MM'. 형식이 다르면 null. */
export function judgedAtLabel(uploadedAt: string | null | undefined): string | null {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(uploadedAt ?? '')
  return match ? `${match[1]} ${match[2]}` : null
}

export function readingSourceLine(doc: { ocr_tier: string | null; ocr_engine: string | null; uploaded_at: string | null }): string | null {
  const source = readingSourceLabel(doc.ocr_tier, doc.ocr_engine)
  const at = judgedAtLabel(doc.uploaded_at)
  const parts = [source && `판독 방식: ${source}`, at && `판정한 때: ${at}`].filter((part): part is string => Boolean(part))
  return parts.length ? parts.join(' · ') : null
}
