import { useEffect, useState, type FormEvent } from 'react'
import { fetchArrearsRules, postArrearsCheck, type RoleKey } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'
import ArrearsSheetButton from './ArrearsSheetButton.tsx'
import {
  ARREARS_ACCEPT, STATUS_LABELS, STATUS_ORDER, canUseArrears, defaultMonth, filterParticipants, formatDay, formatDifference,
  formatWon, looksInDevelopment, monthOk,
  type ArrearsFilter, type ArrearsResult, type ArrearsRules,
} from './arrears-model.ts'
import './arrears.css'

const FALLBACK_DUE_DAYS = [{ day: 15, label: '15일 납입 확인' }, { day: 20, label: '20일 최종 마감' }]

/**
 * 적립금 납입 확인(묶음 B4). 참여자 명부와 은행 입금 내역 파일을 서버에 보내 미납·금액 차이·확인 필요·납입을 받는다.
 * 결과는 이 화면의 상태에만 둔다(서버·브라우저 저장소에 남기지 않음). 역할·시군을 바꾸면 지운다.
 */
export default function ArrearsCheck({ role, regions, defaultRegion, onBack }: {
  role: RoleKey; regions: string[]; defaultRegion?: string; onBack: () => void
}) {
  const [rules, setRules] = useState<ArrearsRules | null>(null)
  const [month, setMonth] = useState(() => defaultMonth(new Date()))
  const [dueDay, setDueDay] = useState(15)
  const [region, setRegion] = useState(defaultRegion ?? '')
  const [roster, setRoster] = useState<File | null>(null)
  const [deposits, setDeposits] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ArrearsResult | null>(null)
  const [filter, setFilter] = useState<ArrearsFilter>('all')
  const usable = canUseArrears(role)

  useEffect(() => {
    if (!usable) return
    let active = true
    fetchArrearsRules(role).then(data => { if (active) setRules(data) }).catch(() => { /* 기준값은 안내용이다. 대조는 서버가 다시 확인한다 */ })
    return () => { active = false }
  }, [role, usable])

  const regionList = rules?.regions.length ? rules.regions : regions
  // 시군 역할의 기본 시군: 목록에서 고른 시군, 없으면 정원 표의 첫 시군(효과로 상태를 바꾸지 않고 렌더 때 정한다).
  const pickedRegion = role === 'city' ? (region && regionList.includes(region) ? region : regionList[0] ?? '') : ''

  if (!usable) {
    return <section className="arrears">
      <p className="arrears__notice">적립금 납입 확인은 시군·도 역할에서 쓰는 기능입니다. 위 역할 줄에서 시군이나 도·청년허브센터를 고르세요.</p>
      <button type="button" className="btn btn--sm" onClick={onBack}>신청 심사로 돌아가기</button>
    </section>
  }

  const monthly = rules?.monthly_amount ?? 100000
  const ready = monthOk(month) && roster !== null && deposits !== null && (role !== 'city' || pickedRegion !== '')
  const clear = () => { setResult(null); setError(''); setFilter('all') }
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!ready || busy || !roster || !deposits) return
    setBusy(true); setError(''); setResult(null); setFilter('all')
    try {
      setResult(await postArrearsCheck({ role, region: pickedRegion, month, dueDay, roster, deposits }))
    } catch (reason) {
      setError(reason instanceof HttpError && reason.status !== 401 ? reason.message
        : reason instanceof DOMException && reason.name === 'TimeoutError' ? '대조가 오래 걸려 멈췄습니다. 잠시 후 다시 시도해 주세요.'
        : '대조하지 못했습니다. 잠시 후 다시 시도해 주세요.')
    } finally { setBusy(false) }
  }
  const pick = (setter: (file: File | null) => void) => (event: { currentTarget: HTMLInputElement }) => {
    setter(event.currentTarget.files?.[0] ?? null); clear()
  }
  const pdfHint = [roster, deposits].some(file => file && looksInDevelopment(file.name))

  return <section className="arrears" aria-labelledby="arrears-title">
    <header className="arrears__head">
      <h2 id="arrears-title">적립금 납입 확인</h2>
      <p>참여자 명부와 은행 입금 내역 파일을 맞춰 대상 월 기준일까지의 미납·금액 차이를 가립니다. 올린 파일과 결과는 서버에 남지 않습니다.
        문자는 보내지 않습니다(결과를 엑셀로 저장해 안내에 씁니다).</p>
    </header>

    <form className="arrears__form" onSubmit={(event) => { void submit(event) }}>
      <div className="arrears__fields">
        <label className="arrears__field">대상 월
          <input type="month" value={month} required onChange={(event) => { setMonth(event.currentTarget.value); clear() }} />
        </label>
        <fieldset className="arrears__field arrears__due">
          <legend>기준일</legend>
          {(rules?.due_days ?? FALLBACK_DUE_DAYS).map(option => <label key={option.day}>
            <input type="radio" name="arrears-due" value={option.day} checked={dueDay === option.day}
              onChange={() => { setDueDay(option.day); clear() }} />{option.label}
          </label>)}
        </fieldset>
        {role === 'city' && <label className="arrears__field">시군
          <select value={pickedRegion} onChange={(event) => { setRegion(event.currentTarget.value); clear() }}>
            {regionList.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>}
      </div>
      <div className="arrears__files">
        <label className="arrears__file"><span className="arrears__file-title">참여자 명부</span>
          <input type="file" accept={ARREARS_ACCEPT} onChange={pick(setRoster)} />
          <small>엑셀(.xlsx)·CSV. 열: 성명(필수)·생년월일·시군·읍면동·적립계좌번호</small>
        </label>
        <label className="arrears__file"><span className="arrears__file-title">입금 내역</span>
          <input type="file" accept={ARREARS_ACCEPT} onChange={pick(setDeposits)} />
          <small>엑셀(.xlsx)·CSV. 열: 거래일자·입금액·입금자명(의뢰인)·계좌번호</small>
        </label>
      </div>
      <p className="arrears__assume">
        가정값: 월 납입액 {formatWon(monthly)}(공고문). 열 이름은 별칭으로 찾습니다(실제 농협 파일 양식은 도청 확인 전).
        사진·PDF(인쇄본) 판독은 <strong>개발 중</strong>입니다.
      </p>
      {pdfHint && <p className="arrears__notice" role="status">사진·PDF 판독은 개발 중입니다. 엑셀(.xlsx)이나 CSV로 저장해 올려 주세요.</p>}
      <div className="arrears__submit">
        <button type="submit" className="btn btn--primary" disabled={!ready || busy}>{busy ? '대조하는 중…' : '대조하기'}</button>
        {busy && <span role="status">파일을 읽고 명부와 맞추는 중입니다.</span>}
      </div>
      {error && <p className="officer__error" role="alert">{error}</p>}
    </form>

    {result && <ArrearsResultView result={result} filter={filter} onFilter={setFilter} />}
  </section>
}

