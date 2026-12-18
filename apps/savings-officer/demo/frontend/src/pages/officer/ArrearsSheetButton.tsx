import { useState } from 'react'
import { arrearsFileName, base64Bytes } from './arrears-model.ts'

const SHEET_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

/**
 * 적립금 납입 확인 결과의 '엑셀 저장'(묶음 B4).
 *
 * P4 허용 목록(`OFFICER_ARREARS_ALLOWLIST`)에 오른 파일이다. 대조 응답에 함께 온 결과 표(xlsx)를 이 기기에 파일로 저장한다.
 * 표에는 원본 서류가 없고 정한 열만 있다(상태·성명·생년월일·시군·읍면동·명부 번호·대상 월·입금액·차이·근거·확인할 점).
 * 연락처·계좌번호는 넣지 않는다(도청 결정 D19 전 기본값). 저장한 파일은 이 PC에 남는다.
 */
export default function ArrearsSheetButton({ sheet, count }: { sheet: { filename: string; xlsx_base64: string }; count: number }) {
  const [message, setMessage] = useState('')
  const save = () => {
    setMessage('')
    try {
      const blob = new Blob([base64Bytes(sheet.xlsx_base64)], { type: SHEET_TYPE })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = arrearsFileName(sheet.filename)
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch {
      setMessage('표를 저장하지 못했습니다. 다시 대조한 뒤 저장해 주세요.')
    }
  }
  return <span className="arrears__sheet">
    <button type="button" className="btn btn--sm btn--excel" onClick={save}
      title={`이 결과의 ${count}명을 상태 순서대로 저장합니다. 연락처·계좌번호와 원본 파일은 넣지 않습니다.`}>엑셀 저장</button>
    {message && <span className="officer__error" role="alert">{message}</span>}
  </span>
}
