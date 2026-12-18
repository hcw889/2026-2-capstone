import { ACCEPTED_EXTENSIONS, fileExtension, PRECHECK_MESSAGES, slotFileError } from './file-precheck.ts'

export function pageFileError(files: readonly File[], accepted: readonly string[] = ACCEPTED_EXTENSIONS): string {
  for (const [index, file] of files.entries()) {
    const problem = slotFileError([file], accepted) || (!file.size ? PRECHECK_MESSAGES.empty : '')
    if (problem) return `${index + 1}번째 파일 · ${problem}`
  }
  return ''
}

export function moveFile(files: readonly File[], index: number, offset: -1 | 1): File[] {
  const result = [...files]
  const target = index + offset
  if (result[index] && result[target]) {
    result.splice(target, 0, ...result.splice(index, 1))
  }
  return result
}

class PageError extends Error {}

export function pageErrorMessage(error: unknown) {
  return error instanceof PageError ? error.message : '파일을 합치지 못했습니다. 파일을 확인한 뒤 다시 시도해 주세요.'
}

// 휴대폰 사진의 회전 정보를 실제 픽셀에 반영하고 위치 등 부가 정보는 옮기지 않는다.
async function photoBytes(file: File, png: boolean) {
  const image = await createImageBitmap(file, { imageOrientation: 'from-image' })
  const canvas = document.createElement('canvas')
  try {
    canvas.width = image.width
    canvas.height = image.height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error()
    ctx.drawImage(image, 0, 0)
    const blob = await new Promise<Blob | null>(resolve =>
      canvas.toBlob(resolve, png ? 'image/png' : 'image/jpeg', 0.97))
    if (!blob) throw new Error()
    return await blob.arrayBuffer()
  } finally {
    image.close()
    canvas.width = canvas.height = 0
  }
}

/** 한 칸에 여러 파일을 선택했을 때만 기기에서 페이지를 합친다. 단일 파일은 바꾸지 않는다. */
export async function combineDocumentPages(files: readonly File[], label: string): Promise<File> {
  if (!files.length) throw new PageError('파일을 선택해 주세요.')
  const problem = pageFileError(files)
  if (problem) throw new PageError(problem)
  if (files.length === 1) return files[0]
  const { PDFDocument, EncryptedPDFError } = await import('pdf-lib')
  const output = await PDFDocument.create()
  for (const [index, file] of files.entries()) {
    try {
      const ext = fileExtension(file.name)
      const header = new Uint8Array(await file.slice(0, 8).arrayBuffer())
      if (ext === 'pdf') {
        if (!new TextDecoder().decode(header).startsWith('%PDF-')) throw new Error()
        const source = await PDFDocument.load(await file.arrayBuffer(), { updateMetadata: false })
        const indices = source.getPageIndices()
        if (!indices.length) throw new Error()
        for (const page of await output.copyPages(source, indices)) output.addPage(page)
      } else {
        const png = ext === 'png'
        const signature = png ? [137, 80, 78, 71, 13, 10, 26, 10] : [255, 216, 255]
        if (!signature.every((value, i) => header[i] === value)) throw new Error()
        const bytes = await photoBytes(file, png)
        const image = png ? await output.embedPng(bytes) : await output.embedJpg(bytes)
        const { width, height } = image.scaleToFit(842, 842)
        output.addPage([width, height]).drawImage(image, { x: 0, y: 0, width, height })
      }
    } catch (error) {
      // pdf-lib의 ES5 빌드는 암호 오류를 일반 Error 객체로 반환하기도 한다.
      const encrypted = error instanceof EncryptedPDFError
        || (error instanceof Error && error.message === new EncryptedPDFError().message)
      const reason = encrypted ? PRECHECK_MESSAGES.encrypted
        : '파일을 열 수 없습니다. 정상적인 PDF·JPG·PNG 파일로 바꿔 주세요.'
      throw new PageError(`${index + 1}번째 파일 · ${reason}`)
    }
  }
  const bytes = await output.save({ addDefaultPage: false })
  const name = label.replace(/[^가-힣a-zA-Z0-9_-]+/g, '_').slice(0, 40)
  return new File([new Uint8Array(bytes)], `${name}_${output.getPageCount()}쪽.pdf`, { type: 'application/pdf' })
}
