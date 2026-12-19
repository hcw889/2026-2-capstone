import type { JobField, OfficerDocument, SubsidyLine } from '../../api.ts'

type DocumentRef = Pick<OfficerDocument, 'document_id' | 'slot_key' | 'label'>
type Support = Pick<SubsidyLine, 'item_type' | 'index' | 'linked_interview_index'>

interface DocumentGroup<T extends DocumentRef> {
  key: string
  label: string
  documents: T[]
}

const names: Record<string, string> = {
  resident_abstract: '주민등록초본', bank_account: '통장 사본',
  'form:job_application': '신청서 작성본', 'form:job_consent': '개인정보 동의서',
  application_form: '신청서', confirmation: '면접확인서', photo: '면접사진',
  receipt: '결제영수증', exam: '응시확인서·성적표',
}
const kinds: Record<string, string> = {
  interview: '면접비', suit: '면접정장비', photo: '면접사진', certificate: '자격증',
}
const supportSlot = /^(interview|suit|photo|certificate)_([1-9]\d*)_(.+)$/

export function documentName(doc: DocumentRef) {
  const suffix = supportSlot.exec(doc.slot_key)?.[3]
  return names[suffix ?? doc.slot_key] ?? doc.label
}

export function fieldDocumentTarget(key: JobField['key']): { group: string; slot?: string } | null {
  if (['name', 'birth', 'mobile', 'address', 'email'].includes(key)) return { group: 'identity', slot: 'resident_abstract' }
  if (['bankName', 'accountNo', 'accountHolder'].includes(key)) return { group: 'identity', slot: 'bank_account' }
  if (key.startsWith('job.photo.')) return { group: 'photo_1' }
  const match = /^job\.(interview|suit|certificate)\.([1-9]\d*)\./.exec(key)
  return match ? { group: `${match[1]}_${match[2]}` } : null
}

/** 보완한 값에 대응하는 증빙 한 장만 고른다. 해당 서류가 없으면 최초 신청서와 대조한다. */
export function changedFieldDocument<T extends DocumentRef>(groups: DocumentGroup<T>[], key: string) {
  const target = fieldDocumentTarget(key)
  if (!target) return null
  const group = groups.find(item => item.key === target.group)
  const receipt = key.endsWith('.cost') || key === 'job.photo.paymentDate'
    || (key.startsWith('job.suit.') && key.endsWith('.detail'))
  const suffix = receipt ? 'receipt' : key.startsWith('job.certificate.') ? 'exam' : 'confirmation'
  const doc = key === 'email' ? undefined : group?.documents.find(item => target.slot
    ? item.slot_key === target.slot : item.slot_key.endsWith(`_${suffix}`))
  if (doc) return { group: target.group, doc }
  const form = groups.find(item => item.key === 'forms')?.documents.find(item =>
    item.slot_key === 'form:job_application' || item.slot_key === 'application_form')
  return form ? { group: 'forms', doc: form } : null
}

/** 화면 문구나 파일명 대신 신청서 필드 키와 제출 슬롯의 항목·회차를 맞춘다. */
export function jobDocumentGroups<T extends DocumentRef>(
  docs: T[], lines: readonly Support[], fields: readonly Pick<JobField, 'key'>[] = [],
): DocumentGroup<T>[] {
  const groups = new Map<string, DocumentGroup<T>>()
  const add = (key: string, label: string, doc: T) => {
    const group = groups.get(key)
    if (group) group.documents.push(doc)
    else groups.set(key, { key, label, documents: [doc] })
  }
  const support = (kind: string, index: number, doc: T) =>
    add(`${kind}_${index}`, kind === 'photo' ? kinds.photo : `${kinds[kind]} ${index}차`, doc)
  for (const doc of docs) {
    const slot = doc.slot_key
    if (slot === 'resident_abstract' || slot === 'bank_account') {
      add('identity', '본인확인·계좌', doc)
    } else if (slot.startsWith('form:') || slot === 'application_form') {
      add('forms', '신청서·동의서', doc)
    } else {
      const match = supportSlot.exec(slot)
      if (!match) { add('other', '기타 서류', doc); continue }
      const [, kind, round, suffix] = match
      const index = Number(round)
      if (kind === 'interview' && suffix === 'confirmation') {
        // 정장 대여와 면접비가 같은 확인서 한 장을 공유할 수 있다.
        const suits = lines.filter(line => line.item_type === 'suit' && (line.linked_interview_index ?? line.index) === index)
        for (const suit of suits) support('suit', suit.index, doc)
        if (suits.length && !lines.some(line => line.item_type === kind && line.index === index)) continue
      }
      support(kind, index, doc)
    }
  }
  // 오른쪽 입력 내역과 같은 순서. 입력 항목이 없는 원본도 빠뜨리지 않는다.
  const order = ['identity', 'forms', ...fields.map(field => fieldDocumentTarget(field.key)?.group)]
  const rank = (key: string) => {
    const index = order.indexOf(key)
    return index === -1 ? order.length + [...Object.keys(kinds), 'other'].indexOf(key.split('_')[0]) : index
  }
  const last = (doc: T) => Number(
    doc.slot_key.endsWith('_receipt') || doc.slot_key === 'bank_account' || doc.slot_key === 'form:job_consent',
  )
  for (const group of groups.values()) group.documents.sort((a, b) => last(a) - last(b))
  return [...groups.values()].sort((a, b) => rank(a.key) - rank(b.key) || a.key.localeCompare(b.key, 'en', { numeric: true }))
}
