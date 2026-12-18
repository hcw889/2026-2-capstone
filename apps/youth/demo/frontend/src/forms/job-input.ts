import type { SubsidyState } from '../api.ts'
import { isCompleteYMD } from './ymd.ts'

export function jobInputType(key: string) {
  if (key === 'job.photo.paymentDate' || /^job\.(interview|suit|certificate)\.[12]\.date$/.test(key)) return 'date'
  if (key === 'job.photo.cost' || /^job\.(certificate\.[12]\.cost|suit\.[12]\.detail)$/.test(key)) return 'won'
}

/** 연결된 정장비는 실제로 신청한 면접 회차의 값만 공유한다. */
export function jobFields(selections: SubsidyState['selections']) {
  const required = new Set<string>()
  const linked = new Map<string, string>()
  const interviews = selections.find(item => item.item_type === 'interview')?.count ?? 0
  for (const item of selections) {
    if (!item.count) continue
    if (item.item_type === 'photo') {
      required.add('job.photo.paymentDate')
      required.add('job.photo.cost')
      continue
    }
    if (!['interview', 'suit', 'certificate'].includes(item.item_type)) continue
    for (let round = 1; round <= Math.min(2, item.count); round++) {
      const prefix = `job.${item.item_type}.${round}.`
      const fields = item.item_type === 'certificate'
        ? ['exam', 'organizer', 'date', 'cost'] : ['company', 'location', 'date', 'detail']
      const source = item.item_type === 'suit' && item.linked_interview_indices[round - 1]
      for (const field of fields) {
        if (source && source <= interviews && field !== 'detail') {
          linked.set(prefix + field, `job.interview.${source}.${field}`)
        } else {
          required.add(prefix + field)
        }
      }
    }
  }
  return { required, linked }
}

export function jobFieldComplete(key: string, value: string) {
  const format = jobInputType(key)
  return !!value.trim() && (!format || validJobInput(format, value))
}

/** 기존 임시저장본에서 숫자만 입력했던 시험비용도 다음 저장부터 같은 형식으로 출력한다. */
export function formatDraftExamCosts(form: Record<string, unknown>) {
  const draft = { ...form }
  for (const key of ['job.certificate.1.cost', 'job.certificate.2.cost']) {
    const value = draft[key]
    if (typeof value === 'string' && validJobInput('won', value)) {
      draft[key] = formatJobInput('won', value)
    }
  }
  return draft
}

/** 원 단위가 별도 표시되는 영수증 칸과 서식의 금액 칸이 같은 자릿수를 쓴다. */
export function groupWonDigits(digits: string): string {
  return digits.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

export function formatJobInput(type: 'date' | 'won', raw: string): string {
  const value = raw.normalize('NFKC').trim()
  if (type === 'won') {
    // 단위가 다른 금액을 임의로 숫자만 남겨 저장하지 않는다.
    if (!/^[₩]?\s*[\d,\s]*원?$/.test(value)) return raw
    const digits = groupWonDigits(value.replace(/\D/g, ''))
    return digits ? digits + '원' : ''
  }
  const parts = value.match(/^(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})[일.]?$/)
  if (parts && !/^\d{4}\.\d{2}\.\d$/.test(value)) return [parts[1], parts[2].padStart(2, '0'), parts[3].padStart(2, '0')].join('.')
  if (/[^\d.\s/-]/.test(value)) return raw
  const digits = value.replace(/\D/g, '')
  return [digits.slice(0, 4), digits.slice(4, 6), digits.slice(6)].filter(Boolean).join('.')
}

export function validJobInput(type: 'date' | 'won', value: string) {
  if (!value) return true
  const formatted = formatJobInput(type, value)
  if (type === 'won') return /^\d{1,3}(,\d{3})*원$/.test(formatted)
  const [y, m, d] = formatted.split('.')
  return /^\d{4}\.\d{2}\.\d{2}$/.test(formatted) && isCompleteYMD({ y, m, d })
}

export function canAddSecondRound(state: SubsidyState, itemType: string) {
  const item = state.catalog.find(row => row.item_type === itemType)
  return !!item && item.max_count >= 2 && (item.remaining_count ?? item.max_count) >= 2 &&
    state.selections.some(row => row.item_type === itemType && row.count === 1)
}

export function addSecondRound(state: SubsidyState, itemType: string) {
  if (!canAddSecondRound(state, itemType)) throw new Error('신청 가능한 횟수를 확인해 주세요.')
  return state.selections.map(row => {
    if (row.item_type !== itemType) return row
    const firstLink = row.linked_interview_indices[0] ?? 1
    return {
      ...row, count: 2, receipts: [row.receipts[0] ?? null, null],
      linked_interview_indices: itemType === 'suit' ? [firstLink, firstLink === 1 ? 2 : 1] : [],
    }
  })
}
