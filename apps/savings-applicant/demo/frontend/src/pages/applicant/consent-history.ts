/**
 * 마이페이지 '동의 이력'을 서식 한 장에 한 줄로 묶는다(12-17).
 *
 * 서버(`/status`의 `consents`)는 동의 종류마다 한 줄을 준다. 서식3 한 장에는 동의가 둘(개인정보 수집·이용,
 * 고유식별정보 수집·이용)이라 그대로 그리면 '서식3'이 두 줄로 보였다. 신청 화면처럼 서식마다 한 줄로 보이고,
 * 그 서식의 동의 항목은 그 줄 이름에 함께 적는다. 서버 응답과 저장된 동의 기록은 그대로다.
 *
 * 서식 번호는 서버가 붙인 이름(`서식3 개인정보 수집·이용 동의`)의 앞부분으로 안다. 서식 번호가 없는 이름은
 * 묶지 않고 한 줄씩 서식 뒤에 둔다.
 */
import type { ApplicationStatus } from '../../api.ts'

export type ConsentRecord = ApplicationStatus['consents'][number]

export type ConsentGroupState = 'agreed' | 'declined' | 'partial'

export interface ConsentGroup {
  /** 목록 key. 서식 번호(`서식3`), 서식 번호가 없으면 동의 종류. */
  key: string
  /** 한 줄 이름. 예: `서식3 개인정보 수집·이용 동의, 고유식별정보 수집·이용 동의` */
  label: string
  state: ConsentGroupState
  /** 일부만 동의했을 때 동의하지 않은 항목 이름. 그 밖에는 비어 있다. */
  declined: string[]
  /** 이 서식의 동의를 마지막으로 남긴 때. */
  agreedAt: string
  signatureKind: string | null
}

export const CONSENT_STATE_TEXT: Record<ConsentGroupState, string> = {
  agreed: '동의함',
  declined: '동의하지 않음',
  partial: '일부 동의',
}

/** 한 서식 안의 항목 순서: 신청 화면 서식의 순서와 같다. */
const TYPE_ORDER = ['privacy', 'unique_id', 'third_party', 'admin_info']
const FORM_LABEL = /^서식\s*(\d+)\s+(.+)$/

function typeRank(consentType: string): number {
  const rank = TYPE_ORDER.indexOf(consentType)
  return rank < 0 ? TYPE_ORDER.length : rank
}

/** a가 b보다 늦으면 양수. 날짜로 읽지 못하면 글자 순서로 비교한다(서버는 같은 ISO 형식으로 준다). */
function compareTime(a: string, b: string): number {
  const left = Date.parse(a)
  const right = Date.parse(b)
  if (Number.isNaN(left) || Number.isNaN(right)) return a < b ? -1 : a > b ? 1 : 0
  return left - right
}

interface Bucket {
  key: string
  form: number | null
  head: string
  records: Array<{ record: ConsentRecord; name: string }>
}

export function groupConsents(records: readonly ConsentRecord[]): ConsentGroup[] {
  // 같은 동의 종류가 두 번 오면(예전 기록) 마지막에 남긴 것만 쓴다.
  const latest = new Map<string, ConsentRecord>()
  for (const record of records) {
    const before = latest.get(record.consent_type)
    if (!before || compareTime(record.agreed_at, before.agreed_at) >= 0) latest.set(record.consent_type, record)
  }

  const buckets = new Map<string, Bucket>()
  for (const record of latest.values()) {
    const match = FORM_LABEL.exec(record.label.trim())
    const form = match ? Number(match[1]) : null
    const key = form === null ? record.consent_type : `서식${form}`
    const name = match ? match[2].trim() : record.label
    const bucket = buckets.get(key) ?? { key, form, head: form === null ? '' : `서식${form}`, records: [] }
    bucket.records.push({ record, name })
    buckets.set(key, bucket)
  }

  // 서식 번호 순서(신청 화면과 같다). 번호 없는 줄은 받은 순서대로 뒤에 둔다.
  const ordered = [...buckets.values()]
    .map((bucket, index) => ({ bucket, index }))
    .sort((a, b) => {
      if (a.bucket.form !== null && b.bucket.form !== null) return a.bucket.form - b.bucket.form || a.index - b.index
      if (a.bucket.form !== null) return -1
      if (b.bucket.form !== null) return 1
      return a.index - b.index
    })
    .map(({ bucket }) => bucket)

  return ordered.map((bucket) => {
    const items = bucket.records
      .map((item, index) => ({ ...item, index }))
      .sort((a, b) => typeRank(a.record.consent_type) - typeRank(b.record.consent_type) || a.index - b.index)
    const agreedCount = items.filter(({ record }) => record.agreed).length
    const state: ConsentGroupState = agreedCount === items.length ? 'agreed' : agreedCount === 0 ? 'declined' : 'partial'
    const names = items.map(({ name }) => name).join(', ')
    const agreedAt = items
      .map(({ record }) => record.agreed_at)
      .reduce((last, time) => (compareTime(time, last) > 0 ? time : last))
    return {
      key: bucket.key,
      label: bucket.head ? `${bucket.head} ${names}` : names,
      state,
      declined: state === 'partial' ? items.filter(({ record }) => !record.agreed).map(({ name }) => name) : [],
      agreedAt,
      signatureKind: items.find(({ record }) => record.signature_kind)?.record.signature_kind ?? null,
    }
  })
}