function ArrearsResultView({ result, filter, onFilter }: {
  result: ArrearsResult; filter: ArrearsFilter; onFilter: (next: ArrearsFilter) => void
}) {
  const rows = filterParticipants(result.participants, filter)
  const { summary } = result
  return <div className="arrears__result" aria-live="polite">
    <div className="arrears__summary" role="group" aria-label="상태별 인원(누르면 표를 거릅니다)">
      {STATUS_ORDER.map(status => <button key={status} type="button" aria-pressed={filter === status}
        className={`arrears__chip arrears__chip--${status}${filter === status ? ' arrears__chip--on' : ''}`}
        onClick={() => onFilter(filter === status ? 'all' : status)}>
        {STATUS_LABELS[status]} <strong>{summary[status]}</strong>
      </button>)}
      <span className="arrears__chip arrears__chip--loose">명단과 맞지 않은 입금 <strong>{summary.unmatched_deposits}</strong></span>
      <ArrearsSheetButton sheet={result.sheet} count={summary.total} />
    </div>
    <p className="arrears__period">
      {result.month} · {formatDay(result.period.from)} ~ {formatDay(result.period.to)}(기준일 {result.due_day}일) ·
      {' '}{result.scope.region ?? '14개 시군 전체'} · 명부 {result.roster.in_scope}명 · 월 납입액 {formatWon(result.monthly_amount)}
    </p>
    {result.warnings.length > 0 && <ul className="arrears__warnings">{result.warnings.map(text => <li key={text}>{text}</li>)}</ul>}

    <div className="arrears__table-wrap">
      <table className="arrears__table">
        <caption>참여자 {rows.length}명{filter !== 'all' ? ` (${STATUS_LABELS[filter]}만)` : ''}</caption>
        <thead><tr>
          <th scope="col">상태</th><th scope="col">성명</th><th scope="col">생년월일</th><th scope="col">시군 · 읍면동</th>
          <th scope="col">기준일까지 입금</th><th scope="col">차이</th><th scope="col">맞춘 근거</th><th scope="col">확인할 점</th>
        </tr></thead>
        <tbody>
          {rows.map(person => <tr key={`${person.row}:${person.name}`}>
            <td><span className={`arrears__status arrears__status--${person.status}`}>{person.status_label}</span></td>
            <td>{person.name}{person.roster_no && <small className="arrears__muted"> {person.roster_no}</small>}</td>
            <td>{person.birth ?? '—'}</td>
            <td>{[person.region, person.town].filter(Boolean).join(' ') || '—'}</td>
            <td className="arrears__num">{formatWon(person.paid)}
              {person.deposits.filter(d => d.counted).map(d => <small key={d.row} className="arrears__muted arrears__deposit">
                {formatDay(d.date)} {d.amount !== null ? formatWon(d.amount) : ''} · 행 {d.row}</small>)}
            </td>
            <td className={`arrears__num${person.status === 'needs_review' ? ' arrears__muted' : person.difference < 0 ? ' arrears__minus' : person.difference > 0 ? ' arrears__plus' : ''}`}>
              {formatDifference(person.difference)}</td>
            <td>{person.match_label || '—'}</td>
            <td>{person.notes.length ? <ul className="arrears__notes">{person.notes.map(note => <li key={note}>{note}</li>)}</ul> : '—'}</td>
          </tr>)}
          {rows.length === 0 && <tr><td colSpan={8} className="arrears__muted">이 상태의 참여자가 없습니다.</td></tr>}
        </tbody>
      </table>
    </div>

    {result.unmatched.length > 0 && <div className="arrears__table-wrap">
      <table className="arrears__table arrears__table--loose">
        <caption>명단과 맞지 않은 입금 {result.unmatched.length}건 — 가족 명의 입금일 수 있으니 미납 안내 전에 확인하세요</caption>
        <thead><tr><th scope="col">행</th><th scope="col">입금일</th><th scope="col">입금자</th><th scope="col">계좌</th>
          <th scope="col">금액</th><th scope="col">이유</th></tr></thead>
        <tbody>{result.unmatched.map(item => <tr key={item.row}>
          <td>{item.row}</td><td>{formatDay(item.date)}</td><td>{item.name || '—'}</td><td>{item.account_tail || '—'}</td>
          <td className="arrears__num">{item.amount !== null ? formatWon(item.amount) : '—'}</td><td>{item.reason}</td>
        </tr>)}</tbody>
      </table>
    </div>}

    <details className="arrears__reading">
      <summary>읽은 방식과 가정값</summary>
      <ul>
        <li>참여자 명부: {result.roster.format.toUpperCase()}{result.roster.encoding ? `(${result.roster.encoding})` : ''},
          {' '}머리글 {result.roster.header_row}행, {result.roster.rows}명 중 범위 안 {result.roster.in_scope}명.
          {' '}찾은 열: {Object.values(result.roster.columns).join(' · ')}</li>
        <li>입금 내역: {result.deposits.format.toUpperCase()}{result.deposits.encoding ? `(${result.deposits.encoding})` : ''},
          {' '}머리글 {result.deposits.header_row}행, {result.deposits.rows}줄 — 기준일까지 {result.deposits.counted} · 기준일 뒤 {result.deposits.after_due}
          {' '}· 다른 달 {result.deposits.other_month} · 출금 {result.deposits.withdrawals} · 합계 줄 {result.deposits.summary_rows}
          {' '}· 읽지 못함 {result.deposits.unreadable} · 다른 시군 {result.deposits.out_of_scope}.
          {' '}찾은 열: {Object.values(result.deposits.columns).join(' · ')}</li>
        {result.assumptions.map(text => <li key={text}>{text}</li>)}
      </ul>
    </details>
  </div>
}
