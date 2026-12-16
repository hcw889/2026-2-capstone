import assert from 'node:assert/strict'
import test from 'node:test'

import type { DocRequirementRow, UploadedDocument } from '../src/api.ts'
import { PRECHECK_MESSAGES } from '../src/lib/file-precheck.ts'
import {
  deadlineText, landedDocument, pickProblem, progressText, resubmissionOpen, resubmitSlots,
} from '../src/pages/applicant/resubmit-model.ts'

const doc = (id: number, slot: string) => ({ document_id: id, slot_key: slot }) as UploadedDocument
const row = (slot: string, upload: boolean, documents: UploadedDocument[]) =>
  ({ slot_key: slot, upload, documents }) as DocRequirementRow

test('re-upload is offered only when the server opens it', () => {
  assert.equal(resubmissionOpen({ open: true, ends_at: '2027-01-05T18:00' }), true)
  assert.equal(resubmissionOpen({ open: false, ends_at: null }), false)
  assert.equal(resubmissionOpen(undefined), false)
  assert.equal(resubmissionOpen(null), false)
})

test('the deadline is written in Korean local time, and nothing without a deadline', () => {
  assert.equal(deadlineText('2027-01-05T18:00'), '2027. 1. 5. 오후 6:00까지 다시 올릴 수 있습니다.')
  assert.equal(deadlineText(null), '')
})

test('only uploaded slots that already hold a document can be replaced', () => {
  const slots = resubmitSlots([
    row('resident_abstract', true, [doc(1, 'resident_abstract')]),
    row('nhis_payment', true, []),
    row('admin_info_consent', false, [doc(2, 'admin_info_consent')]),
  ])
  assert.deepEqual([...slots.keys()], ['resident_abstract'])
})

test('files the server would refuse by type or emptiness are stopped before sending', () => {
  assert.equal(pickProblem({ name: 'scan.PDF', size: 10 }), '')
  assert.equal(pickProblem({ name: 'photo.jpeg', size: 10 }), '')
  assert.equal(pickProblem({ name: 'photo.heic', size: 10 }), PRECHECK_MESSAGES.heic)
  assert.equal(pickProblem({ name: 'notes.docx', size: 10 }), PRECHECK_MESSAGES.format)
  assert.equal(pickProblem({ name: 'empty.pdf', size: 0 }), PRECHECK_MESSAGES.empty)
})

test('a missed response counts as saved only when the slot holds a new document number', () => {
  const docs = [doc(7, 'resident_abstract'), doc(8, 'nhis_payment')]
  assert.equal(landedDocument(7, docs, 'resident_abstract'), null)
  assert.equal(landedDocument(5, docs, 'resident_abstract')?.document_id, 7)
  assert.equal(landedDocument(5, docs, 'other_slot'), null)
})

test('progress reads as a percentage while sending, then as checking', () => {
  assert.equal(progressText('sending', 0, 0), '올리는 중 0%')
  assert.equal(progressText('sending', 50, 200), '올리는 중 25%')
  assert.equal(progressText('sending', 300, 200), '올리는 중 100%')
  assert.equal(progressText('reading', 200, 200), '서류를 확인하고 있습니다…')
})
