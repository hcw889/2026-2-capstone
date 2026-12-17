import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fitDocumentScale, pdfCanvasSize } from '../src/pages/officer/viewer-layout.ts'

test('fits the widest page of mixed sizes at narrow widths', () => {
  const sizes = [{ width: 595, height: 842 }, { width: 842, height: 595 }]
  const scale = fitDocumentScale(sizes, 264, 0)
  assert.equal(scale * 842, 264)
  assert.ok(scale * 595 < 264)
  assert.ok(scale * 842 * 2 > 264, 'zoom remains available within the stage')
})
test('fits rotated geometry, large image originals, and preserves small originals', () => {
  assert.equal(fitDocumentScale([{ width: 600, height: 1200 }], 300, 90), 0.25)
  assert.equal(fitDocumentScale([{ width: 600, height: 1200 }], 300, 270), 0.25)
  assert.equal(fitDocumentScale([{ width: 1240, height: 1754 }], 310, 180), 0.25)
  assert.equal(fitDocumentScale([{ width: 200, height: 300 }], 700, 0), 1)
})
test('loading and zero-sized containers have a finite fallback', () => {
  assert.equal(fitDocumentScale([], 300, 0), 1)
  assert.equal(fitDocumentScale([{ width: 595, height: 842 }], 0, 0), 1)
})

test('PDF fit uses CSS inches, respects narrow panes and leaves image pixels alone', () => {
  const pages = [{ width: 595.28, height: 841.89 }]
  assert.equal(fitDocumentScale(pages, 726, 0, true), 726 / 595.28)
  assert.equal(fitDocumentScale(pages, 400, 90, true), 400 / 841.89)
  assert.equal(fitDocumentScale(pages, 1200, 180, true), 96 / 72)
  assert.equal(fitDocumentScale(pages, 726, 0, false), 1)
})

test('samples the displayed page on whole device pixels, including fractional display zoom', () => {
  assert.deepEqual(pdfCanvasSize(595, 841, 1), { width: 1190, height: 1682 })
  assert.deepEqual(pdfCanvasSize(595, 841, 1.25), { width: 1488, height: 2102 })
  assert.deepEqual(pdfCanvasSize(726, 1026, 2), { width: 2904, height: 4104 })
  assert.deepEqual(pdfCanvasSize(1026, 726, 2), { width: 4104, height: 2904 })
})

test('large zooms and long scans respect the canvas budget in both orientations', () => {
  for (const [w, h] of [[2178, 3080], [3080, 2178], [500, 24000], [24000, 500]]) {
    const { width, height } = pdfCanvasSize(w, h, 3)
    assert.ok(width * height <= 16_000_000)
    assert.ok(Math.max(width, height) <= 16_384)
    assert.ok(Math.abs(width / w - height / h) <= 1 / Math.min(w, h))
  }
})
