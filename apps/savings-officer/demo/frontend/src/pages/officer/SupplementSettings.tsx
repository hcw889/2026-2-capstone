import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import type { SettingsMenu } from './IntakeControl.tsx'
import { fetchOfficerCriteria, saveSupplementPolicy, type OfficerCriteria } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'

export default function SupplementSettings({ menu }: { menu: SettingsMenu }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [current, setCurrent] = useState<OfficerCriteria | null>(null)
  const [allowed, setAllowed] = useState(false)
  const [days, setDays] = useState('7')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const generation = useRef(0)
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 5000)
    return () => window.clearTimeout(timer)
  }, [notice])

  const open = async () => {
    menu.close()
    const id = ++generation.current
    setCurrent(null)
    setNotice('')
    setError('')
    dialog.current?.showModal()
    try {
      const { current: criteria } = await fetchOfficerCriteria()
      if (id !== generation.current) return
      setCurrent(criteria)
      setAllowed(criteria.supplement.allowed)
      setDays(String(criteria.supplement.days ?? 7))
    } catch {
      if (id === generation.current) setError('보완 설정을 불러오지 못했습니다. 닫고 다시 열어 주세요.')
    }
  }
  const duration = allowed ? Number(days) : null
  const invalid = duration !== null && (!Number.isInteger(duration) || duration < 1 || duration > 365)
  const changed = current && (allowed !== current.supplement.allowed || duration !== current.supplement.days)
  const save = async (event: FormEvent) => {
    event.preventDefault()
    if (!current || busy || invalid || !changed) return
    setBusy(true)
    setError('')
    try {
      await saveSupplementPolicy(current, duration)
      setNotice(allowed ? '새 신청에 보완 요청을 허용했습니다.' : '새 신청의 보완 요청을 해제했습니다.')
      dialog.current?.close()
    } catch (cause) {
      setError(cause instanceof HttpError && cause.status === 409
        ? '다른 담당자가 기준을 변경했습니다. 닫고 최신 설정을 확인해 주세요.'
        : '저장 결과를 확인하지 못했습니다. 닫고 설정을 다시 확인해 주세요.')
    } finally { setBusy(false) }
  }
  return <>
    {notice && <span role="status">{notice}</span>}
    {createPortal(<button type="button" aria-haspopup="dialog" onClick={open}>보완 설정</button>, menu.host)}
    <dialog ref={dialog} className="intake-dialog" aria-labelledby="supplement-settings-title"
      onCancel={event => { if (busy) event.preventDefault() }}>
      <form onSubmit={save}>
        <h2 id="supplement-settings-title">보완 설정</h2>
        <p>저장 후 새로 만든 신청에만 적용됩니다. 기존 신청과 진행 중인 보완 요청은 유지됩니다.</p>
        {!current && !error && <p role="status">설정을 불러오는 중입니다.</p>}
        {current && <fieldset disabled={busy}>
          <label className="intake-toggle">
            <input type="checkbox" role="switch" checked={allowed} onChange={e => setAllowed(e.target.checked)} />
            서류 보완 허용
          </label>
          <div className="intake-dates">
            <label>보완 기간(일)<input type="number" min={1} max={365} required disabled={!allowed}
              value={days} onChange={e => setDays(e.target.value)} /></label>
          </div>
          <p>시군 담당자가 요청한 시각부터 기한을 계산합니다. 접수 마감 후에도 기한 안에는 요청받은 서류만 다시 제출할 수 있습니다.</p>
        </fieldset>}
        {error && <p role="alert" className="notice notice--danger">{error}</p>}
        <div className="intake-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => dialog.current?.close()}>닫기</button>
          <button type="submit" className="btn btn--primary" disabled={busy || invalid || !changed}>
            {busy ? '저장 중' : '설정 저장'}
          </button>
        </div>
      </form>
    </dialog>
  </>
}
