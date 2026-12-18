const MAX_FILE_SIZE = 10 * 1024 * 1024
const MAX_PIXELS = 20_000_000
const FILE_ERROR = 'JPG 또는 PNG 이미지 파일을 확인해 주세요.'

export function checkSignatureFile(file: Pick<File, 'type' | 'size'>, bytes: Uint8Array) {
  if (file.size > MAX_FILE_SIZE) throw new Error('서명 이미지는 10MB 이하로 올려 주세요.')
  const png = [137, 80, 78, 71, 13, 10, 26, 10].every((byte, i) => bytes[i] === byte)
  const jpeg = bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255
  if (!file.size || (!png && !jpeg) || (file.type && file.type !== (png ? 'image/png' : 'image/jpeg'))) {
    throw new Error(FILE_ERROR)
  }
}

/** 종이 배경을 제외한 획의 범위를 구한다. 직접 그린 서명은 투명도만 본다. */
export function inkBounds(pixels: Uint8ClampedArray, width: number, scan: boolean) {
  const height = pixels.length / (width * 4)
  let left = width, top = height, right = -1, bottom = -1, strong = 0, count = 0
  for (let i = 0; i < pixels.length; i += 4) {
    if (scan) {
      const gray = pixels[i] * 0.299 + pixels[i + 1] * 0.587 + pixels[i + 2] * 0.114
      pixels[i + 3] *= Math.min(1, Math.max(0, (242 - gray) / 150))
      pixels[i] = 20
      pixels[i + 1] = 24
      pixels[i + 2] = 32
    }
    if (pixels[i + 3] < 16) continue
    if (pixels[i + 3] >= 155) strong++
    count++
    const x = (i / 4) % width, y = Math.floor(i / 4 / width)
    left = Math.min(left, x)
    right = Math.max(right, x)
    top = Math.min(top, y)
    bottom = Math.max(bottom, y)
  }
  if (!count || (scan && (count < 30 || strong < 20))) return null
  return { left, top, right, bottom }
}

export function signaturePng(canvas: HTMLCanvasElement, padding: number, scan = false): string {
  const context = canvas.getContext('2d')
  if (!context) return ''
  const image = context.getImageData(0, 0, canvas.width, canvas.height)
  const bounds = inkBounds(image.data, image.width, scan)
  if (!bounds) return ''
  const x = Math.max(0, bounds.left - padding)
  const y = Math.max(0, bounds.top - padding)
  const cropped = document.createElement('canvas')
  cropped.width = Math.min(image.width, bounds.right + padding + 1) - x
  cropped.height = Math.min(image.height, bounds.bottom + padding + 1) - y
  const output = cropped.getContext('2d')
  if (!output) return ''
  output.putImageData(image, -x, -y)
  return cropped.toDataURL('image/png')
}

/** 업로드한 원본은 전송하지 않고 서식 저장 형식인 투명 PNG로 변환한다. */
export async function readSignatureImage(file: File): Promise<string> {
  checkSignatureFile(file, new Uint8Array(await file.slice(0, 8).arrayBuffer()))
  const image = await createImageBitmap(file).catch(() => { throw new Error(FILE_ERROR) })
  try {
    if (image.width * image.height > MAX_PIXELS) throw new Error('이미지 크기가 너무 큽니다.')
    const ratio = Math.min(1, 1200 / Math.max(image.width, image.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.width * ratio))
    canvas.height = Math.max(1, Math.round(image.height * ratio))
    const context = canvas.getContext('2d')
    if (!context) throw new Error(FILE_ERROR)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const png = signaturePng(canvas, 8, true)
    if (!png) throw new Error('서명이 잘 보이지 않습니다. 흰 종이에 진하게 쓴 서명을 다시 올려 주세요.')
    return png
  } finally {
    image.close()
  }
}
