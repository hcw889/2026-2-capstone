import { useState, type FormEvent } from 'react'
import { updatePosting, type OfficerPosting } from '../../api.ts'
import { changedSettings, periodError, type BuiltinSettings } from './builtin-settings.ts'
import { useOfficerDraftGuard } from './useReviewDraft.ts'

interface Props {
  posting: OfficerPosting
  onSaved: (posting: OfficerPosting) => void
}

export default function BuiltinProgramSettings({ posting, onSaved }: Props) {
  const [draft, setDraft] = useState<BuiltinSettings | null>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const values = draft ?? posting
  const changes = changedSettings(posting, values)
  const dirty = Object.keys(changes).length > 0
  const invalid = periodError(values)
  useOfficerDraftGuard(dirty || saving)

  const edit = (next: BuiltinSettings | null) => {
    setDraft(next)
    setSaved(false)
    setError('')
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving || !dirty || invalid) return
    setSaving(true)
    setError('')
    try {
      const result = await updatePosting(posting.id, changes)
      onSaved(result)
      setDraft(null)
      setSaved(true)
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : '저장하지 못했습니다. 다시 시도해 주세요.')
    } finally {
      setSaving(false)
    }
  }

  return <div className="om om-workspace">
    <form className="om-card om-stack job-settings" onSubmit={submit} aria-label="사업 설정">
      <div>
        <h2>신청 기간과 안내문</h2>
        <p className="om-subtle">저장하면 신청자 화면에 바로 반영됩니다. 사업명과 심사 기준은 유지됩니다.</p>
      </div>
      <div className="job-settings__dates">
        <label>신청 시작일
          <input type="date" value={values.apply_start} required disabled={saving}
            onChange={event => edit({ ...values, apply_start: event.target.value })} />
        </label>
        <label>신청 종료일
          <input type="date" value={values.apply_end} required disabled={saving}
            aria-invalid={!!invalid} aria-describedby={invalid ? 'job-period-error' : undefined}
            onChange={event => edit({ ...values, apply_end: event.target.value })} />
        </label>
      </div>
      {invalid && <p id="job-period-error" className="om-notice" role="alert">{invalid}</p>}
      <label>신청자 안내문
        <textarea rows={9} maxLength={20000} disabled={saving} aria-describedby="job-guidance-hint"
          value={values.guidance_text} onChange={event => edit({ ...values, guidance_text: event.target.value })} />
      </label>
      <p className="om-subtle" id="job-guidance-hint">첫 줄을 먼저 보여주고 나머지는 펼쳐 볼 수 있습니다. 비워 두고 저장하면 기본 안내문이 표시됩니다.</p>
      {error && <p className="om-notice" role="alert">{error}</p>}
      <div className="om-row job-settings__actions">
        <span role="status">{saved ? '변경 사항을 저장했습니다.' : dirty ? '저장하지 않은 변경 사항이 있습니다.' : ''}</span>
        <button type="button" className="btn" disabled={!dirty || saving} onClick={() => edit(null)}>변경 취소</button>
        <button type="submit" className="btn btn--primary" disabled={!dirty || !!invalid || saving}>{saving ? '저장 중' : '저장하기'}</button>
      </div>
    </form>
  </div>
}
