import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'

import {
  fetchFormLayout,
  fetchApplicantForms,
  fetchOriginalHwpOptions,
  fetchSubsidyItems,
  saveSubsidyItems,
  type FormFieldLayout,
  type FormLayout,
  type Identity,
  type SubsidySelection,
  type SelfCheckResult,
  type SubsidyState,
} from '../api.ts'
import FormSignatureDialog from './FormSignatureDialog.tsx'
import AccountInputs from './AccountInputs.tsx'
import type { ConsentValue } from './consent-model.ts'
import { isValidEmail, normalizeEmail } from './email.ts'
import { addSecondRound, canAddSecondRound, examFields, formatJobInput, jobInputType, validJobInput } from './job-input.ts'
import { formatPhone, isValidPhone, phoneCursorPosition } from './phone.ts'
import { EMPTY_FORM1, type Form1Value } from './form1-model.ts'
import { JOB_PACKAGE_SELF_CHECK_ITEMS, type SelfCheckAnswers } from './form2-model.ts'
import ConfirmDialog from '../components/ConfirmDialog.tsx'
import Notice from '../components/Notice.tsx'
import MoreInfo from '../components/MoreInfo.tsx'
import Icon from '../components/Icon.tsx'
import Spinner from '../components/Spinner.tsx'
import { friendlyError } from '../lib/error-copy.ts'
import { splitEmphasis } from '../lib/emphasis.ts'
import { choiceSatisfied, circleMarkBox, toggledChoices } from '../lib/form-choice.ts'
import './pdf-forms-workspace.css'

type ActiveForm = { formNo: string; mode: 'edit' | 'preview' }

interface Props {
  applicationId: number
  generic?: boolean
  startOnApplication?: boolean
  identity: Identity | null
  form1: Form1Value
  answers: SelfCheckAnswers
  consent: ConsentValue
  checkResult: SelfCheckResult | null
  onForm1: (value: Form1Value) => void
  onAnswers: (value: SelfCheckAnswers) => void
  onConsent: (value: ConsentValue) => void
  onBusyChange?: (busy: boolean) => void
  onFlush: () => Promise<void>
  onChangedSubsidy?: (state: SubsidyState) => void
  onContinue: () => void
  continuing: boolean
  error: string
  readOnly?: boolean
  onProgress: (completed: number, total: number) => void
  /** 제목 아래 한 줄로 보이는 저장 상태. 없으면 자동 저장 안내를 보인다. */
  saveStatus?: ReactNode
}

function truthy(value: unknown): boolean {
  if (typeof value === 'string') return value.trim().length > 0
  if (Array.isArray(value)) return value.length > 0
  if (value && typeof value === 'object' && 'y' in value) {
    const date = value as { y?: string; m?: string; d?: string }
    return !!(date.y && date.m && date.d)
  }
  return Boolean(value)
}

function dateText(value: unknown): string {
  if (!value || typeof value !== 'object' || !('y' in value)) return ''
  const date = value as { y?: string; m?: string; d?: string }
  return [date.y, date.m, date.d].filter(Boolean).join('. ')
}

function applyFieldFormat(value: string, format: FormFieldLayout['format']): string {
  if (format === 'yy') {
    const digits = value.replace(/\D/g, '')
    return digits.length >= 2 ? digits.slice(-2) : digits
  }
  return value
}

function autoDateText(layout: FormLayout, field: FormFieldLayout): string {
  if (!field.date_part) return ''
  const [year, month, day] = layout.auto_date.split('-')
  if (field.date_part === 'year') return field.format === 'yy' ? year.slice(-2) : year
  return String(Number(field.date_part === 'month' ? month : day))
}

function readForm(form1: Form1Value, key: string): unknown {
  return (form1 as unknown as Record<string, unknown>)[key]
}

const isAccountField = (key: string) => key === 'bankName' || key === 'accountNo'
const preparationTitle = '지원 자격 확인 · 입금받을 계좌'
const preparationKeys = [
  ...JOB_PACKAGE_SELF_CHECK_ITEMS.map(item => `self_check.${item.no}`),
  'bankName', 'accountNo', 'accountHolder', 'bankbookFileName',
]

function requiredKeys(formNo: string): string[] {
  if (formNo === 'job_application') return [
    'name', 'birth', 'address', 'mobile', 'email', 'job.signature',
  ]
  if (formNo === 'job_consent') return ['consent.privacy', 'consent.thirdParty', 'consent.job.signature']
  return ['self_check.1', 'self_check.2']
}

function fieldGroup(key: string): string {
  if (key.startsWith('self_check.')) return key.split('.').slice(0, 2).join('.')
  if (key.startsWith('consent.')) return key.split('.').slice(0, 2).join('.')
  if (key.startsWith('subsidy.')) return key.split('.').slice(0, 2).join('.')
  return key.split('.')[0]
}

export function ApplicantFormsBulkMenu({ applicationId, refreshKey }: { applicationId: number; refreshKey?: number }) {
  const [hwp, setHwp] = useState<{ url: string | null; label: string | null }>({ url: null, label: null })

  useEffect(() => {
    let alive = true
    const refresh = () => {
      fetchOriginalHwpOptions(applicationId)
        .then((hwpOptions) => {
          if (!alive) return
          setHwp(hwpOptions)
        }).catch(() => undefined)
    }
    refresh()
    window.addEventListener('focus', refresh)
    return () => {
      alive = false
      window.removeEventListener('focus', refresh)
    }
  }, [applicationId, refreshKey])

  return (
    <details className="pdf-forms__bulk-menu"><summary className="btn btn--small"><DownloadIcon /> 내려받기 <span aria-hidden="true">▾</span></summary>
      <a href={`/api/applications/${applicationId}/forms/files/written.pdf`}><DownloadIcon /> <span>PDF 다운로드</span></a>
      {hwp.url && hwp.label && <a href={hwp.url}><DownloadIcon /> <span>HWP 다운로드</span></a>}
    </details>
  )
}

function DownloadIcon() {
  return <svg className="pdf-forms__download-icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">
    <path d="M10 2.5v9m0 0 3.5-3.5M10 11.5 6.5 8M3.5 13v3.5h13V13" />
  </svg>
}

