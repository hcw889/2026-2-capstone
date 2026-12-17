import { useEffect, useState } from 'react'
import {
  fetchApplication, fetchChecklist, submitSupplement, type DocRequirementRow, type SupplementInfo,
} from '../../api.ts'
import { friendlyError } from '../../lib/error-copy.ts'
import { changedFields, editableValues, GROUPS, type Edits } from './supplement-editor-model.ts'
import { pickProblem } from './resubmit-model.ts'

export function SupplementEditor({ applicationId, request, refresh }: {
  applicationId: number; request: SupplementInfo; refresh: () => void
}) {
  const [initial, setInitial] = useState<Edits | null>(null)
  const [values, setValues] = useState<Edits>({})
  const [slots, setSlots] = useState<DocRequirementRow[]>([])
  const [files, setFiles] = useState<Record<string, File>>({})
  const [dates, setDates] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    Promise.all([fetchApplication(applicationId), fetchChecklist(applicationId)]).then(([app, checklist]) => {
      if (!active) return
      const fields = editableValues(app.form1_json ?? {})
      setInitial(fields)
      setValues(fields)
      setSlots(checklist.items.filter(item => item.upload))
    }).catch(() => { if (active) setError('신청서와 서류 목록을 불러오지 못했습니다.') })
    return () => { active = false }
  }, [applicationId])

  if (!initial) return error
    ? <p role="alert">{error} <button type="button" className="btn" onClick={refresh}>다시 불러오기</button></p>
    : <p role="status">제출한 신청서를 불러오고 있습니다…</p>

  const patch = changedFields(initial, values)
  const edited = GROUPS.flatMap(([, fields]) => fields.filter(([key]) => key in patch).map(([, label]) => label))
  const selected = slots.filter(slot => files[slot.slot_key])
  const missing = selected.find(slot => slot.check_declared_date && !dates[slot.slot_key])
  const total = Object.values(files).reduce((sum, file) => sum + file.size, 0)
  const problem = Object.values(files).map(pickProblem).find(Boolean)
    || (Object.values(files).some(file => file.size > 20 * 1024 ** 2) || total > 50 * 1024 ** 2
      ? '파일당 20MB, 전체 50MB까지 올릴 수 있습니다.' : '')
  const ready = Boolean(edited.length || selected.length) && !problem && !missing
  const change = (key: string, value: string | string[]) => {
    setValues(previous => ({ ...previous, [key]: value }))
    setError('')
  }
  const send = async () => {
    if (!ready || busy) return
    setBusy(true)
    setError('')
    try {
      await submitSupplement(applicationId, request, files, patch, dates)
      refresh()
    } catch (e) {
      setError(friendlyError(e, '보완 제출을 마치지 못했습니다. 신청 현황을 확인해 주세요.'))
      setBusy(false)
    }
  }
  return <fieldset className="mypage__editor" disabled={busy}>
    <legend className="sr-only">보완 내용 작성</legend>
    <details>
      <summary>신청서 수정 {edited.length > 0 && <small> · {edited.length}개 항목 변경</small>}</summary>
      <p>본인인증 정보와 동의·서명은 유지됩니다. 수정할 항목만 바꿔 주세요.</p>
      {GROUPS.map(([title, fields]) => <div key={title} className="mypage__edit-group">
        <h4>{title}</h4>
        {fields.map(([key, label, type]) => {
          if (key === 'householdSizeCount' && values.householdSize !== '10인 이상') return null
          const value = values[key]
          if (Array.isArray(value) && Array.isArray(type)) return <fieldset key={key}>
            <legend>{label}</legend>
            {type.map(option => <label key={option} className="check">
              <input type="checkbox" checked={value.includes(option)} onChange={event =>
                change(key, event.target.checked ? [...value, option] : value.filter(item => item !== option))} />
              {option}
            </label>)}
          </fieldset>
          return <label key={key} className="field">
            <span className="field__label">{label}{key in patch && ' · 수정됨'}</span>
            {type && typeof type !== 'string'
              ? <select className="select" value={value} onChange={event => change(key, event.target.value)}>
                <option value="">선택해 주세요</option>
                {typeof value === 'string' && value && !type.includes(value) && <option>{value}</option>}
                {type.map(option => <option key={option}>{option}</option>)}
              </select>
              : <input className="input" type={type ?? 'text'} maxLength={key === 'householdSizeCount' ? 2 : 300}
                value={value} onChange={event => change(key, event.target.value)} />}
          </label>
        })}
      </div>)}
      <button type="button" className="btn btn--quiet" disabled={!edited.length}
        onClick={() => { setValues(initial); setError('') }}>신청서 수정 취소</button>
    </details>
    <details>
      <summary>서류 추가·교체 {selected.length > 0 && <small> · {selected.length}개 선택</small>}</summary>
      <p>선택하지 않은 서류는 그대로 유지됩니다. PDF·JPG·PNG 파일당 20MB, 전체 50MB까지 가능합니다.</p>
      {slots.map(slot => {
        const key = slot.slot_key
        const file = files[key]
        return <div className="mypage__target" key={key}>
          <strong>{slot.label}</strong>
          {slot.documents.length > 0 && <small>기존 파일 · {slot.documents.map(doc => doc.file_name).join(', ')}</small>}
          {file ? <>
            <p>선택한 파일 · {file.name}</p>
            {slot.check_declared_date && <label className="field">
              <span className="field__label">{slot.label} {slot.date_basis_label}</span>
              <input className="input" type="date" value={dates[key] ?? ''}
                onChange={event => { setDates({ ...dates, [key]: event.target.value }); setError('') }} />
            </label>}
            <button type="button" className="btn" onClick={() => {
              const next = { ...files }
              delete next[key]
              setFiles(next)
              setDates({ ...dates, [key]: '' })
              setError('')
            }}>선택 취소</button>
          </> : <input type="file" aria-label={slot.label + ' 보완 파일'} accept=".pdf,.jpg,.jpeg,.png"
            onChange={event => {
              const picked = event.target.files?.[0]
              if (picked) setFiles({ ...files, [key]: picked })
              setError('')
            }} />}
        </div>
      })}
    </details>
    {edited.length > 0 && <p>수정 항목 · {edited.join(', ')}</p>}
    {selected.length > 0 && <p>제출 서류 · {selected.map(slot => slot.label).join(', ')}</p>}
    {problem && <p role="alert">{problem}</p>}
    {missing && <p>{missing.label}의 {missing.date_basis_label}을 입력해 주세요.</p>}
    {error && <p role="alert">{error} <button type="button" className="btn" onClick={refresh}>신청 현황 확인</button></p>}
    {ready && <small>제출하면 변경 내용으로 다시 심사합니다. 제출 후에는 직접 수정할 수 없습니다.</small>}
    <button type="button" className="btn btn--primary" disabled={!ready || busy} onClick={() => void send()}>
      {busy ? '보완 내용 확인 중…' : '보완 제출'}
    </button>
  </fieldset>
}
