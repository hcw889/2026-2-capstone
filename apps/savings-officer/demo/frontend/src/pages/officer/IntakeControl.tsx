import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { fetchOfficerIntake, saveOfficerIntake, type OfficerIntake } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'
import './intake.css'

const phases = {
  upcoming: ['접수 예정', 'info'],
  open: ['접수 중', 'success'],
  closed: ['접수 마감', 'neutral'],
}
const display = (value: string) => value.replace('T', ' ')

export type SettingsMenu = { host: HTMLDivElement; close: () => void }

export default function IntakeControl({ menu }: { menu: SettingsMenu | null }) {
  const [current, setCurrent] = useState<OfficerIntake | null>(null)
  const [editing, setEditing] = useState(false)
  const [failed, setFailed] = useState(false)
  const [retry, setRetry] = useState(0)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (editing) return
    let active = true
    let loading = false
    let timer: number
    const refresh = async () => {
      if (loading) return
      loading = true
      window.clearTimeout(timer)
      let delay = 30000
      try {
        const result = await fetchOfficerIntake()
        if (active) { setCurrent(result); setFailed(false); delay = result.refresh_ms }
      } catch {
        if (active) setFailed(true)
      } finally {
        loading = false
        if (active) timer = window.setTimeout(refresh, delay)
      }
    }
    void refresh()
    window.addEventListener('focus', refresh)
    return () => { active = false; window.clearTimeout(timer); window.removeEventListener('focus', refresh) }
  }, [editing, retry])
  useEffect(() => {
    if (!saved) return
    const timer = window.setTimeout(() => setSaved(false), 4000)
    return () => window.clearTimeout(timer)
  }, [saved])

  const action = menu && createPortal(
    <button type="button" aria-haspopup="dialog" disabled={!current || failed}
      onClick={() => { menu.close(); setSaved(false); setEditing(true) }}>신청 기간 설정</button>, menu.host,
  )
  if (failed) return <div className="intake">{action}<button type="button" className="btn btn--sm" onClick={() => setRetry(n => n + 1)}>접수 상태 다시 확인</button></div>
  if (!current) return <div className="intake">{action}<span className="muted">접수 상태 확인 중</span></div>
  const [label, tone] = phases[current.phase]
  return <div className="intake">
    {action}
    {saved && <span role="status">설정을 저장했습니다.</span>}
    <span className={'officer__phase officer__phase--' + tone}>{label}{!current.enabled && ' · 기간 제한 없음'}</span>
    {editing && <IntakeDialog current={current} onClose={next => {
      if (next) { setCurrent(next); setSaved(true) }
      setEditing(false)
    }} />}
  </div>
}

function IntakeDialog({ current, onClose }: { current: OfficerIntake; onClose: (next?: OfficerIntake) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [enabled, setEnabled] = useState(current.enabled)
  const [start, setStart] = useState(current.starts_at)
  const [end, setEnd] = useState(current.ends_at)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])
  const invalid = !start || !end || start >= end
  const changed = enabled !== current.enabled || start !== current.starts_at || end !== current.ends_at
  const save = async (event: FormEvent) => {
    event.preventDefault()
    if (!current.can_edit || busy || invalid || !changed) return
    setBusy(true)
    setError('')
    try {
      const result = await saveOfficerIntake({ version: current.version, enabled, starts_at: start, ends_at: end })
      onClose(result)
    } catch (cause) {
      const code = cause instanceof HttpError ? cause.status : 0
      setError(code === 409 ? '다른 관리자가 변경했습니다. 창을 닫고 최신 설정을 다시 확인해 주세요.'
        : code === 403 ? '센터 관리자로 다시 로그인해 주세요.'
        : '저장 결과를 확인하지 못했습니다. 창을 닫고 설정을 다시 확인해 주세요.')
      setBusy(false)
    }
  }
  return <dialog ref={dialog} className="intake-dialog" aria-labelledby="intake-title"
    onCancel={event => { event.preventDefault(); if (!busy) onClose() }}>
    <form onSubmit={save}>
      <h2 id="intake-title">신청 기간 설정</h2>
      <p>전북청년 함께 두배적금 · 한국 시간 기준</p>
      {!current.can_edit && <p className="notice notice--info">설정을 변경하려면 센터 관리자 비밀번호로 로그인해 주세요.</p>}
      <fieldset disabled={busy || !current.can_edit}>
        <label className="intake-toggle">
          <input type="checkbox" role="switch" checked={enabled} onChange={e => {
            if (!e.target.checked && invalid) { setStart(current.starts_at); setEnd(current.ends_at) }
            setEnabled(e.target.checked)
          }} />
          기간 제한 사용
        </label>
        <div className="intake-dates">
          <label>접수 시작일시<input type="datetime-local" required value={start} disabled={!enabled}
            onChange={e => setStart(e.target.value)} /></label>
          <label>접수 종료일시<input type="datetime-local" required value={end} disabled={!enabled}
            onChange={e => setEnd(e.target.value)} /></label>
        </div>
      </fieldset>
      <p>{enabled ? '시작일시부터 신청할 수 있으며 종료 시각에 신규 신청과 최종 제출이 마감됩니다.'
        : '기간 제한을 끄면 설정한 날짜와 관계없이 언제든 신청할 수 있습니다.'}</p>
      {invalid && <p role="alert" className="notice notice--danger">시작일시와 그보다 늦은 종료일시를 입력해 주세요.</p>}
      {error && <p role="alert" className="notice notice--danger">{error}</p>}
      {current.can_edit && <details>
        <summary>최근 변경 이력 ({current.history.length}건)</summary>
        {current.history.length === 0 && <p>아직 변경 이력이 없습니다.</p>}
        {current.history.map(row => <div className="intake-record" key={row.version}>
          <strong>{display(row.changed_at)} · {row.changed_by}</strong>
          <span>{row.enabled ? '제한 사용' : '제한 해제'} · {display(row.starts_at)} ~ {display(row.ends_at)}</span>
        </div>)}
      </details>}
      <div className="intake-actions">
        <button type="button" className="btn" disabled={busy} onClick={() => onClose()}>닫기</button>
        {current.can_edit && <button type="submit" className="btn btn--primary" disabled={busy || invalid || !changed}>
          {busy ? '저장 중' : '설정 저장'}
        </button>}
      </div>
    </form>
  </dialog>
}
