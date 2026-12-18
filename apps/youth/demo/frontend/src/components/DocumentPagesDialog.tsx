import { useCallback, useEffect, useRef, useState } from 'react'
import { ACCEPTED_EXTENSIONS, fileExtension } from '../lib/file-precheck.ts'
import { combineDocumentPages, moveFile, pageErrorMessage, pageFileError } from '../lib/document-pages.ts'
import { formatBytes } from '../lib/format.ts'
import FilePreview from './ApplicantFilePreview.tsx'
import Dialog from './Dialog.tsx'
import PdfPages from './PdfPages.tsx'
import './document-pages.css'

function PagePreview({ file }: { file: File }) {
  const [url, setUrl] = useState('')
  const [pages, setPages] = useState(0)
  const [failed, setFailed] = useState(false)
  const [viewing, setViewing] = useState(false)
  const preview = useCallback((node: HTMLDivElement | null) => {
    if (!node) return
    const src = URL.createObjectURL(file)
    setUrl(src)
    return () => URL.revokeObjectURL(src)
  }, [file])
  const pdf = fileExtension(file.name) === 'pdf'
  return <>
    <div className="doc-pages__preview" ref={preview}>
      {url && !failed && (pdf
        ? <PdfPages url={url} width={54} maxHeight={76} maxPages={1} onPageCount={setPages} onError={() => setFailed(true)} />
        : <img src={url} alt="" onError={() => setFailed(true)} />)}
      {failed ? <small>열기 실패</small> : <button type="button" aria-label={`${file.name} 미리보기`}
        onClick={() => setViewing(true)}>{pdf && pages ? `${pages}쪽 보기` : '미리보기'}</button>}
    </div>
    {viewing && url && <FilePreview url={url} name={file.name} kind={pdf ? 'pdf' : 'image'} onClose={() => setViewing(false)} />}
  </>
}

export default function DocumentPagesDialog({
  label, initial, accepted = ACCEPTED_EXTENSIONS, maxBytes, confirmLabel = '올리기', onClose, onReady,
}: {
  label: string; initial: File[]; accepted?: readonly string[]; maxBytes?: number; confirmLabel?: string
  onClose: () => void; onReady: (file: File) => void
}) {
  const [files, setFiles] = useState(initial)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const active = useRef(false)
  useEffect(() => {
    active.current = true
    return () => { active.current = false }
  }, [])
  const change = (next: File[]) => {
    setError('')
    setFiles(next)
  }
  const problem = pageFileError(files, accepted)
  const confirm = async () => {
    if (busy || !files.length || problem) return
    setBusy(true)
    setError('')
    try {
      const file = await combineDocumentPages(files, label)
      if (!active.current) return
      if (maxBytes && file.size > maxBytes) {
        setError('한 서류의 용량이 20MB를 넘습니다. 용량을 줄인 뒤 다시 선택해 주세요.')
        return
      }
      onReady(file)
    } catch (cause) {
      if (active.current) setError(pageErrorMessage(cause))
    } finally {
      if (active.current) setBusy(false)
    }
  }
  return <Dialog title={`${label} 여러 장 올리기`} onClose={onClose} closeOnOverlay={false}
    footer={<>
      <button type="button" className="btn" onClick={onClose}>취소</button>
      <button type="button" className="btn btn--primary" disabled={!files.length || !!problem || busy} onClick={() => void confirm()}>
        {busy ? '파일 준비 중…' : confirmLabel}
      </button>
    </>}>
    <div className="doc-pages">
      <p>같은 서류의 모든 쪽을 순서대로 추가하세요. 파일이 여러 개면 표시된 순서대로 PDF 한 개로 합칩니다.</p>
      <p className="doc-pages__hint">전자서명된 PDF는 원본 한 개만 올려 주세요. 합치면 전자서명이 유지되지 않습니다.</p>
      <input type="file" ref={picker} hidden multiple disabled={busy} accept={accepted.map(ext => '.' + ext).join(',')}
        aria-label={`${label} 파일 추가`} onChange={e => {
          const added = Array.from(e.currentTarget.files ?? [])
          if (added.length) change([...files, ...added])
          e.currentTarget.value = ''
        }} />
      <div className="doc-pages__bar">
        <strong role="status">선택한 파일 {files.length}개</strong>
        <button type="button" className="btn btn--small" disabled={busy} onClick={() => picker.current?.click()}>파일 추가</button>
      </div>
      <ol>
        {files.map((file, index) => (
          <li key={index}>
            <div>{!pageFileError([file], accepted) && <PagePreview key={`${index}-${file.name}-${file.lastModified}-${file.size}`} file={file} />}</div>
            <div className="doc-pages__details">
              <strong>{index + 1}. {file.name}</strong> <small>{formatBytes(file.size)}</small>
              <div className="doc-pages__tools">
                <button type="button" className="btn btn--small" disabled={busy || index === 0} aria-label={`${index + 1}번째 파일 위로`} onClick={() => change(moveFile(files, index, -1))}>위로</button>
                <button type="button" className="btn btn--small" disabled={busy || index === files.length - 1} aria-label={`${index + 1}번째 파일 아래로`} onClick={() => change(moveFile(files, index, 1))}>아래로</button>
                <button type="button" className="btn btn--small" disabled={busy} aria-label={`${index + 1}번째 파일 삭제`} onClick={() => change(files.filter((_, i) => i !== index))}>삭제</button>
              </div>
            </div>
          </li>
        ))}
      </ol>
      {(error || problem) && <p role="alert">{error || problem}</p>}
    </div>
  </Dialog>
}
