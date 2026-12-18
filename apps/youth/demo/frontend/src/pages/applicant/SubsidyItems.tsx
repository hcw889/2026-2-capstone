/**
 * 지원 항목 선택 · 예상 지원금 (P5).
 *
 * 사업계획서가 "면접비, 정장비, 사진비, 자격증 응시료 지원(복수선택가능)"이라
 * 적었으므로, 이 화면의 입력은 항목 하나가 아니라 **항목 × 회차 × 영수증 금액**이다.
 *
 * 화면이 지키는 것 둘:
 *   1. 고르는 즉시 추가서류가 몇 장 늘어나는지 보인다 (R6.3)
 *   2. 영수증을 적는 즉시 **실지급액**이 보인다 (R6.2)
 *      — "70,000원 결제했는데 왜 50,000원인가"를 묻지 않게 하는 것이 전부다.
 */

import { useEffect, useRef, useState } from 'react'
import { Skeleton, SkeletonBlock, SkeletonLine } from '../../components/Skeleton.tsx'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'

import {
  fetchSubsidyItems,
  saveSubsidyItems,
  type SubsidyCatalogItem,
  type SubsidySelection,
  type SubsidyState,
} from '../../api.ts'
import useBeforeUnload from '../../hooks/useBeforeUnload.ts'
import { groupWonDigits } from '../../forms/job-input.ts'
import { phoneCursorPosition } from '../../forms/phone.ts'
import { friendlyError } from '../../lib/error-copy.ts'
import MoreInfo from '../../components/MoreInfo.tsx'
import Notice from '../../components/Notice.tsx'
import './subsidy-items.css'

const won = (value: number) => `${value.toLocaleString('ko-KR')}원`

/** 화면 상태: 항목별 회차와 회차별 영수증 금액 문자열. */
type Draft = Record<string, { selectedInForm: boolean; count: number; receipts: string[]; links: (number | null)[] }>

function toDraft(catalog: SubsidyCatalogItem[], selections: SubsidySelection[]): Draft {
  const draft: Draft = {}
  for (const item of catalog) {
    const hit = selections.find((s) => s.item_type === item.item_type)
    draft[item.item_type] = {
      selectedInForm: (hit?.count ?? 0) > 0,
      count: hit?.count ?? 0,
      receipts: Array.from({ length: item.max_count }, (_, i) => {
        const value = hit?.receipts[i]
        return value === null || value === undefined ? '' : String(value)
      }),
      links: Array.from({ length: item.max_count }, (_, i) => hit?.linked_interview_indices[i] ?? i + 1),
    }
  }
  return draft
}

function toSelections(draft: Draft): SubsidySelection[] {
  return Object.entries(draft)
    .filter(([, v]) => v.selectedInForm && v.count > 0)
    .map(([item_type, v]) => ({
      item_type,
      count: v.count,
      receipts: v.receipts.slice(0, v.count).map((r) => (r === '' ? null : Number(r))),
      linked_interview_indices: v.links.slice(0, v.count),
    }))
}

