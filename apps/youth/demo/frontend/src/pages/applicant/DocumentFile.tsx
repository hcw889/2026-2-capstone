import { useState, type ReactNode } from 'react'
import type { UploadedDocument } from '../../api.ts'
import FilePreview from '../../components/ApplicantFilePreview.tsx'
import PdfPages from '../../components/PdfPages.tsx'
import './document-file.css'

/** 파일 형식 표시 (PDF·JPG·PNG). */
function fileKind(name: string): string {
  return (name.split('.').pop() ?? '').toUpperCase().slice(0, 4) || 'FILE'
}

function isPdf(doc: UploadedDocument): boolean {
  return (doc.file_format || doc.file_name).toLowerCase().endsWith('pdf')
}

function DocumentThumbnail({ doc, onClick }: { doc: UploadedDocument; onClick: () => void }) {
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState(false)
  const pdf = isPdf(doc)
  const extension = fileKind(doc.file_name)
  const kind = extension === 'JPEG' ? 'JPG' : extension

  return (
    <button
      type="button"
      className="dresult__kind"
      onClick={onClick}
      aria-label={`${doc.file_name} 크게 보기`}
    >
      {!failed && (pdf ? (
        <PdfPages
          url={doc.file_url}
          width={56}
          maxHeight={76}
          maxPages={1}
          className={ready ? 'dresult__pages dresult__pages--ready' : 'dresult__pages'}
          onReady={() => setReady(true)}
          onError={() => setFailed(true)}
        />
      ) : (
        <img
          className="dresult__image"
          src={doc.file_url}
          alt=""
          onLoad={() => setReady(true)}
          onError={() => setFailed(true)}
        />
      ))}
      {(!ready || failed) && <span className="dresult__fallback">{kind}</span>}
      {ready && !failed && <span className="dresult__badge">{kind}</span>}
    </button>
  )
}

export default function DocumentFile({ doc, children }: { doc: UploadedDocument; children?: ReactNode }) {
  const [viewing, setViewing] = useState(false)
  return (
    <>
      <div className="dresult__file">
        <DocumentThumbnail key={doc.file_url} doc={doc} onClick={() => setViewing(true)} />
        <div className="dresult__body">
          <button type="button" className="dresult__name" onClick={() => setViewing(true)}>
            {doc.file_name}
          </button>
        </div>
        <div className="dresult__actions">
          <button type="button" className="btn btn--small" onClick={() => setViewing(true)}>
            미리보기
          </button>
          {children}
        </div>
      </div>
      {viewing && (
        <FilePreview
          url={doc.file_url}
          name={doc.file_name}
          kind={isPdf(doc) ? 'pdf' : 'image'}
          onClose={() => setViewing(false)}
        />
      )}
    </>
  )
}
