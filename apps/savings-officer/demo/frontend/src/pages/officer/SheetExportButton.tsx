import { useState } from 'react'
import { fetchOfficerSheet, type OfficerListQuery, type OfficerRow } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'

/**
 * 목록 화면의 '엑셀 저장'(묶음 B3).
 *
 * P4 허용 목록(`OFFICER_SHEET_ALLOWLIST`)에 오른 파일이다. 서버가 만든 신청 목록 표(xlsx)를 받아 이 기기에 파일로
 * 저장한다. 표에는 원본 서류와 파일 주소가 없고, 정한 열만 들어 있다. 저장한 파일은 이 PC에 남는다.
 */
export default function SheetExportButton({ query, shown, disabled }: {
  query: OfficerListQuery; shown: OfficerRow[]; disabled: boolean
}) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const save = async () => {
    if (busy || disabled) return
    setBusy(true); setMessage('')
    try {
      const { blob, name } = await fetchOfficerSheet(query, shown)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = name
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch (error) {
      setMessage(error instanceof HttpError && error.status === 409
        ? '목록이 변경되었습니다. 새로고침한 뒤 다시 저장해 주세요.'
        : error instanceof HttpError && error.status === 403
        ? '이 역할에서는 신청 목록 표를 저장할 수 없습니다.'
        : '신청 목록 표를 만들지 못했습니다. 잠시 후 다시 시도해 주세요.')
    } finally { setBusy(false) }
  }
  return <span className="officer__sheet">
    <button type="button" className="btn btn--sm btn--excel" disabled={busy || disabled} onClick={() => { void save() }}
      title={`현재 탭의 검색 결과 ${shown.length}건을 화면 순서대로 저장합니다. 원본 서류는 포함하지 않습니다.`}>
      <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5" />
      </svg>
      {busy ? '저장 중…' : '엑셀 저장'}
    </button>
    {message && <span className="officer__error" role="alert">{message}</span>}
  </span>
}
