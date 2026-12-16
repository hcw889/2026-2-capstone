import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { fetchResumeOptions, findSubmittedApplications, type ResumeOption } from '../../api.ts'
import { formatDateTime } from '../../lib/format.ts'
import { ACTIVE_APPLICATION_KEY } from '../../lib/identity-session.ts'
import { routeUrl } from '../../navigation-url.ts'
import './resume-application.css'

function initialStep() {
  try {
    if (/^[1-9][0-9]*$/.test(sessionStorage.getItem(ACTIVE_APPLICATION_KEY) ?? '')) return 'flow'
  } catch { /* 저장소를 쓸 수 없더라도 기존 신청을 확인한다. */ }
  return 'check'
}

// 신청서 컴포넌트가 새 신청을 준비하기 전에 기존 신청을 확인한다.
export default function ResumeApplication({ title, children }: { title: string; children: ReactNode }) {
  const [step, setStep] = useState<'check' | 'failed' | 'verify' | 'missing' | 'flow'>(initialStep)
  const [canStart, setCanStart] = useState(false)
  const [matches, setMatches] = useState<ResumeOption[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (step !== 'check') return
    let active = true
    fetchResumeOptions().then(options => {
      if (!active) return
      setCanStart(options.can_start)
      const returning = /^\/apply\/(mypage|complete)\/?$/.test(window.location.pathname)
      setStep(options.available ? 'verify' : returning ? 'missing' : 'flow')
    }).catch(() => { if (active) setStep('failed') })
    return () => { active = false }
  }, [step])

  const open = (id: number) => {
    try {
      sessionStorage.setItem(ACTIVE_APPLICATION_KEY, String(id))
    } catch {
      setError('브라우저에서 사이트 데이터 저장을 허용한 뒤 다시 시도해 주세요.')
      return
    }
    routeUrl('/apply/mypage', { from: 'complete' }, true)
    setStep('flow')
  }

  const check = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const results = await findSubmittedApplications({
        name: String(fields.get('name')).trim(), birth: String(fields.get('birth')), phone_end: String(fields.get('phone_end')),
      })
      if (results.length === 0) setError('일치하는 신청이 없습니다. 신청 당시 입력한 정보를 확인해 주세요.')
      else if (results.length === 1) open(results[0].id)
      else setMatches(results)
    } catch {
      setError('신청 내역을 조회하지 못했습니다. 잠시 후 다시 시도해 주세요.')
    } finally { setBusy(false) }
  }

  if (step === 'flow') return children
  if (step === 'check') return <div className="flow" role="status">신청 내역을 확인하고 있습니다.</div>
  return <div className="flow"><section className="card resume-application" aria-labelledby="resume-title">
    <strong>{title}</strong>
    <h1 id="resume-title">기존 신청 조회</h1>
    {step === 'failed' ? <>
      <p role="alert">신청 내역을 확인하지 못했습니다.</p>
      <button className="btn" type="button" onClick={() => setStep('check')}>다시 시도</button>
    </> : step === 'missing' ? <p>이 브라우저에서 제출한 신청을 찾지 못했습니다. 신청할 때 사용한 기기와 브라우저에서 다시 열어 주세요.</p>
      : matches.length > 0 ? <>
        <p>마이페이지에서 확인할 신청을 선택해 주세요.</p>
        {matches.map(item => <button className="btn" key={item.id} type="button" onClick={() => open(item.id)}>
          {item.application_no}{item.submitted_at && ' · ' + formatDateTime(item.submitted_at)}
        </button>)}
      </> : <>
        <p>신청 당시 본인인증에 사용한 정보를 입력해 주세요. 마이페이지에서 신청 현황을 확인하고 요청받은 서류를 다시 제출할 수 있습니다.</p>
        <form onSubmit={check} autoComplete="off">
          <label>성명<input className="input" name="name" required maxLength={100} pattern=".*\S.*" /></label>
          <label>생년월일 8자리<input className="input" name="birth" inputMode="numeric" required maxLength={8} pattern="[0-9]{8}" placeholder="예) 20000101" /></label>
          <label>휴대폰 번호 뒤 4자리<input className="input" name="phone_end" inputMode="numeric" required maxLength={4} pattern="[0-9]{4}" /></label>
          <button type="submit" className="btn btn--primary" disabled={busy}>{busy ? '확인 중…' : '마이페이지 열기'}</button>
        </form>
      </>}
    {error && <p role="alert" className="field__error">{error}</p>}
    {canStart && <button className="btn" type="button" disabled={busy}
      onClick={() => { routeUrl('/apply/identity', {}, true); setStep('flow') }}>새 신청 시작</button>}
  </section></div>
}
