import { useEffect, useId, useRef, useState } from 'react'
import Dialog from '../components/Dialog.tsx'
import ConfirmDialog from '../components/ConfirmDialog.tsx'
import Icon from '../components/Icon.tsx'
import SignaturePad from '../components/SignaturePad.tsx'
import { readSignatureImage } from '../lib/signature-image.ts'
import './form-signature.css'

type Props = {
  value: string
  upload: boolean
  onModeChange: (upload: boolean) => void
  onChange: (value: string) => void
  onClose: () => void
  returnFocus: () => HTMLElement | null
}

export default function FormSignatureDialog({ value, upload, onModeChange, onChange, onClose, returnFocus }: Props) {
  const fileId = useId()
  const [confirming, setConfirming] = useState(false)
  const [reading, setReading] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(0)
  useEffect(() => () => { request.current++ }, [])

  const switchMode = () => {
    setConfirming(false)
    setError('')
    if (value) onChange('')
    onModeChange(!upload)
  }

  const chooseFile = async (file?: File) => {
    if (!file) return
    const current = ++request.current
    setReading(true)
    setError('')
    try {
      const png = await readSignatureImage(file)
      if (request.current === current) onChange(png)
    } catch (e) {
      if (request.current === current) setError(e instanceof Error ? e.message : '이미지 파일을 확인해 주세요.')
    } finally {
      if (request.current === current) setReading(false)
    }
  }

  return (
    <Dialog title="서명하기" className="form-signature" onClose={onClose} returnFocus={returnFocus} footer={<>
      <button type="button" className="btn btn--quiet" disabled={reading || !value} onClick={() => { setError(''); onChange('') }}>
        <Icon name="trash" size={18} />지우기
      </button>
      <button type="button" className="btn btn--primary" disabled={reading || !value} onClick={onClose}>확인</button>
    </>}>
      <div className="form-signature__tabs" role="group" aria-label="서명 방식">
        {['직접 서명', '서명 파일 올리기'].map((label, index) => {
          const selected = upload === (index === 1)
          return <button key={label} type="button" disabled={reading} aria-pressed={selected}
            className={selected ? 'is-active' : ''}
            onClick={() => { if (!selected) { if (value) setConfirming(true); else switchMode() } }}>
            {selected && <Icon name="check" size={18} />}{label}
          </button>
        })}
      </div>
      <div className="form-signature__body">
        {upload ? (
          <div className="form-signature__upload">
            {value ? <img src={value} alt="업로드한 서명 미리보기" /> : <span>JPG 또는 PNG 서명 파일을 올려 주세요. (10MB 이하)</span>}
            <label className="btn" htmlFor={fileId}><Icon name="upload" size={18} />{value ? '다른 파일 선택' : '파일 선택'}</label>
            <input id={fileId} type="file" disabled={reading} accept="image/jpeg,image/png,.jpg,.jpeg,.png"
              onChange={event => { const file = event.currentTarget.files?.[0]; event.currentTarget.value = ''; void chooseFile(file) }} />
          </div>
        ) : (
          <SignaturePad value={value} onChange={onChange} width={Math.min(420, Math.max(220, window.innerWidth - 96))} height={210} cropOnSave />
        )}
      </div>
      {reading && <p role="status" className="form-signature__status">서명 파일을 읽고 있습니다.</p>}
      {error && <p className="field__error form-signature__error" role="alert"><Icon name="alertCircle" size={18} />{error}</p>}
      {confirming && <ConfirmDialog title="서명 방식을 바꾸시겠습니까?" description="서명 방식을 바꾸면 현재 서명이 지워집니다."
        confirmLabel="바꾸기" onConfirm={switchMode} onCancel={() => setConfirming(false)} />}
    </Dialog>
  )
}
