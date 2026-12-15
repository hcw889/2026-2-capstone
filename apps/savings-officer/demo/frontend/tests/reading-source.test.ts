import assert from 'node:assert/strict'
import test from 'node:test'
import { judgedAtLabel, readingSourceLabel, readingSourceLine } from '../src/pages/officer/reading-source.ts'

test('reading tiers become words an officer reads, keeping unknown raw values visible', () => {
  assert.equal(readingSourceLabel('fixture', 'fixture'), '시연용 고정 판독(견본 전용, 11-26 저녁 이전)')
  assert.equal(readingSourceLabel('pdftext', 'pdftext'), 'PDF 글자층')
  assert.equal(readingSourceLabel('localocr', 'pdftext'), 'PDF 글자층')
  assert.equal(readingSourceLabel('localocr', 'own'), '자체 OCR')
  assert.equal(readingSourceLabel('localocr', null), '서버 판독')
  assert.equal(readingSourceLabel('localocr', 'applevision'), '서버 판독(applevision)')
  assert.equal(readingSourceLabel('jbai', 'jbai'), '전북AI OCR')
  assert.equal(readingSourceLabel('manual', null), '판독 안 함(담당자 확인)')
  assert.equal(readingSourceLabel('none', null), '읽지 못함')
  assert.equal(readingSourceLabel('synthetic', 'synthetic'), '기타(synthetic)')
  assert.equal(readingSourceLabel(null, null), null)
  assert.equal(readingSourceLabel('  ', ''), null)
})

test('judged time uses the upload timestamp down to the minute', () => {
  assert.equal(judgedAtLabel('2026-11-26T15:59:12'), '2026-11-26 15:59')
  assert.equal(judgedAtLabel('2026-11-26'), null)
  assert.equal(judgedAtLabel(null), null)
})

test('one line joins the reading source and the judged time', () => {
  assert.equal(readingSourceLine({ ocr_tier: 'fixture', ocr_engine: 'fixture', uploaded_at: '2026-11-26T15:50:00' }),
    '판독 방식: 시연용 고정 판독(견본 전용, 11-26 저녁 이전) · 판정한 때: 2026-11-26 15:50')
  assert.equal(readingSourceLine({ ocr_tier: null, ocr_engine: null, uploaded_at: '2026-11-27T13:20:00' }), '판정한 때: 2026-11-27 13:20')
  assert.equal(readingSourceLine({ ocr_tier: null, ocr_engine: null, uploaded_at: '' }), null)
})