function ItemCard({
  item,
  draft,
  onCount,
  onReceipt,
  interviewMax,
  onInterviewLink,
}: {
  item: SubsidyCatalogItem
  draft: Draft[string]
  onCount: (count: number) => void
  onReceipt: (index: number, value: string) => void
  interviewMax: number
  onInterviewLink: (index: number, value: number) => void
}) {
  const allowedCount = item.remaining_count ?? item.max_count
  const counts = Array.from({ length: allowedCount + 1 }, (_, i) => i)
  const picked = draft.count > 0

  return (
    <li className={picked ? 'sitem sitem--on' : draft.selectedInForm ? 'sitem' : 'sitem sitem--disabled'}>
      <div className="sitem__head">
        <label className="sitem__check">
          <input
            type="checkbox"
            checked={picked}
            disabled={!draft.selectedInForm || (!picked && allowedCount === 0)}
            onChange={(e) => onCount(e.target.checked ? 1 : 0)}
          />
          <span className="sitem__label">{item.label}</span>
        </label>
        <span className="sitem__amount">{item.amount_label}</span>
        <span className="sitem__count">{item.count_label}{item.count_scope !== 'application' && ` · 남은 ${allowedCount}회`}</span>
      </div>

      <p className="sitem__desc">{draft.selectedInForm ? item.description : '신청서에서 선택하지 않은 항목입니다.'}</p>
      {item.note && <MoreInfo summary="자세히 보기" className="sitem__more"><p>{item.note}</p></MoreInfo>}

      {picked && (
        <div className="sitem__body">
          {item.item_type === 'suit' && Array.from({ length: draft.count }, (_, i) => (
            <label key={`interview-link-${i}`} className="sitem__pick">
              {i + 1}회차 정장 대여에 연결할 면접 회차
              <select value={draft.links[i] ?? i + 1} onChange={(e) => onInterviewLink(i, Number(e.target.value))}>
                {Array.from({ length: interviewMax }, (_, j) => j + 1).map((turn) => (
                  <option key={turn} value={turn} disabled={draft.links.some((value, index) => index !== i && value === turn)}>{turn}회차</option>
                ))}
              </select>
            </label>
          ))}
          {item.max_count > 1 && (
            <label className="sitem__pick">
              신청 횟수
              <select
                value={draft.count}
                onChange={(e) => onCount(Number(e.target.value))}
              >
                {counts
                  .filter((c) => c > 0)
                  .map((c) => (
                    <option key={c} value={c}>
                      {c}회
                    </option>
                  ))}
              </select>
            </label>
          )}

          {item.needs_receipt ? (
            <div className="sitem__receipts">
              {Array.from({ length: draft.count }, (_, i) => (
                <label key={i} className="sitem__receipt">
                  {item.max_count > 1 ? `${i + 1}회차 ` : ''}결제영수증 금액
                  <input
                    inputMode="numeric"
                    value={groupWonDigits(draft.receipts[i] ?? '')}
                    aria-label={`${item.label} ${i + 1}회차 결제영수증 금액`}
                    onChange={(e) => {
                      const input = e.currentTarget
                      const caret = input.selectionStart ?? input.value.length
                      const right = input.value.slice(caret).replace(/\D/g, '').length
                      const digits = input.value.replace(/\D/g, '').replace(/^0+(?=\d)/, '')
                      const formatted = groupWonDigits(digits)
                      const pos = phoneCursorPosition(formatted, digits.length - right)
                      input.value = formatted
                      input.setSelectionRange(pos, pos)
                      if (digits !== draft.receipts[i]) onReceipt(i, digits)
                    }}
                  />
                  <span>원</span>
                </label>
              ))}
            </div>
          ) : (
            <p className="sitem__fixed">
              영수증이 필요 없습니다. 면접확인서만 올리면 회당 {won(item.unit_cap)}이
              정액 지급됩니다.
            </p>
          )}

          <p className="sitem__docs">
            추가서류: {item.extra_docs.join(' + ')}
            {item.max_count > 1 && draft.count > 1 && ` (회차마다 각각)`}
          </p>
        </div>
      )}
    </li>
  )
}

