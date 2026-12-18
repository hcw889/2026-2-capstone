import { useEffect, useState } from 'react'
import { deletePosting, fetchOfficerPostings, type OfficerPosting } from '../../api.ts'
import { isPlainClick } from '../../navigation-url.ts'
import { formatPeriod } from '../../posting-format.ts'
import { OfficerConfirm, OfficerDrawer, OfficerMenu } from './OfficerModern.tsx'
import { officerDestination } from './officer-modern-model.ts'
import type { OfficerTab } from './officer-shell-context.ts'
import './officer.css'
import './program-list.css'
import './officer-entry-modern.css'

interface Props { onNew: () => void; onOpen: (posting: OfficerPosting, tab: OfficerTab) => void }
const count = (value: number) => `${value.toLocaleString('ko-KR')}건`
export default function ProgramList({ onNew, onOpen }: Props) {
  const [items, setItems] = useState<OfficerPosting[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [removing, setRemoving] = useState<OfficerPosting | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null)
  useEffect(() => {
    let active = true
    fetchOfficerPostings().then((list) => {
      if (!active) return
      setItems([...list.filter((item) => item.phase === 'draft'), ...list.filter((item) => item.phase !== 'draft')])
    }).catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [attempt])
  const retry = () => { setFailed(false); setItems(null); setAttempt((value) => value + 1) }
  const remove = async (item: OfficerPosting) => {
    setBusy(true); setNotice(null)
    try {
      await deletePosting(item.id)
      setItems((prior) => prior?.filter((row) => row.id !== item.id) ?? prior)
      setNotice({ text: `“${item.title}” 사업을 지웠습니다.`, error: false })
    } catch (problem: unknown) {
      setNotice({ text: problem instanceof Error ? problem.message : '사업을 지우지 못했습니다.', error: true })
    } finally { setBusy(false); setRemoving(null) }
  }
  return <main className="om om-page om-entry-list plist">
    <header className="om-head plist__head"><OfficerDrawer current="list" /><h1 className="plist__title">사업 목록</h1>
      {items && <span className="om-subtle">전체 {items.length.toLocaleString('ko-KR')}개</span>}
      <button type="button" className="btn btn--primary plist__new" onClick={onNew}>새 사업 올리기</button>
    </header>
    {notice && <p className={notice.error ? 'om-notice' : 'om-subtle'} role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    <div className="plist__body">
      {failed || items === null || items.length === 0 ? <div className="om-notice om-row" role={failed ? 'alert' : items === null ? 'status' : undefined}>
        <span>{failed ? '사업 목록을 불러오지 못했습니다.' : items === null ? '사업 목록을 불러오고 있습니다.' : '등록된 사업이 없습니다. ‘새 사업 올리기’에서 공고문과 서식을 등록하세요.'}</span>
        {failed && <button type="button" className="btn" onClick={retry}>다시 시도</button>}
      </div> : <ul className="plist__grid">{items.map((item) => <li key={item.id} className="om-program-card">
        <div className="om-row om-program-top"><span className={`om-chip${item.phase === 'draft' ? ' om-chip--warning' : item.phase === 'open' ? ' om-chip--success' : ''}`}>{item.phase_label}</span>
          <OfficerMenu label={`${item.title} 더보기`} actions={[
            { label: '사업 설정', onSelect: () => onOpen(item, 'settings') },
            ...(item.builtin ? [] : [
              { label: '신청 목록', onSelect: () => onOpen(item, 'applications') },
              {
                label: item.application_count > 0 ? '사업 삭제 (신청서가 있어 불가)' : '사업 삭제',
                danger: true, disabled: busy || item.application_count > 0, onSelect: () => setRemoving(item),
              },
            ]),
          ]} />
        </div>
        <a className="plist__card" href={officerDestination(`/officer/programs/${item.id}`, 'info')} onClick={(event) => {
          if (!isPlainClick(event)) return
          event.preventDefault(); onOpen(item, 'info')
        }}>
          <strong className="plist__name">{item.title}</strong>
          <span className="plist__period">{formatPeriod(item.apply_start, item.apply_end)}</span>
          <span className="plist__stats"><span>신청 <strong>{count(item.application_count)}</strong></span>
            {item.builtin
              ? <span>검토 대기 <strong>{count(item.pending_count)}</strong> · 전용 화면에서 심사</span>
              : <span className={item.needs_check_count > 0 ? 'om-program-pending' : undefined}>확인 필요 <strong>{count(item.needs_check_count)}</strong></span>}
          </span>
        </a>
      </li>)}</ul>}
    </div>
    {removing && <OfficerConfirm title="사업 삭제" busy={busy} onClose={() => setRemoving(null)} onConfirm={() => void remove(removing)}>
      “{removing.title}” 사업을 지울까요? 올린 공고문과 서식도 함께 지워지며 되돌릴 수 없습니다.
    </OfficerConfirm>}
  </main>
}
