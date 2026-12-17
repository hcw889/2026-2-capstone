/** PDF points are 1/72 inch, CSS pixels are 1/96 inch. Images already use pixels. */
const PDF_TO_CSS = 96 / 72

/** Fit the widest rotated page, capped at its natural CSS size. */
export function fitDocumentScale(
  sizes: readonly { width: number; height: number }[],
  availableWidth: number,
  rotation: number,
  isPdf = false,
): number {
  const turned = rotation === 90 || rotation === 270
  const widest = Math.max(0, ...sizes.map((size) => turned ? size.height : size.width))
  return availableWidth > 0 && widest > 0
    ? Math.min(isPdf ? PDF_TO_CSS : 1, availableWidth / widest)
    : 1
}

/** Sample each physical screen pixel twice per axis, within the per-page canvas budget. */
export function pdfCanvasSize(cssWidth: number, cssHeight: number, pixelRatio: number) {
  const width = Math.max(1, Math.round(cssWidth * pixelRatio))
  const height = Math.max(1, Math.round(cssHeight * pixelRatio))
  const factor = Math.min(2, Math.sqrt(16_000_000 / (width * height)), 16_384 / Math.max(width, height))
  return {
    width: Math.max(1, Math.floor(width * factor)),
    height: Math.max(1, Math.floor(height * factor)),
  }
}