export default function PdfFormsWorkspace(props: Props) {
  return <FormsEditor key={`${props.applicationId}-${!!props.generic}-${!!props.readOnly}`} {...props} />
}

function FormsEditor({
  applicationId, identity, form1, answers, consent, generic = false, startOnApplication = false,
  checkResult, onForm1, onAnswers, onConsent,
  onBusyChange, onFlush, onChangedSubsidy, onContinue, continuing, error, readOnly = false, onProgress, saveStatus,
}: Props) {
  const [formNos, setFormNos] = useState<string[]>([])
  const [layouts, setLayouts] = useState<Record<string, FormLayout>>({})
  const [preparing, setPreparing] = useState(!generic && !startOnApplication)
  const panelRef = useRef<HTMLElement>(null)
  const availableFormCount = formNos.length ? formNos.length + (generic ? 0 : 1) : 0
  const [active, setActive] = useState<ActiveForm | null>(null)
  const [page, setPage] = useState(0)
  const [localError, setLocalError] = useState('')
  const [saving, setSaving] = useState(false)
  const [accountBusy, setAccountBusy] = useState(false)
  useEffect(() => { onBusyChange?.(saving || accountBusy); return () => onBusyChange?.(false) }, [saving, accountBusy, onBusyChange])
  const [resetTarget, setResetTarget] = useState<string | null>(null)
  const [attempted, setAttempted] = useState(false)
  const [signatureTarget, setSignatureTarget] = useState<string | null>(null)
  const [uploadModes, setUploadModes] = useState<Record<string, boolean>>({})
  const signatureTrigger = useRef<HTMLButtonElement>(null)
  const [previewKey, setPreviewKey] = useState(0)
  const [downloadVersion, setDownloadVersion] = useState(0)
  const [subsidy, setSubsidy] = useState<SubsidyState | null>(null)
  const subsidySelections = subsidy?.selections ?? []
  const selectedItems = subsidySelections.map(item => item.item_type)
  const scrollRef = useRef<HTMLDivElement>(null)
  const sessionEpoch = useRef(0)
  const pendingOperation = useRef<number | null>(null)
  const resetPending = useRef<number | null>(null)
  const [availablePageWidth, setAvailablePageWidth] = useState(794)
  const selfCheckItems = generic ? [] : JOB_PACKAGE_SELF_CHECK_ITEMS

  useEffect(() => {
    let alive = true
    sessionEpoch.current += 1
    pendingOperation.current = null
    fetchApplicantForms(applicationId)
      .then(async (availableForms) => {
        const items = await Promise.all(availableForms.map(({ form_no }) => fetchFormLayout(applicationId, form_no)))
        if (!alive) return
        setFormNos(availableForms.map((item) => item.form_no))
        setLayouts(Object.fromEntries(items.map((item) => [item.form_no, item])))
        if (availableForms.length) setActive({ formNo: availableForms[0].form_no, mode: readOnly ? 'preview' : 'edit' })
        else setLocalError('작성할 서식이 없습니다.')
      })
      .catch((e: unknown) => {
        if (alive) setLocalError(friendlyError(e, '서식을 불러오지 못했습니다. 다시 시도해 주세요.'))
      })
    if (!generic) {
      fetchSubsidyItems(applicationId).then((state) => {
        if (!alive) return
        setSubsidy(state)
      }).catch(() => { if (alive) setLocalError('신청 횟수를 불러오지 못했습니다. 새로고침해 주세요.') })
    }
    return () => { alive = false; sessionEpoch.current += 1 }
  }, [applicationId, generic, readOnly])

  const runSavedAction = async (action: (isCurrent: () => boolean) => void | Promise<void>, flush = true) => {
    if (pendingOperation.current !== null || continuing) return
    const epoch = sessionEpoch.current
    const isCurrent = () => epoch === sessionEpoch.current
    pendingOperation.current = epoch
    setSaving(true)
    setLocalError('')
    try {
      if (!readOnly && flush) await onFlush()
      if (!isCurrent()) return
      await action(isCurrent)
      if (isCurrent()) setDownloadVersion((key) => key + 1)
    } catch (e: unknown) {
      if (isCurrent()) setLocalError(friendlyError(e, '서식을 저장하지 못했습니다. 다시 시도해 주세요.'))
    } finally {
      if (isCurrent()) {
        pendingOperation.current = null
        setSaving(false)
      }
    }
  }

  useEffect(() => {
    const epoch = resetPending.current
    if (epoch === null) return
    resetPending.current = null
    void onFlush().then(() => {
      if (epoch !== sessionEpoch.current) return
      setDownloadVersion((version) => version + 1)
    }).catch((e: unknown) => {
      if (epoch === sessionEpoch.current) setLocalError(friendlyError(e, '서식을 저장하지 못했습니다. 다시 시도해 주세요.'))
    }).finally(() => {
      if (epoch === sessionEpoch.current) { pendingOperation.current = null; setSaving(false) }
    })
  }, [answers, consent, form1, onFlush])

  useEffect(() => {
    const viewport = scrollRef.current
    if (!viewport) return
    const update = () => setAvailablePageWidth(Math.max(1, viewport.clientWidth - 28))
    update()
    const observer = new ResizeObserver(update)
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [active, preparing])

  const currentLayout = active ? layouts[active.formNo] : undefined
  const pageSize = currentLayout?.page_sizes[page]
  const pageWidth = Math.min(794, Math.max(620, availablePageWidth))
  const scale = pageSize ? pageWidth / pageSize.width : 1

  const allFields = () => Object.values(layouts).flatMap((layout) => Object.entries(layout.fields))
  const genericField = (key: string) => allFields().find(([id]) => id === key)?.[1]
  const readChoice = (key: string): boolean => {
    if (generic) return readForm(form1, key) === true
    const [group, option] = [fieldGroup(key), key.split('.').slice(-1)[0]]
    if (group.startsWith('self_check.')) return answers[Number(group.split('.')[1])] === option
    if (group === 'consent.privacy') return consent.privacy === option
    if (group === 'consent.thirdParty') return consent.thirdParty === option
    if (group.startsWith('subsidy.')) return selectedItems.includes(group.split('.')[1])
    return readForm(form1, group) === option
  }

  const readText = (key: string): string => {
    if (generic) { const value = readForm(form1, key); return typeof value === 'string' ? value : '' }
    if (key === 'birth') return dateText(form1.birth)
    if (key === 'name' && identity) return identity.name
    // 신청서 맨 아래 "신청인 :" 칸도 본인인증 성명으로 채운다.
    if (key === 'job.applicantName') return identity?.name ?? (typeof form1.name === 'string' ? form1.name : '')
    if (key.startsWith('consent.job.') && !key.endsWith('signature')) {
      const date = new Date()
      if (key.endsWith('.year')) return String(date.getFullYear())
      if (key.endsWith('.month')) return String(date.getMonth() + 1)
      if (key.endsWith('.day')) return String(date.getDate())
    }
    if (key.startsWith('job.application')) {
      const date = new Date()
      if (key.endsWith('Month')) return String(date.getMonth() + 1)
      if (key.endsWith('Day')) return String(date.getDate())
    }
    if (key.startsWith('consent.job.')) return ''
    const suitLink = key.match(/^job\.suit\.(\d+)\.(company|location|date)$/)
    if (suitLink && selectedItems.includes('interview')) {
      const selection = subsidySelections.find((item) => item.item_type === 'suit')
      const interviewTurn = selection?.linked_interview_indices[Number(suitLink[1]) - 1]
      if (interviewTurn) return String(readForm(form1, `job.interview.${interviewTurn}.${suitLink[2]}`) || '')
    }
    const value = readForm(form1, key)
    if (typeof value === 'string') return value
    if (key === 'birth') return dateText(value)
    return ''
  }

  const requiredItems = (formNo: string): string[] => {
    const keys = generic ? Object.entries(layouts[formNo]?.fields || {}).filter(([, field]) => field.required).map(([key]) => key) : requiredKeys(formNo)
    if (!generic && formNo === 'job_application') {
      for (const item of subsidySelections) {
        if (item.item_type === 'photo') keys.push('job.photo.paymentDate', 'job.photo.cost')
        if (item.item_type === 'certificate') keys.push(...examFields(item.count))
      }
    }
    for (const rule of layouts[formNo]?.requirements || []) {
      if (rule.kind === 'all_or_none') {
        if (rule.fields.some((field) => truthy(readForm(form1, field)))) keys.push(...rule.fields)
      } else if (readForm(form1, rule.field) === rule.equals) {
        keys.push(...rule.required)
      }
    }
    return keys
  }

  const requirementSatisfied = (key: string): boolean => {
    if (generic) {
      const field = genericField(key)
      if (field?.type === 'check') return choiceSatisfied(form1 as unknown as Record<string, unknown>, allFields(), key)
      return truthy(readForm(form1, key))
    }
    const format = jobInputType(key)
    if (key.startsWith('job.certificate.')) {
      const value = String(readForm(form1, key) ?? '').trim()
      return !!value && (!format || validJobInput(format, value))
    }
    if (format) return validJobInput(format, String(readForm(form1, key) ?? ''))
    if (key.startsWith('self_check.')) return !!answers[Number(key.split('.')[1])]
    if (key === 'consent.privacy') return !!consent.privacy
    if (key === 'consent.thirdParty') return !!consent.thirdParty
    if (key === 'ecContact') return isValidPhone(String(readForm(form1, key) || ''))
    if (key === 'accountHolder' && identity) return !!form1.accountHolder.trim() && form1.accountHolder.replace(/\s/g, '') === identity.name.replace(/\s/g, '')
    if (key === 'email') return isValidEmail(normalizeEmail(String(readForm(form1, key) || '')))
    if (key.endsWith('.signature')) return !!readForm(form1, key)
    return truthy(readForm(form1, key))
  }

  const missing = (formNo: string): string[] => requiredItems(formNo).filter((key) => !requirementSatisfied(key))

  const missingGroupBoxes = (formNo: string, targetPage: number): [number, number, number, number][] => {
    const fields = layouts[formNo]?.fields || {}
    const groups = new Map<string, [number, number, number, number]>()
    for (const missingKey of missing(formNo)) {
      const entry = Object.entries(fields).find(([fieldKey, field]) => field.type === 'check' && (fieldKey === missingKey || fieldGroup(fieldKey) === missingKey))
      if (!entry) continue
      const group = fieldGroup(entry[0])
      const groupBox = entry[1].choice_group_box || entry[1].group_box || entry[1].choice_box || entry[1].box
      if (entry[1].page !== targetPage) continue
      const box: [number, number, number, number] = [...groupBox] as [number, number, number, number]
      groups.set(`${targetPage}-${group}`, box)
    }
    return [...groups.values()]
  }

  const hasStarted = (formNo: string): boolean => requiredItems(formNo).some(requirementSatisfied)

  const missingPreparation = generic ? [] : preparationKeys.filter(key => !requirementSatisfied(key))
  const preparationDone = !generic && missingPreparation.length === 0
  const completedFormCount = formNos.filter(
    (formNo) => !!layouts[formNo] && missing(formNo).length === 0,
  ).length + Number(preparationDone)
  const allReady = availableFormCount > 0 && completedFormCount === availableFormCount

  const setText = (key: string, value: string) => {
    if (key === 'name' && identity) return
    if (key === 'birth' && identity) return
    if (key === 'job.applicantName') return
    if (key === 'consent.privacy') { onConsent({ ...consent, privacy: value }); return }
    if (key === 'consent.thirdParty') { onConsent({ ...consent, thirdParty: value }); return }
    if (key === 'birth' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
      const [y, m, d] = value.split('-')
      onForm1({ ...form1, birth: { y, m: String(Number(m)), d: String(Number(d)) } })
      return
    }
    if (key === 'mobile' || key === 'ecContact') value = formatPhone(value)
    onForm1({ ...(form1 as unknown as Record<string, unknown>), [key]: value } as unknown as Form1Value)
  }

  const changeSubsidy = (update: (state: SubsidyState) => SubsidySelection[], focusId?: string) => {
    void runSavedAction(async isCurrent => {
      const state = await fetchSubsidyItems(applicationId)
      if (!isCurrent()) return
      const saved = await saveSubsidyItems(applicationId, update(state))
      if (!isCurrent()) return
      setSubsidy(saved)
      onChangedSubsidy?.(saved)
      if (focusId) requestAnimationFrame(() => {
        if (isCurrent()) document.getElementById(focusId)?.focus()
      })
    }, false)
  }

  const toggleChoice = (key: string, checked: boolean) => {
    if (generic) {
      onForm1(toggledChoices(form1 as unknown as Record<string, unknown>, allFields(), key, checked) as unknown as Form1Value)
      return
    }
    const group = fieldGroup(key)
    const option = key.split('.').slice(-1)[0]
    if (group.startsWith('self_check.')) {
      const no = group.split('.')[1]
      const answer = option as '예' | '아니오'
      onAnswers({ ...answers, [Number(no)]: checked ? answer : undefined })
      return
    }
    if (group === 'consent.privacy') { onConsent({ ...consent, privacy: checked ? option : '' }); return }
    if (group === 'consent.thirdParty') { onConsent({ ...consent, thirdParty: checked ? option : '' }); return }
    if (group.startsWith('subsidy.')) {
      const itemType = group.split('.')[1]
      changeSubsidy(state => {
        if (!checked) return state.selections.filter(item => item.item_type !== itemType)
        if (state.selections.some(item => item.item_type === itemType)) return state.selections
        return [...state.selections, { item_type: itemType, count: 1, receipts: [null], linked_interview_indices: [1] }]
      })
      return
    }
    const value = readForm(form1, group)
    onForm1({ ...(form1 as unknown as Record<string, unknown>), [group]: checked ? option : value === option ? '' : value } as unknown as Form1Value)
  }

  const signatureValue = (key: string): string => {
    const value = readForm(form1, key)
    return typeof value === 'string' ? value : ''
  }

  const resetForm = async (formNo: string) => {
    if (readOnly || pendingOperation.current !== null || continuing) return
    setResetTarget(null)
    const epoch = sessionEpoch.current
    pendingOperation.current = epoch
    setSaving(true)
    setLocalError('')
    try {
      if (epoch !== sessionEpoch.current) return
      resetPending.current = epoch
      if (generic) {
        const next = { ...(form1 as unknown as Record<string, unknown>) }
        for (const [key, field] of Object.entries(layouts[formNo]?.fields || {})) if (!field.readonly) next[key] = field.type === 'check' ? false : ''
        onForm1(next as unknown as Form1Value)
      } else if (formNo === 'job_consent') {
        onConsent({ ...consent, privacy: '', thirdParty: '' })
        onForm1({ ...(form1 as unknown as Record<string, unknown>), 'consent.job.signature': '' } as unknown as Form1Value)
      } else {
        // 동의서 서명도 form1에 함께 저장되므로 신청서만 초기화할 때는 유지한다.
        const reset = {
          ...EMPTY_FORM1,
          bankName: form1.bankName,
          accountNo: form1.accountNo,
          accountHolder: form1.accountHolder,
          bankbookFileName: form1.bankbookFileName,
          'consent.job.signature': signatureValue('consent.job.signature'),
        }
        if (identity) {
          reset.name = identity.name
          const [y, m, d] = identity.birth.split('-')
          reset.birth = { y, m: String(Number(m)), d: String(Number(d)) }
        }
        onForm1(reset)
      }
      setUploadModes(modes => Object.fromEntries(
        Object.entries(modes).filter(([key]) => !layouts[formNo]?.fields[key]),
      ))
      setSignatureTarget(null)
    } catch (e: unknown) {
      if (epoch !== sessionEpoch.current) return
      resetPending.current = null
      pendingOperation.current = null
      setSaving(false)
      setLocalError(friendlyError(e, '서식을 저장하지 못했습니다. 다시 시도해 주세요.'))
    }
  }

  const startPreview = async (formNo: string) => {
    await runSavedAction(() => {
      setPreviewKey((key) => key + 1)
      setPage(0)
      setSignatureTarget(null)
      setActive({ formNo, mode: 'preview' })
      scrollRef.current?.scrollTo({ top: 0, left: 0 })
    })
  }

  const focusPanel = () => window.requestAnimationFrame(() => {
    panelRef.current?.focus({ preventScroll: true })
    panelRef.current?.scrollIntoView({ block: 'start' })
  })

  const selectPreparation = () => {
    if (preparing) { focusPanel(); return }
    void runSavedAction(() => {
      setSignatureTarget(null)
      setPreparing(true)
      focusPanel()
    })
  }

  const selectForm = (formNo: string, focusMissing = false) => {
    if (!preparing && !focusMissing && formNo === active?.formNo) return
    void runSavedAction(() => {
      const remaining = focusMissing ? missing(formNo) : []
      const first = Object.entries(layouts[formNo].fields).find(([key]) =>
        remaining.includes(key) || remaining.includes(fieldGroup(key)),
      )
      if (!generic && !focusMissing) focusPanel()
      setPreparing(false)
      setPage(first?.[1].page ?? 0)
      setSignatureTarget(null)
      setActive({ formNo, mode: readOnly ? 'preview' : 'edit' })
      scrollRef.current?.scrollTo({ top: 0, left: 0 })
      if (focusMissing) window.requestAnimationFrame(() => {
        const field = scrollRef.current?.querySelector<HTMLElement>('[aria-invalid=true], .is-missing')
        if (field) field.focus()
        else scrollRef.current?.scrollIntoView({ block: 'center' })
      })
    })
  }

  const submitWorkspace = () => {
    if (readOnly || pendingOperation.current !== null || continuing || accountBusy) return
    setAttempted(true)
    if (!allReady) {
      setLocalError('')
      window.requestAnimationFrame(() => document.getElementById('workspace-errors')?.focus())
      return
    }
    onContinue()
  }

  const templateVersion = currentLayout?.template_version
  const pageImageUrl = active
    ? `/api/applications/${applicationId}/forms/${encodeURIComponent(active.formNo)}/pages/${page + 1}.png?preview=${active.mode === 'preview' ? 'true' : 'false'}&v=${previewKey}${templateVersion ? '&template=' + encodeURIComponent(templateVersion) : ''}`
    : ''

  const renderField = ([key, field]: [string, FormFieldLayout], fieldIndex: number) => {
    if (!active || field.page !== page) return null
    const [x0, y0, x1, y1] = field.box
    const boxStyle = {
      left: x0 * scale,
      top: y0 * scale,
      width: Math.max(8, (x1 - x0) * scale),
      height: Math.max(8, (y1 - y0) * scale),
    }
    // 신청서에도 표시되는 은행·계좌는 첫 화면에서 한 번만 집계한다.
    const sharedAccount = !generic && isAccountField(key)
    const isMissing = (sharedAccount && missingPreparation.includes(key)) || missing(active.formNo).some((required) => required === key || fieldGroup(key) === required)
    const label = sharedAccount ? (key === 'bankName' ? '은행명' : '계좌번호') : field.anchor || field.label || '입력 항목'
    const publicId = `pdf-input-${fieldIndex}`
    const fieldRef = `${field.page}-${fieldIndex}`
    if (field.type === 'check') {
      const checked = readChoice(key)
      if (field.control === 'radio_text') {
        const optionGroup = fieldGroup(key)
        const [gx0, gy0, gx1, gy1] = field.group_box || field.box
        const groupWidth = (gx1 - gx0) * scale
        const groupHeight = (gy1 - gy0) * scale
        const isYes = key.endsWith('.예')
        const half = groupWidth / 2
        const radioStyle = { left: gx0 * scale + (isYes ? 0 : half), top: gy0 * scale, width: half, height: groupHeight, fontSize: Number(field.size || 9) * scale }
        const groupKeys = Object.keys(layouts[active.formNo].fields).filter((fieldKey) => fieldGroup(fieldKey) === optionGroup)
        const radioName = `pdf-radio-${active.formNo}-${Object.keys(layouts[active.formNo].fields).indexOf(groupKeys[0])}`
        return (
          <Fragment key={key}>
            <label data-field-ref={fieldRef} className={`pdf-form__radio-text pdf-form__radio-text--${field.font_family || 'sans'}`} style={radioStyle}>
              <input id={publicId} type="radio" name={radioName} checked={checked} disabled={readOnly} aria-invalid={attempted && isMissing || undefined} aria-describedby={attempted && isMissing ? 'pdf-field-guidance' : undefined} aria-label={`${label} ${field.label || '선택'}`} onChange={() => toggleChoice(key, true)} />
              <svg className={`pdf-form__radio-box ${checked ? 'is-checked' : ''}`} aria-hidden="true" style={{ width: Number(field.size || 9) * scale * 0.78, height: Number(field.size || 9) * scale * 0.78 }} viewBox="0 0 20 20"><rect x="1.5" y="1.5" width="17" height="17" /><path d="M4.5 10.5 8.2 14 15.5 6" /></svg>
              <span>{field.label || (isYes ? '예' : '아니오')}</span>
            </label>
          </Fragment>
        )
      }
      const [cx0, cy0, cx1, cy1] = field.click_box || field.box
      const clickStyle = {
        left: cx0 * scale,
        top: cy0 * scale,
        width: Math.max(8, (cx1 - cx0) * scale),
        height: Math.max(8, (cy1 - cy0) * scale),
      }
      const markSize = (Math.max(x1 - x0, y1 - y0) + 3) * scale
      return (
        <label key={key} data-field-ref={fieldRef} className="pdf-form__check" style={clickStyle}>
          <input
            id={publicId}
            type={generic && field.field_type === 'radio' ? 'radio' : 'checkbox'}
            name={generic && field.field_type === 'radio' ? field.group : undefined}
            checked={checked}
            aria-invalid={attempted && isMissing || undefined}
            aria-describedby={attempted && isMissing ? 'pdf-field-guidance' : undefined}
            disabled={readOnly}
            aria-label={`${label} ${field.label || '선택'}`}
            onChange={(event) => toggleChoice(key, event.currentTarget.checked)}
          />
          {checked && field.choice_mark === 'circle' && (() => {
            const [ox0, oy0, ox1, oy1] = circleMarkBox(field.box)
            return <svg
              className="pdf-form__circle-mark"
              data-choice-mark="circle"
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              aria-hidden="true"
              style={{ left: (ox0 - cx0) * scale, top: (oy0 - cy0) * scale, width: (ox1 - ox0) * scale, height: (oy1 - oy0) * scale }}
            ><ellipse cx="50" cy="50" rx="48" ry="46" vectorEffect="non-scaling-stroke" /></svg>
          })()}
          {checked && field.choice_mark !== 'circle' && <svg
            className="pdf-form__check-mark"
            width={markSize}
            height={markSize}
            viewBox="0 0 24 24"
            aria-hidden="true"
            style={{ left: (x0 - cx0 + (x1 - x0) / 2) * scale, top: (y0 - cy0 + (y1 - y0) / 2) * scale }}
          ><rect x="1" y="1" width="22" height="22" rx="1" /><path d="M5 12.5 10 17 19 7" /></svg>}
        </label>
      )
    }
    if (field.type === 'image') {
      const value = signatureValue(key)
      return (
        <button
          key={key}
          type="button"
          id={publicId}
          data-field-ref={fieldRef}
          disabled={readOnly || field.readonly}
          className={`pdf-form__sign ${isMissing && !requirementSatisfied(key) ? 'is-missing' : ''}`}
          style={boxStyle}
          aria-label="서명 입력란"
          title="눌러서 서명"
          onClick={event => {
            signatureTrigger.current = event.currentTarget
            setLocalError('')
            setSignatureTarget(key)
          }}
        >
          {value && <img src={value} alt="입력한 서명" />}
        </button>
      )
    }
    const value = readText(key)
    const invalidEmail = key === 'email' && !!value && !isValidEmail(normalizeEmail(value))
    const required = sharedAccount || requiredItems(active.formNo).includes(key)
    const round = key.match(/^job\.(interview|suit|certificate)\.(\d+)\./)
    const roundEnabled = !round || (subsidySelections.find((item) => item.item_type === round[1])?.count ?? 0) >= Number(round[2])
    const photoEnabled = !key.startsWith('job.photo.') || selectedItems.includes('photo')
    const format = !generic && roundEnabled && photoEnabled ? jobInputType(key) : undefined
    const hint = format === 'date' ? 'YYYY.MM.DD' : format === 'won' ? '예) 15,000원' : undefined
    const invalidFormat = format && !validJobInput(format, value)
    const suitField = key.match(/^job\.suit\.(\d+)\.(company|location|date)$/)
    const suitLink = suitField
      ? subsidySelections.find((item) => item.item_type === 'suit')?.linked_interview_indices[Number(suitField[1]) - 1]
      : null
    const suitFieldsLinked = !!suitField && selectedItems.includes('interview') && !!suitLink
    const locked = generic ? !!field.readonly : key === 'job.applicantName' || (!!identity && (key === 'name' || key === 'birth'))
    const dateValue = key === 'birth'
      ? (() => {
          const b = form1.birth
          if (!b.y || !b.m || !b.d) return ''
          return `${b.y}-${String(Number(b.m)).padStart(2, '0')}-${String(Number(b.d)).padStart(2, '0')}`
        })()
      : value
    if (field.auto_date) {
      const text = autoDateText(layouts[active.formNo], field)
      const reference = field.date_reference
      const autoSize = (reference?.size || Number(field.size || 10)) * (reference?.render_size_scale || 1) * scale
      const baseline = (reference?.render_baseline ?? reference?.baseline ?? field.y ?? y1) * scale
      return <span key={key} className={`pdf-form__auto-date pdf-form__auto-date--${reference?.font_family || 'sans'}`} aria-hidden="true" data-auto-date="true" style={{ left: x0 * scale, top: baseline - autoSize * 0.79, width: boxStyle.width, height: autoSize, fontSize: autoSize, lineHeight: `${autoSize}px`, textAlign: field.align || 'center' }}>{text}</span>
    }
    const baseFont = Math.min(12, Math.max(8, Number(field.size || 9) * scale))
    if (!generic && !readOnly && round?.[2] === '2' && /\.(exam|company)$/.test(key)
        && subsidy && canAddSecondRound(subsidy, round[1])) {
      const itemType = round[1]
      const item = subsidy.catalog.find(row => row.item_type === itemType)
      return <button type="button" key={key} className="pdf-form__text pdf-form__add-round"
        style={{ ...boxStyle, fontSize: baseFont }} aria-label={`${item?.label} 2차 추가`}
        onClick={() => changeSubsidy(state => addSecondRound(state, itemType), publicId)}>+ 2차 추가</button>
    }
    const fitFont = value.length > 0 ? Math.max(7, Math.min(baseFont, boxStyle.width / (value.length * 0.62))) : baseFont
    return (
      <Fragment key={key}>
        <input
        id={publicId}
        data-field-ref={fieldRef}
        type={generic && field.field_type === 'date' ? 'date' : generic && field.field_type === 'number' ? 'number' : key === 'email' ? 'email' : 'text'}
        className={`pdf-form__text pdf-form__text--${field.font_family || 'sans'} ${isMissing && required ? 'is-missing' : ''}`}
        style={{ ...boxStyle, fontSize: fitFont, textAlign: field.align || 'left' }}
        aria-label={label}
        placeholder={readOnly ? undefined : hint}
        aria-required={(!generic && required && key.startsWith('job.certificate.')) || undefined}
        aria-invalid={(attempted && invalidFormat) || invalidEmail || (attempted && isMissing) || undefined}
        aria-describedby={(attempted && invalidFormat) || invalidEmail || (attempted && isMissing) ? 'pdf-field-guidance' : undefined}
        value={applyFieldFormat(dateValue, field.format)}
        readOnly={readOnly || locked || !roundEnabled || !photoEnabled || suitFieldsLinked || key.startsWith('written') || key.includes('.year') || key.includes('.month') || key.includes('.day') || key.startsWith('job.application')}
        inputMode={format || key === 'ecContact' ? 'numeric' : undefined}
        maxLength={key === 'ecContact' ? 13 : undefined}
        onChange={(event) => {
          const input = event.currentTarget
          const next = event.currentTarget.value
          if (format) {
            const formatted = formatJobInput(format, next)
            const caret = input.selectionStart ?? next.length
            const digits = next.slice(0, caret).replace(/\D/g, '').length
            const pos = caret === next.length && formatted.endsWith('원') ? formatted.length - 1
              : caret === next.length ? formatted.length : phoneCursorPosition(formatted, digits)
            input.value = formatted
            input.setSelectionRange(pos, pos)
            setText(key, formatted)
          } else if (key === 'ecContact' || key === 'mobile') {
            const digitCount = next.slice(0, event.currentTarget.selectionStart ?? next.length).replace(/\D/g, '').length
            const formatted = formatPhone(next)
            setText(key, formatted)
            requestAnimationFrame(() => {
              input.setSelectionRange(phoneCursorPosition(formatted, digitCount), phoneCursorPosition(formatted, digitCount))
            })
          } else setText(key, key === 'email' ? normalizeEmail(next) : next)
        }}
        onBlur={key === 'email' ? () => setText(key, normalizeEmail(value)) : undefined}
        />
        {attempted && invalidFormat && <span className="pdf-form__email-hint" role="alert" style={{ left: x0 * scale, top: y1 * scale + 2 }}>
          {format === 'date' ? '날짜를 확인해 주세요. 예) 2026.03.03' : '원 단위 숫자를 입력해 주세요.'}
        </span>}
        {invalidEmail && <span className="pdf-form__email-hint" role="alert" style={{ left: x0 * scale, top: y1 * scale + 2, width: Math.max(150, 190 * scale) }}>이메일 형식으로 입력해 주세요.</span>}
      </Fragment>
    )
  }

  const itemLabelForStatus = (formNo?: string) => {
    const remaining = formNo ? missing(formNo).length : missingPreparation.length
    if (remaining === 0) return { state: 'done', label: '작성 완료', remaining }
    if (formNo ? hasStarted(formNo) : remaining < preparationKeys.length) return { state: 'draft', label: `작성 중 · 남은 항목 ${remaining}개`, remaining }
    return { state: 'empty', label: '미작성', remaining }
  }

  useEffect(() => {
    if (availableFormCount === 0) return
    onProgress(completedFormCount, availableFormCount)
  }, [availableFormCount, completedFormCount, onProgress])

  const formLabel = (formNo: string) => {
    const layout = layouts[formNo]
    if (!layout) return formNo
    if (!layout.public_form) return layout.title
    const shortTitle = layout.title.replace(/ 및 필수사항.*$/, '')
    return `${layout.public_form} ${shortTitle}`
  }

  const preparationStatus = itemLabelForStatus()
  const formIndex = !preparing && active ? formNos.indexOf(active.formNo) : -1
  const previousForm = formNos[formIndex - 1]
  const nextForm = formNos[formIndex + 1]
  const hasMissingFields = active && (missing(active.formNo).length > 0 ||
    (active.formNo === 'job_application' && missingPreparation.some(isAccountField)))
  const busy = saving || continuing || accountBusy
  const viewerContent = !preparing && active && currentLayout ? (
    <fieldset className={`pdf-form__contents${attempted ? ' is-attempted' : ''}`} disabled={busy}>
      <p id="pdf-field-guidance" className="sr-only">필수 입력 칸을 작성하고 형식 오류를 확인해 주세요.</p>
      <div className="pdf-form__toolbar">
        {active.mode === 'edit' && !readOnly && hasMissingFields && (
          <span className="pdf-form__legend">빨간 테두리 칸을 작성해 주세요.</span>
        )}
        <button type="button" className="btn" aria-label="이전 쪽" disabled={page <= 0} onClick={() => setPage((p) => Math.max(0, p - 1))}><Icon name="chevronLeft" /></button>
        <span>{page + 1} / {currentLayout.page_sizes.length}쪽</span>
        <button type="button" className="btn" aria-label="다음 쪽" disabled={page >= currentLayout.page_sizes.length - 1} onClick={() => setPage((p) => Math.min(currentLayout.page_sizes.length - 1, p + 1))}><Icon name="chevronRight" /></button>
      </div>
      {availablePageWidth < pageWidth && <p className="pdf-form__pan-hint">서식을 좌우로 밀어 전체 내용을 확인하세요.</p>}
      <div className="pdf-form__scroll" ref={scrollRef} data-form-scroll>
        <div
          className="pdf-form__page"
          data-form-page
          style={{ width: pageWidth, height: pageSize ? pageSize.height * scale : 'auto' }}
        >
          <img
            className="pdf-form__background"
            src={pageImageUrl}
            alt={`${formLabel(active.formNo)} ${page + 1}쪽 원본 서식`}
            draggable={false}
          />
          {active.mode === 'edit' && !readOnly && (
            <div className="pdf-form__overlay" style={{ width: pageWidth, height: pageSize ? pageSize.height * scale : 'auto' }}>
              {(currentLayout.masks || []).filter((mask) => mask.page === page).map((mask, index) => {
                const [x0, y0, x1, y1] = mask.box
                return <div
                  key={`mask-${index}`}
                  className="pdf-form__mask"
                  aria-hidden="true"
                  style={{ left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale }}
                />
              })}
              {Array.from(new Map(Object.entries(currentLayout.fields).filter(([, field]) => field.control === 'radio_text' && field.group_box).map(([, field]) => [JSON.stringify([field.page, field.group_box]), { page: field.page, box: field.group_box! }])).values()).filter((mask) => mask.page === page).map((mask, index) => {
                const [x0, y0, x1, y1] = mask.box
                return <span key={`selfcheck-cover-${index}`} className="pdf-form__mask" aria-hidden="true" style={{ left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale }} />
              })}
              {missingGroupBoxes(active.formNo, page).map((box, index) => {
                const [x0, y0, x1, y1] = box
                return <span key={`missing-choice-${index}`} className="pdf-form__group-missing" aria-hidden="true" style={{ left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale }} />
              })}
              {Object.entries(currentLayout.fields)
                .sort((a, b) => a[1].page - b[1].page || a[1].box[1] - b[1].box[1] || a[1].box[0] - b[1].box[0])
                .map(renderField)}
            </div>
          )}
        </div>
      </div>
    </fieldset>
  ) : null

  return (
    <section className={attempted ? 'pdf-forms pdf-forms--attempted' : 'pdf-forms'}>
      {(localError || error) && <Notice tone="danger" role="alert">{localError || error}</Notice>}
      {!active && !localError && <p role="status"><Spinner /> 서식을 불러오는 중입니다.</p>}
      {active && currentLayout && (
        <div className="pdf-forms__workspace">
          <aside className="pdf-forms__sidebar">
            <div className="pdf-forms__sidebar-head">
              <h2 className="pdf-forms__sidebar-title">서식 목록</h2>
              <span className="pdf-forms__sidebar-count">작성 완료 {completedFormCount} / {availableFormCount}</span>
            </div>
            <nav aria-label="신청 서식 선택">
              <ul className="pdf-forms__nav-list">
                {!generic && (
                  <li>
                    <button type="button" className={`pdf-forms__nav-item${preparing ? ' is-active' : ''}`}
                      aria-current={preparing ? 'true' : undefined} disabled={busy} onClick={selectPreparation}>
                      <span className="pdf-forms__nav-title">{preparationTitle}</span>
                      <span className={`pdf-forms__status pdf-forms__status--${preparationStatus.state}`}>{preparationStatus.label}</span>
                    </button>
                  </li>
                )}
                {formNos.map((formNo) => {
                  const state = itemLabelForStatus(formNo)
                  const selected = !preparing && active.formNo === formNo
                  return (
                    <li key={formNo}>
                      <button
                        type="button"
                        className={`pdf-forms__nav-item${selected ? ' is-active' : ''}`}
                        aria-current={selected ? 'true' : undefined}
                        disabled={busy}
                        onClick={() => selectForm(formNo)}
                      >
                        {layouts[formNo].public_form && <span className="pdf-forms__nav-label">{layouts[formNo].public_form}</span>}
                        <span className="pdf-forms__nav-title">{layouts[formNo].title}</span>
                        <span className={`pdf-forms__status pdf-forms__status--${state.state}`}>{state.label}</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </nav>
          </aside>
          <section className="pdf-forms__panel" ref={panelRef} tabIndex={-1} aria-label={preparing ? preparationTitle : '신청 서식 작성'}>
            <header className="pdf-forms__panel-head">
              <div className="pdf-forms__panel-heading">
                <h2>{preparing ? preparationTitle : formLabel(active.formNo)}{!preparing && active.mode === 'preview' && ' 미리보기'}</h2>
                <div className="pdf-forms__panel-state">
                  <span className="pdf-forms__status">{preparing ? preparationStatus.label : itemLabelForStatus(active.formNo).label}</span>
                  {!readOnly && saveStatus}
                </div>
              </div>
              <div className="pdf-forms__actions">
                {!preparing && !readOnly && active.mode === 'edit' && (
                  <button type="button" className="btn btn--quiet btn--small" disabled={busy || !hasStarted(active.formNo)} onClick={() => setResetTarget(active.formNo)}>다시 작성</button>
                )}
                <ApplicantFormsBulkMenu applicationId={applicationId} refreshKey={downloadVersion} />
                {!readOnly && (preparing || active.mode === 'edit' ? (
                  <>
                    {!preparing && <button type="button" className="btn btn--small" disabled={busy} onClick={() => void startPreview(active.formNo)}>미리보기</button>}
                    <button type="button" className="btn btn--primary btn--small" disabled={busy} onClick={() => void runSavedAction(() => undefined)}>저장</button>
                  </>
                ) : (
                  <button type="button" className="btn btn--primary btn--small" disabled={busy} onClick={() => setActive({ ...active, mode: 'edit' })}>작성으로 돌아가기</button>
                ))}
              </div>
            </header>
            {/* 서식을 전환해도 통장 사본의 전송 확인 상태를 유지한다. */}
            {!generic && (
              <div className="pdf-forms__preparation" hidden={!preparing}>
                <section className="pdf-forms__card" id="workspace-selfcheck">
                  <h3>지원 자격 확인</h3>
                  {selfCheckItems.map((item) => (
                    <div key={item.no} className="pdf-forms__question" role="group" aria-labelledby={`question-${item.no}`}>
                      <p id={`question-${item.no}`}>{splitEmphasis(item.question).map((part, index) => part.strong ? <strong key={index}>{part.text}</strong> : part.text)}</p>
                      <div className="segmented pdf-forms__answers">
                        {(['예', '아니오'] as const).map((answer) => (
                          <label key={answer} className="segmented__option">
                            <input type="radio" disabled={readOnly || busy} name={`job-selfcheck-${item.no}`} checked={answers[item.no] === answer} onChange={() => onAnswers({ ...answers, [item.no]: answer })} />
                            <span>{answers[item.no] === answer && <Icon name="check" size={18} />}{answer}</span>
                          </label>
                        ))}
                      </div>
                      {item.note && <MoreInfo summary="기준 보기"><p>{item.note}</p></MoreInfo>}
                      {/* "아니오"면 이 자리에서 바로 신청할 수 없다는 것과 이유를 알린다. 문구는 사업계획서 기준(form2-model.ts) 그대로다. */}
                      {answers[item.no] === '아니오' && (
                        <Notice tone="danger" role="alert" title="지원 자격이 확인되지 않습니다." className="pdf-forms__ineligible">
                          <p>{item.ineligibleReason}</p>
                          {item.alternative && <p>{item.alternative}</p>}
                          <p>잘못 고르셨다면 "예"를 눌러 주세요.</p>
                        </Notice>
                      )}
                    </div>
                  ))}
                </section>
                <AccountInputs applicationId={applicationId} identity={identity} value={form1} onChange={onForm1} onFlush={onFlush} readOnly={readOnly || saving || continuing} onBusyChange={setAccountBusy} />
              </div>
            )}
            {viewerContent}
            {!generic && !readOnly && (
              <nav className="pdf-forms__form-navigation" aria-label="서식 이동">
                {!preparing && (
                  <button type="button" className="btn btn--small" disabled={busy}
                    onClick={() => previousForm ? selectForm(previousForm) : selectPreparation()}>
                    이전으로
                  </button>
                )}
                {nextForm && (
                  <button type="button" className="btn btn--primary btn--small" disabled={busy}
                    onClick={() => selectForm(nextForm)}>
                    다음으로
                  </button>
                )}
              </nav>
            )}
          </section>
        </div>
      )}

      {checkResult && !checkResult.eligible && checkResult.failed_item && (
        <p className="pdf-forms__error" role="alert">{checkResult.failed_item}번 문항: {checkResult.reason}</p>
      )}
      {attempted && !allReady && <Notice id="workspace-errors" tabIndex={-1} tone="warning" title="남은 항목을 작성해 주세요.">
        <ul>
          {missingPreparation.length > 0 && <li><button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={selectPreparation}>{preparationTitle} · 남은 {missingPreparation.length}개 작성하기</button></li>}
          {formNos.filter((formNo) => missing(formNo).length > 0).map((formNo) => <li key={formNo}><button type="button" className="btn btn--quiet btn--small" disabled={busy} onClick={() => selectForm(formNo, true)}>{formLabel(formNo)} · 남은 {missing(formNo).length}개 작성하기</button></li>)}
        </ul>
      </Notice>}
      {!readOnly && active && (!preparing || allReady) && <div className="flow__actions">
        <button type="button" className="btn btn--primary" disabled={continuing || saving || accountBusy} onClick={submitWorkspace}>
          {continuing && <Spinner />}{continuing ? '저장하는 중' : generic ? '서류 업로드로' : '지원 항목 선택하기'}
        </button>
      </div>}

      {active?.mode === 'edit' && !readOnly && signatureTarget && (
        <FormSignatureDialog
          key={signatureTarget}
          value={signatureValue(signatureTarget)}
          upload={!!uploadModes[signatureTarget]}
          onModeChange={upload => setUploadModes(modes => ({ ...modes, [signatureTarget]: upload }))}
          onChange={value => onForm1({ ...form1, [signatureTarget]: value })}
          onClose={() => setSignatureTarget(null)}
          returnFocus={() => signatureTrigger.current}
        />
      )}
      {resetTarget && <ConfirmDialog title="이 서식을 다시 작성하시겠습니까?" description="선택한 서식의 작성 내용과 서명이 지워집니다. 본인인증 정보는 유지됩니다." confirmLabel="내용 지우고 다시 작성하기" tone="danger" onCancel={() => setResetTarget(null)} onConfirm={() => void resetForm(resetTarget)}><p>{formLabel(resetTarget)}</p></ConfirmDialog>}
    </section>
  )
}