export default function SubsidyItems({
  applicationId,
  onChanged,
  onSaving,
}: {
  applicationId: number
  onSaving: (saving: boolean) => void
  /** 저장이 끝났을 때. 상위가 서류 체크리스트를 다시 읽는다. */
  onChanged?: (state: SubsidyState) => void
}) {
  const [state, setState] = useState<SubsidyState | null>(null)
  const [draft, setDraft] = useState<Draft>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [edited, setEdited] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const queued = useRef<Draft | null>(null)
  const saving = useRef(false)
  useBeforeUnload(busy || (edited && !!error))
  const showSkeleton = useDelayedFlag(!state && !error)
  const slowSave = useDelayedFlag(busy, 600)

  useEffect(() => {
    let active = true
    fetchSubsidyItems(applicationId)
      .then((s) => {
        if (!active) return
        setState(s)
        setDraft(toDraft(s.catalog, s.selections))
      })
      .catch((e: unknown) => { if (active) setError(friendlyError(e, '지원 항목을 불러오지 못했습니다. 다시 시도해 주세요.')) })
    return () => { active = false }
  }, [applicationId, attempt])

  // API는 전체 항목을 교체한다. 빠르게 입력할 때 이전 금액이 뒤늦게 덮어쓰지 않도록
  // 진행 중인 저장 뒤에는 가장 최근 입력만 보낸다.
  const save = async (next: Draft) => {
    setDraft(next)
    setEdited(true)
    setError('')
    queued.current = next
    if (saving.current) return
    saving.current = true
    setBusy(true)
    onSaving(true)
    try {
      while (queued.current) {
        const latest = queued.current
        queued.current = null
        try {
          const saved = await saveSubsidyItems(applicationId, toSelections(latest))
          setState(saved)
          onChanged?.(saved)
        } catch (e) {
          if (!queued.current) setError(friendlyError(e, '지원 항목을 저장하지 못했습니다. 다시 시도해 주세요.'))
        }
      }
    } finally {
      saving.current = false
      setBusy(false)
      onSaving(false)
    }
  }

  if (error && !state) return <Notice tone="danger" role="alert">{error}<button type="button" className="btn" onClick={() => { setError(''); setAttempt((value) => value + 1) }}>다시 시도하기</button></Notice>
  if (!state) return showSkeleton ? (
    <Skeleton className="subsidy subsidy__skeleton">
      <section className="subsidy__intro"><h3>지원받을 항목을 고르세요</h3><SkeletonLine width="82%" /></section>
      <ul className="sitems subsidy__skeleton-grid">
        {[0, 1, 2, 3].map((item) => <li className="sitem" key={item}>
          <div className="sitem__head"><SkeletonBlock className="subsidy__check" /><SkeletonLine width="42%" /><SkeletonLine width="24%" /></div>
          <SkeletonLine width="78%" /><SkeletonLine width="92%" />
          <div className="sitem__body"><span>신청 회차</span><SkeletonBlock className="subsidy__input" /><p className="sitem__docs">추가서류: <SkeletonLine width="48%" /></p></div>
        </li>)}
      </ul>
      <section className="subsidy__sum"><h3>예상 지원금</h3><table className="subsidy__table"><thead><tr><th>항목</th><th>영수증 금액</th><th>지급 예정액</th></tr></thead><tbody>{[0, 1].map((row) => <tr key={row}>{[0, 1, 2].map((col) => <td data-label="항목" key={col}><SkeletonLine width="62%" /></td>)}</tr>)}</tbody><tfoot><tr><th colSpan={2}>합계</th><td data-label="지급 예정액"><SkeletonLine width="64%" /></td></tr></tfoot></table></section>
    </Skeleton>
  ) : null

  const estimate = state.estimate

  return (
    <div className="subsidy" id="subsidy-items">
      <section className="subsidy__intro">
        <h2>지원받을 항목을 고르세요</h2>
        <p className="subsidy__lead">신청서에서 체크한 항목의 횟수와 영수증 금액을 확인해 주세요. 항목을 추가하려면 ‘이전’을 눌러 신청서에서 체크해 주세요.</p>
        <p className="subsidy__save" role="status" aria-live="polite">{slowSave ? '저장 중…' : error ? '저장하지 못했습니다' : '입력하면 자동으로 저장됩니다.'}</p>
        {state.notice && <MoreInfo summary="지급 방법 보기"><p>{state.notice}</p></MoreInfo>}
      </section>

      <ul className="sitems">
        {state.catalog.map((item) => (
          <ItemCard
            key={item.item_type}
            item={item}
            draft={draft[item.item_type]}
            interviewMax={state.catalog.find((item) => item.item_type === 'interview')?.max_count ?? 2}
            onCount={(count) =>
              save({
                ...draft,
                [item.item_type]: {
                  ...draft[item.item_type],
                  count,
                },
              })
            }
            onInterviewLink={(index, value) => {
              const current = draft.suit
              const links = [...current.links]
              links[index] = value
              save({ ...draft, suit: { ...current, links } })
            }}
            onReceipt={(index, value) => {
              const current = draft[item.item_type]
              const receipts = [...current.receipts]
              receipts[index] = value
              save({ ...draft, [item.item_type]: { ...current, receipts } })
            }}
          />
        ))}
      </ul>

      <section className="subsidy__sum">
        <h3>예상 지원금 {slowSave && <span className="subsidy__busy">계산 중…</span>}</h3>
        {estimate.lines.length === 0 ? (
          <p className="subsidy__empty">아직 고른 항목이 없습니다.</p>
        ) : (
          <>
            <table className="subsidy__table">
              <thead>
                <tr>
                  <th>항목</th>
                  <th>영수증 금액</th>
                  <th>지급 예정액</th>
                </tr>
              </thead>
              <tbody>
                {estimate.lines.map((line) => (
                  <tr
                    key={`${line.item_type}-${line.index}`}
                    className={line.pending ? 'is-pending' : undefined}
                  >
                    <td data-label="항목">{line.label}</td>
                    <td data-label="영수증 금액" className="subsidy__num">
                      {line.actual_cost
                        ? line.receipt_amount === null
                          ? '미입력'
                          : won(line.receipt_amount)
                        : '불요'}
                    </td>
                    <td data-label="지급 예정액" className="subsidy__num subsidy__granted">
                      {won(line.granted_amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th colSpan={2}>합계</th>
                  <td data-label="지급 예정액" className="subsidy__num subsidy__total">
                    {won(estimate.total_granted)}
                  </td>
                </tr>
              </tfoot>
            </table>

            {estimate.warnings.map((w) => (
              <p key={w} className="subsidy__warn">
                {w}
              </p>
            ))}
            {estimate.pending && (
              <p className="subsidy__warn">
                결제영수증 금액을 입력해야 지급 예정액이 확정됩니다.
              </p>
            )}
          </>
        )}
      </section>

      {error && <p className="subsidy__error" role="alert">{error} <button type="button" className="btn btn--small" onClick={() => save(draft)}>다시 저장하기</button></p>}
    </div>
  )
}
