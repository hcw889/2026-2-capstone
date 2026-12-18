import type { ApplicationStatus } from '../api.ts'

type ReceiptSource = Pick<ApplicationStatus, 'application_no' | 'submitted_at' | 'first_come' | 'subsidy' | 'rejection' | 'supplement'>

/** 제출 직후와 다시 열린 접수증에 같은 접수 내역을 표시한다. */
export function receiptDetails(source: ReceiptSource) {
  return {
    application_no: source.application_no,
    submitted_at: source.submitted_at,
    position: source.first_come?.position,
    items: source.subsidy?.lines.map(line => ({
      key: `${line.item_type}-${line.index}`, label: line.label, amount: line.granted_amount,
    })) ?? [],
    amount: source.subsidy?.lines.length ? source.subsidy.total_granted : undefined,
    rejected: !!source.rejection,
    deadline: source.supplement?.state === 'open' ? source.supplement.deadline : undefined,
  }
}
