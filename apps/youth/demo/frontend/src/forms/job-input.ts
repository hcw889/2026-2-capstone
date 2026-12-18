import type { SubsidyState } from '../api.ts'
import { isCompleteYMD } from './ymd.ts'

export function jobInputType(key: string) {
  if (key === 'job.photo.paymentDate' || /^job\.certificate\.[12]\.date$/.test(key)) return 'date'
  if (key === 'job.photo.cost') return 'won'
}

export function formatJobInput(type: 'date' | 'won', raw: string): string {
  const value = raw.normalize('NFKC').trim()
  if (type === 'won') {
    // 단위가 다른 금액을 임의로 숫자만 남겨 저장하지 않는다.
    if (!/^[₩]?\s*[\d,\s]*원?$/.test(value)) return raw
    const digits = value.replace(/\D/g, '').replace(/^0+(?=\d)/, '')
    return digits ? digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '원' : ''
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
