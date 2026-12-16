import assert from 'node:assert/strict'
import test from 'node:test'

import { previewKind } from '../src/lib/preview-kind.ts'

test('a PDF is recognised from both its file name and the server format value', () => {
  for (const value of ['pdf', 'PDF', '주민등록초본.pdf', 'a.b.PDF']) assert.equal(previewKind(value), 'pdf', value)
  for (const value of ['png', 'jpg', '사진.jpeg', 'notpdf', 'pdf.png']) assert.equal(previewKind(value), 'image', value)
})
