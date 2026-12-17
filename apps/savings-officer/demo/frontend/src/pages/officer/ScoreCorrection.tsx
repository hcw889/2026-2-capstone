import { useState } from 'react'
import { postScoreCorrection, type RoleKey, type ScoreAdjustment, type ScorePoints, type ScoreSheetData } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'
import { SHEET_ROWS, totalPoints as total, samePoints as same } from './score-points.ts'
import './score-correction.css'

interface Props {
  sheet: ScoreSheetData
  adjustment?: ScoreAdjustment | null
  applicationId: number
  revision: number | null
  role: RoleKey
  disabled: boolean
  onSaved: (revision: number) => void
}

const display = (score: number) => score ? score + '점' : '미산정'

export default function ScoreCorrection({ sheet, adjustment, applicationId, revision, role, disabled, onSaved }: Props) {
  const original = Object.fromEntries(sheet.items.map(item => [item.key, item.score]))
  const current = adjustment?.points ?? original
  const [draft, setDraft] = useState<ScorePoints | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const blocked = disabled || busy || revision === null
  const applied = adjustment?.points ? total(current) : sheet.total

  async function save() {
    if (blocked || !draft || same(current, draft) || !reason.trim()) return
    setBusy(true)
    setError('')
    try {
      await postScoreCorrection(applicationId, role, revision, same(draft, original) ? null : draft, reason.trim())
      setDraft(null)
      onSaved(revision)
    } catch (err) {
      setError(err instanceof HttpError && err.status === 409
        ? '심사 상태가 바뀌었거나 수정 한도에 도달했습니다. 최신 심사표를 확인해 주세요.'
        : '저장 결과를 확인할 수 없습니다. 화면을 새로고침해 점수와 이력을 확인해 주세요.')
    } finally {
      setBusy(false)
    }
  }

  return <div className="score-fix">
    <div className="score-summary">
      <strong>{applied}</strong><span>/ {sheet.max_total}점</span>
      {adjustment && !draft && <button className="score-fix__edit" type="button" aria-label="심사표 점수 정정"
        title="심사표 점수 정정" disabled={blocked} onClick={() => { setDraft(current); setReason(''); setError('') }}>
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round">
          <path d="M3 21l4.5-1L21 6.5 17.5 3 4 16.5zM14 6.5l3.5 3.5" />
        </svg>
      </button>}
      {adjustment?.points && <small>담당자 정정 · 자동 산출 {sheet.total}점</small>}
    </div>
    {draft && <form onSubmit={event => { event.preventDefault(); void save() }}>
      <fieldset disabled={blocked}>
        <legend>심사표 점수 정정</legend>
        {SHEET_ROWS.map(row => <label key={row.key}>{row.label}
          <select value={draft[row.key]} onChange={event => setDraft({ ...draft, [row.key]: Number(event.target.value) })}>
            {original[row.key] === 0 && <option value="0">자동 미산정</option>}
            {row.bands.map(([label, score]) => <option key={score} value={score}>
              {score}점 · {label}{original[row.key] === score ? ' (자동)' : ''}
            </option>)}
          </select>
        </label>)}
        <label>정정 사유 (필수)
          <textarea rows={2} required maxLength={300} value={reason} placeholder="개인정보를 제외하고 원본 대조 결과를 적어 주세요."
            onChange={event => setReason(event.target.value)} />
        </label>
        <output>합계 {applied}점 → {total(draft)}점</output>
        <p>순위와 커트라인에 반영됩니다. 동점자 비교 값과 자격 판정은 유지됩니다. 보완 재심사 시 새 자동 점수를 적용합니다.</p>
        {error && <p role="alert">{error}</p>}
        <div className="score-fix__buttons">
          <button type="button" className="btn" disabled={same(draft, original)} onClick={() => setDraft(original)}>자동 점수로 되돌리기</button>
          <button type="button" className="btn" onClick={() => setDraft(null)}>취소</button>
          <button type="submit" className="btn btn--primary" disabled={!reason.trim() || same(current, draft)}>{busy ? '저장 중' : '점수 저장'}</button>
        </div>
      </fieldset>
    </form>}
    {!!adjustment?.history.length && <details>
      <summary>점수 정정 이력 {adjustment.history.length}건</summary>
      {adjustment.history.slice().reverse().map(({ at, role: name, reason: memo, before, after }, index) =>
        <div className="score-fix__entry" key={index}>
          <b>{name} · {total(before)}점 → {total(after)}점</b> <time>{at.replace('T', ' ')}</time>
          {SHEET_ROWS.filter(({ key }) => before[key] !== after[key]).map(({ key, label }) =>
            <div key={key}>{label} {display(before[key])} → {display(after[key])}</div>)}
          <p>{memo}</p>
        </div>)}
    </details>}
  </div>
}
