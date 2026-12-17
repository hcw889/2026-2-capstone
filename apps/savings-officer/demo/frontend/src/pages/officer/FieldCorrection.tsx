/**
 * 판독값 수정(12-17, 도청 회의 요청).
 *
 * OCR이 원본과 다르게 읽은 글자 한 줄 값을 담당자가 고친다. 고친 값은 역할·시각과 함께 기록으로 남고,
 * 원래 판독값·서류 판정·심사표 점수는 바뀌지 않는다(다시 계산하지 않음). 저장은 심사 버전(revision)을 확인한다.
 */
import { useId, useState } from 'react'
import { postFieldCorrection, type OfficerFieldCorrection, type RoleKey } from '../../api.ts'
import { MAX_CORRECTION_LENGTH, correctionError, correctionInputError, correctionMeta, correctionStartValue, normalizeCorrection } from './field-correction.ts'
import './field-correction.css'

/** 고친 값이 있는 칸: 고친 값을 앞에, 원래 판독값과 누가·언제를 아래에 보인다. */
export function CorrectedValue({ correction, originalText }: { correction: OfficerFieldCorrection; originalText: string }) {
  const meta = correctionMeta(correction)
  return <div className="field-fix__shown">
    <span className="field-fix__value">{correction.value}</span>
    <span className="field-fix__badge">담당자 수정</span>
    <small className="field-fix__original">판독값: {originalText}{meta && ` · ${meta}`}</small>
  </div>
}

interface EditorProps {
  applicationId: number
  documentId: number
  field: string
  label: string
  raw: unknown
  correction: OfficerFieldCorrection | undefined
  role: RoleKey
  revision: number | null
  disabled: boolean
  /** 저장이 끝나면 화면이 최신 심사 상태를 다시 읽는다(앞 revision을 넘긴다). */
  onSaved: (previousRevision: number, notice: string) => void
}

export default function FieldCorrectionEditor({ applicationId, documentId, field, label, raw, correction, role, revision, disabled, onSaved }: EditorProps) {
  const uid = useId()
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const current = correctionStartValue(raw, correction)
  const blocked = disabled || busy || revision === null

  const start = () => { setValue(current); setError(''); setEditing(true) }
  const send = async (next: string | null, notice: string) => {
    if (revision === null) return
    setBusy(true)
    setError('')
    try {
      await postFieldCorrection(applicationId, documentId, field, next, role, revision)
      setEditing(false)
      onSaved(revision, notice)
    } catch (reason) {
      setError(correctionError(reason))
    } finally {
      setBusy(false)
    }
  }
  const save = () => {
    const problem = correctionInputError(value, current)
    if (problem) { setError(problem); return }
    void send(normalizeCorrection(value), `'${label}' 판독값 수정을 저장했습니다. 원래 판독값과 판정·점수는 그대로입니다.`)
  }

  if (!editing) {
    return <span className="field-fix__actions">
      <button type="button" className="btn btn--sm" disabled={blocked} onClick={start}
        aria-label={`${label} 판독값 수정`}>수정</button>
      {correction && <button type="button" className="btn btn--sm" disabled={blocked}
        onClick={() => void send(null, `'${label}'을(를) 원래 판독값으로 되돌렸습니다.`)}>판독값으로 되돌리기</button>}
      {error && <span className="field-fix__error" role="alert">{error}</span>}
    </span>
  }
  return <form className="field-fix__form" onSubmit={(event) => { event.preventDefault(); save() }}>
    <label className="sr-only" htmlFor={`${uid}-input`}>{label} 고친 값</label>
    <input id={`${uid}-input`} type="text" value={value} maxLength={MAX_CORRECTION_LENGTH} autoFocus
      aria-describedby={error ? `${uid}-error` : undefined} disabled={busy}
      onChange={(event) => setValue(event.target.value)}
      onKeyDown={(event) => { if (event.key === 'Escape') { event.preventDefault(); setEditing(false); setError('') } }} />
    <button type="submit" className="btn btn--primary btn--sm" disabled={busy}>{busy ? '저장 중' : '저장'}</button>
    <button type="button" className="btn btn--sm" disabled={busy} onClick={() => { setEditing(false); setError('') }}>취소</button>
    {error && <span id={`${uid}-error`} className="field-fix__error" role="alert">{error}</span>}
  </form>
}
