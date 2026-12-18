import { useEffect, useRef, useState } from 'react'
import type { OfficerList } from '../../api.ts'
import { officerSessionResponse } from '../../officer-session.ts'
import { canSaveSheet, SHEET_TYPE, sheetFileName, sheetRequest } from './sheet-file.ts'

const path = '/api/officer/application-sheet.xlsx'

export default function SheetExportButton({ list, disabled }: { list: OfficerList; disabled: boolean }) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  if (!canSaveSheet(list.role.key)) return null

  const save = async () => {
    if (disabled || request.current || !list.rows.length) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setMessage('')
    try {
      const response = await fetch(path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sheetRequest(list)), cache: 'no-store',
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
  return <span className="officer__sheet">
    <button type="button" className="btn btn--small" disabled={busy || disabled || !list.rows.length}
      onClick={() => void save()} title={`현재 탭의 검색 결과 전체 ${list.total}건을 화면 순서대로 저장합니다. 원본 서류는 포함하지 않습니다.`}>
      {busy ? '표 만드는 중…' : '엑셀로 저장'}
    </button>
    {message && <span className="officer__error" role="alert">{message}</span>}
  </span>
}
