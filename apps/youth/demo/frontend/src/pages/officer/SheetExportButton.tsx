import { useEffect, useRef, useState } from 'react'
import type { OfficerList } from '../../api.ts'
import Icon from '../../components/Icon.tsx'
import { officerSessionResponse } from '../../officer-session.ts'
import { YOUTH_PROGRAM } from '../../program-scope.ts'
import { OfficerDialog } from './OfficerModern.tsx'
import { JOB_LABEL, JOB_TABS, SUPPLEMENT_FILTERS } from './list-tabs.ts'
import { canSaveSheet, SHEET_TYPE, sheetFileName, sheetRequest } from './sheet-file.ts'

const path = '/api/officer/application-sheet.xlsx'

export default function SheetExportButton({ list, disabled }: { list: OfficerList; disabled: boolean }) {
  const [choosing, setChoosing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  if (!canSaveSheet(list.role.key)) return null
  const jobPackage = list.filters.applied.program === YOUTH_PROGRAM
  const tab = JOB_TABS.find(key => key === list.filters.applied.queue)
  const supplement = SUPPLEMENT_FILTERS.find(({ key }) => key === list.filters.applied.supplement_status)
  const total = jobPackage ? JOB_TABS.reduce((sum, key) => sum + list.queues[key], 0) : list.total
  const blocked = busy || disabled
  const canSaveAll = jobPackage && !!list.job_sheet_version && total > 0

  const save = async (allStatuses = false) => {
    if (blocked || request.current || (allStatuses ? !canSaveAll : !list.rows.length)) return
    setChoosing(false)
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setMessage('')
    try {
      const response = await fetch(path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sheetRequest(list, allStatuses)), cache: 'no-store',
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(60000)]),
      })
      officerSessionResponse(path, response)
      if (!response.ok) {
        setMessage(response.status === 409 ? '목록이 변경되었습니다. 새로고침한 뒤 다시 저장해 주세요.'
          : response.status === 403 ? '이 역할에서는 신청 목록을 저장할 수 없습니다.'
          : '신청 목록을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.')
        return
      }
      const blob = await response.blob()
      if (controller.signal.aborted) return
      if (blob.type !== SHEET_TYPE || !blob.size) throw new Error('Invalid sheet response')
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = sheetFileName(response.headers.get('content-disposition'))
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch {
      if (!controller.signal.aborted) setMessage('신청 목록을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.')
    } finally {
      request.current = null
      setBusy(false)
    }
  }
  return <div className="officer__sheet">
    <button type="button" className={jobPackage ? 'btn btn--small officer__excel-trigger' : 'btn btn--small'}
      disabled={blocked || (!list.rows.length && !canSaveAll)}
      aria-haspopup={jobPackage ? 'dialog' : undefined}
      onClick={() => jobPackage ? setChoosing(true) : void save()}
      title={jobPackage ? '엑셀 저장 범위 선택' : `현재 탭의 검색 결과 전체 ${list.total}건을 화면 순서대로 저장합니다. 원본 서류는 포함하지 않습니다.`}>
      {jobPackage && <Icon name="fileDown" size={18} />}
      {busy ? '표 만드는 중…' : jobPackage ? '엑셀 저장' : '엑셀로 저장'}
    </button>
    {choosing && <OfficerDialog title="엑셀 저장" onClose={() => setChoosing(false)} footer={<>
      <button type="button" className="btn" disabled={blocked || !canSaveAll} onClick={() => void save(true)}>
        전체 상태 저장 ({total}건)
      </button>
      <button type="button" className="btn btn--excel" disabled={blocked || !list.rows.length} onClick={() => void save()}>
        현재 탭 저장 ({list.total}건)
      </button>
    </>}>
      <p>{supplement
        ? <>현재 탭은 ‘{supplement.label}’ 건만 저장합니다. 전체 상태는 보완 상태와 관계없이 네 탭 모두 저장합니다.</>
        : <>현재 {tab && <strong>‘{JOB_LABEL[tab]}’</strong>} 탭 또는 네 탭 전체를 저장합니다.</>}{' '}
        관할·검색어·접수 기간은 유지됩니다.</p>
      <p className="om-notice"><strong>지급액은 회차별 한도를 적용한 예정액입니다.</strong> 반려 건에도 표시되므로 실제 송금 여부는 별도로 확인하세요.</p>
      <p>동명이인은 신청번호로 구분하세요. 신청인 이름과 계좌번호가 담긴 파일은 안전하게 보관해 주세요.</p>
    </OfficerDialog>}
    {message && <span className="officer__error" role="alert">{message}</span>}
  </div>
}
