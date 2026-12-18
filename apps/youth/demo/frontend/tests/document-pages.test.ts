import assert from 'node:assert/strict'
import test from 'node:test'
import { PDFDocument } from 'pdf-lib'
import { combineDocumentPages, moveFile, pageFileError } from '../src/lib/document-pages.ts'

async function pdf(name: string, widths: number[]) {
  const doc = await PDFDocument.create()
  for (const width of widths) doc.addPage([width, 700])
  return new File([new Uint8Array(await doc.save())], name, { type: 'application/pdf' })
}

test('원본 한 개는 파일명과 바이트를 그대로 보낸다', async () => {
  const file = await pdf('원본.pdf', [400, 440])
  assert.equal(await combineDocumentPages([file], '초본'), file)
})

test('동명 파일도 각각 유지하고 바꾼 순서대로 모든 쪽을 한 PDF로 합친다', async () => {
  const first = await pdf('같은이름.pdf', [410, 420])
  const second = await pdf('같은이름.pdf', [430])
  const original = [second, first]
  const sorted = moveFile(original, 1, -1)
  assert.equal(original[0], second)
  assert.deepEqual(moveFile(sorted, 0, -1), sorted)
  assert.equal(moveFile(sorted, 0, 1)[0], second)
  const file = await combineDocumentPages(sorted, '주민등록초본')
  assert.equal(file.name, '주민등록초본_3쪽.pdf')
  assert.equal(file.type, 'application/pdf')
  const output = await PDFDocument.load(await file.arrayBuffer())
  assert.deepEqual(output.getPages().map(page => page.getWidth()), [410, 420, 430])
})

test('중간의 빈 파일·잘못된 형식·손상된 PDF를 빼고 일부만 올리지 않는다', async () => {
  const valid = await pdf('one.pdf', [410])
  for (const name of ['bad.HEIC', 'bad.hwp', 'bad.pdf', 'bad.jpg', 'bad.png']) {
    const bad = new File(['not a document'], name)
    await assert.rejects(combineDocumentPages([valid, bad, valid], '초본'), /2번째 파일/)
  }
  assert.match(pageFileError([valid, new File([], 'empty.pdf')]), /2번째 파일/)
  assert.match(pageFileError([valid], ['png']), /PNG/)
  await assert.rejects(combineDocumentPages([], '초본'), /선택/)
})
