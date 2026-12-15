import { useState } from 'react'
import { fetchOfficerSheet, type OfficerListQuery } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'

/**
 * 목록 화면의 '엑셀로 저장'(묶음 B3).
 *
 * P4 허용 목록(`OFFICER_SHEET_ALLOWLIST`)에 오른 파일이다. 서버가 만든 신청 목록 표(xlsx)를 받아 이 기기에 파일로
 * 저장한다. 표에는 원본 서류와 파일 주소가 없고, 정한 열만 들어 있다. 저장한 파일은 이 PC에 남는다.
 */
export default function SheetExportButton({ query }: { query: OfficerListQuery }) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const save = async () => {
    if (busy) return
    setBusy(true); setMessage('')
    try {
      const { blob, name } = await fetchOfficerSheet(query)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = name
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch (error) {
      setMessage(error instanceof HttpError && error.status === 403
        ? '이 역할에서는 신청 목록 표를 저장할 수 없습니다.'
        : '신청 목록 표를 만들지 못했습니다. 잠시 후 다시 시도해 주세요.')
    } finally { setBusy(false) }
  }
  return <span className="officer__sheet">
    <button type="button" className="btn btn--sm" disabled={busy} onClick={() => { void save() }}
      title="보이는 범위의 신청 목록을 엑셀 파일로 저장합니다. 원본 서류는 들어 있지 않습니다.">{busy ? '표 만드는 중…' : '엑셀로 저장'}</button>
    {message && <span className="officer__error" role="alert">{message}</span>}
  </span>
}
