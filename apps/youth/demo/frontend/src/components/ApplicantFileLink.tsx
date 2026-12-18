/**
 * 표 안의 파일 이름 — 누르면 크게 보기 팝업이 뜬다.
 * 최종 확인·마이페이지처럼 올린 서류를 목록으로 보여주는 곳에서 쓴다.
 */

import { useState } from 'react'

import FilePreview from './ApplicantFilePreview.tsx'
import Icon from './Icon.tsx'

interface Props {
  url: string
  name: string
  format: string
}

export default function FileLink({ url, name, format }: Props) {
  const [open, setOpen] = useState(false)
  const kind = (format || name).toLowerCase().endsWith('pdf') ? 'pdf' : 'image'
  return (
    <>
      <button type="button" className="file-link" onClick={() => setOpen(true)}>
        {name}
      </button>
      <button type="button" className="btn btn--small file-preview-button"
        aria-label={`${name} 미리보기`} aria-haspopup="dialog" title="미리보기" onClick={() => setOpen(true)}>
        <Icon name="eye" size={20} />
      </button>
      {open && <FilePreview url={url} name={name} kind={kind} onClose={() => setOpen(false)} />}
    </>
  )
}
