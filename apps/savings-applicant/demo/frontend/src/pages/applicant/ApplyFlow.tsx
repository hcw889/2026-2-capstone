/** 두배적금: 본인인증 → 서식 작성 → 서류 업로드 → 확인 및 제출 → 마이페이지. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import {
  ApiError,
  createApplication,
  fetchApplication,
  fetchApplicationConsents,
  fetchIntake,
  fetchPrograms,
  fetchStatus,
  patchApplication,
  postConsents,
  postSelfCheck,
  type ApplicationRow,
  type ConsentPayload,
  type Identity,
  type ResumedApplication,
  type Intake,
  type Program,
  type SubmitResult,
} from '../../api.ts'
import Icon from '../../components/Icon.tsx'
import SaveStatus, { type SavePhase } from '../../components/SaveStatus.tsx'
import useSaveBeforeLeave from '../../hooks/useSaveBeforeLeave.ts'
import { httpStatus, mutationError } from '../../lib/applicant-mutation.ts'
import Notice from '../../components/Notice.tsx'
import PhoneLink from '../../components/PhoneLink.tsx'
import Spinner from '../../components/Spinner.tsx'
import useBeforeUnload from '../../hooks/useBeforeUnload.ts'
import useDelayedFlag from '../../hooks/useDelayedFlag.ts'
import useDocumentTitle from '../../hooks/useDocumentTitle.ts'
import { friendlyError } from '../../lib/error-copy.ts'
import { formatDateTime } from '../../lib/format.ts'
import DocumentUpload from './DocumentUpload.tsx'
import FinalCheck from './FinalCheck.tsx'
import IdentityCheck from './IdentityCheck.tsx'
import MyPage from './MyPage.tsx'
import PdfFormsWorkspace, { ApplicantFormsBulkMenu } from '../../forms/PdfFormsWorkspace.tsx'
import { EMPTY_CONSENT, type ConsentValue } from '../../forms/consent-model.ts'
import { CONSENT_OPTIONS } from '../../forms/consent-model.ts'
import { adminConsentChanged, canSaveConsentsNow, consentPayloads, type ConsentDraft } from '../../forms/consent-payload.ts'
import { savableEmail, withSavableEmail } from '../../forms/email.ts'
import { EMPTY_FORM1, type Form1Value } from '../../forms/form1-model.ts'
import { EMPTY_FORM5, SIGN_MODES, type Form5Value, type SignMode } from '../../forms/form5-model.ts'
import type { SelfCheckAnswers } from '../../forms/form2-model.ts'
import { ACTIVE_APPLICATION_KEY, currentApplicationGeneration, currentParams, goToHome, routeUrl } from '../../navigation-url.ts'
import './apply-flow.css'

type Stage =
  | 'identity'
  | 'forms'
  | 'upload'
  | 'final'
  | 'complete'
  | 'mypage'

function IntakeNotice({ intake }: { intake: Intake }) {
  const open = intake.phase === 'open'
  const title = open ? '접수 중' : intake.phase === 'upcoming' ? '접수 예정' : '접수 마감'
  return <Notice tone={open ? 'info' : 'warning'} role="status" title={title}>
    {intake.starts_at.replace('T', ' ')} ~ {intake.ends_at.replace('T', ' ')} (한국 시간)
    {!open && <p>접수 기간에만 새 신청과 최종 제출이 가능합니다.</p>}
  </Notice>
}

function savedPage(): { appId: number; stage: Stage; previous: Stage } | null {
  const params = currentParams()
  const route = /^\/apply\/([a-z]+)\/?$/.exec(window.location.pathname)
  const stage = route?.[1] as Stage
  const previous = params.get('from') as Stage
  const stages: Stage[] = ['identity', 'forms', 'upload', 'final', 'complete', 'mypage']
  try {
    const savedId = window.sessionStorage.getItem(ACTIVE_APPLICATION_KEY)
    if (!savedId || !/^[1-9]\d*$/.test(savedId)) return null
    const appId = Number(savedId)
    if (!Number.isSafeInteger(appId)) return null
    return { appId, stage: stages.includes(stage) ? stage : 'identity', previous: stages.includes(previous) ? previous : 'identity' }
  } catch {
    return null
  }
}

/** 같은 사람의 신청으로 이은 뒤(묶음 A3) 다시 그린 화면에서 한 번만 보일 안내. 값은 'draft' | 'submitted'뿐이다. */
const RESUMED_NOTICE_KEY = 'applicant.resumedNotice'
const RESUMED_COPY: Record<string, { stage: Stage; text: string }> = {
  draft: { stage: 'forms', text: '작성 중이던 신청을 찾아 이어서 엽니다. 이제 이 기기에서 계속 작성할 수 있습니다.' },
  submitted: { stage: 'mypage', text: '이미 제출한 신청이 있어 마이페이지를 엽니다.' },
}
function readResumedNotice(): { stage: Stage; text: string } | null {
  try { return RESUMED_COPY[window.sessionStorage.getItem(RESUMED_NOTICE_KEY) ?? ''] ?? null } catch { return null }
}

type Step = { key: 'identity' | 'forms' | 'upload' | 'final'; label: string }
type StepperProgress = { completed: number; total: number }
const APPLY_STEPS: Step[] = [
  { key: 'identity', label: '본인인증' },
  { key: 'forms', label: '서식 작성' },
  { key: 'upload', label: '서류 업로드' },
  { key: 'final', label: '확인 및 제출' },
]
const LAST_STEP = APPLY_STEPS.length - 1

/** 단계마다 다른 문서 제목. `{단계명} | 전북청년 함께 두배적금 신청` */
const STAGE_TITLES: Record<Stage, string> = {
  identity: '본인인증',
  forms: '서식 작성',
  upload: '서류 업로드',
  final: '확인 및 제출',
  complete: '접수 완료',
  mypage: '마이페이지',
}
const SERVICE_TITLE = '전북청년 함께 두배적금 신청'

const LOAD_ERROR_COPY = '신청 화면을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'
const SAVE_ERROR_COPY = '작성한 내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.'

type ConsentType = ConsentPayload['consent_type']

/** 신청서의 성명·생년월일을 본인인증 값으로 덮는다 (서버도 같은 규칙으로 잠근다). */
function lockIdentity(form: Form1Value, identity: Identity | null): Form1Value {
  if (!identity) return form
  const [y, m, d] = identity.birth.split('-')
  return { ...form, name: identity.name, birth: { y, m: String(Number(m)), d: String(Number(d)) } }
}

/** 두배적금의 필수 동의 종류. */
function consentTypesOf(): ConsentType[] {
  return ['privacy', 'unique_id', 'third_party', 'admin_info']
}

// StrictMode effect replay and a history remount share the same pending POST.
let pendingDraft: { generation: number; request: ReturnType<typeof createApplication> } | null = null
function createSavingsDraft() {
  const generation = currentApplicationGeneration()
  if (!pendingDraft || pendingDraft.generation !== generation) {
    let previousId: string | null = null
    try { previousId = window.sessionStorage.getItem(ACTIVE_APPLICATION_KEY) } catch { /* Continue in memory. */ }
    const request = createApplication('double_savings').then((application) => {
      try {
        // An old POST must not replace an explicit new start or a newer tab selection.
        if (currentApplicationGeneration() === generation && window.sessionStorage.getItem(ACTIVE_APPLICATION_KEY) === previousId) {
          window.sessionStorage.setItem(ACTIVE_APPLICATION_KEY, String(application.id))
        }
      } catch { /* Continue in memory. */ }
      return application
    }).finally(() => {
      if (pendingDraft?.request === request) pendingDraft = null
    })
    pendingDraft = { generation, request }
  }
  return pendingDraft.request
}

export default function ApplyFlow({ headerHost, footerHost, onProgressChange, onRestart, onReopen }: {
  headerHost: HTMLElement | null
  /** 바닥글의 문의처 자리. App이 DOM 자리만 갖고, 내용은 ApplyFlow가 포털로 그린다. */
  footerHost?: HTMLElement | null
  /** 본인인증을 마쳤고 아직 제출하지 않은 신청이 있는지를 App에 알린다. */
  onProgressChange?: (hasProgress: boolean) => void
  /** 새 신청으로 처음부터(머리줄 '처음으로'와 같다). 다른 기기가 이 신청을 이어 쓸 때 다시 본인 확인하는 데 쓴다. */
  onRestart?: () => void
  /** 진행 신청 번호와 주소를 바꾼 뒤 이 화면을 처음부터 다시 그린다(같은 사람의 신청으로 이을 때). */
  onReopen?: () => void
}) {
  const [initialPage] = useState(savedPage)
  // 같은 사람의 신청으로 이은 직후에만 한 번 보인다. 다시 그린 첫 화면에서만 읽고 바로 지운다.
  const [resumedNotice, setResumedNotice] = useState(readResumedNotice)
  useEffect(() => {
    try { window.sessionStorage.removeItem(RESUMED_NOTICE_KEY) } catch { /* 안내만 한 번 더 보일 수 있다. */ }
  }, [])
  // 다른 기기에서 같은 사람이 본인인증해 이 기기의 소유자 쿠키가 바뀌면 쓰기가 403이다.
  const [ownershipLost, setOwnershipLost] = useState(false)
  const initialUrlWrite = useRef(true)
  const [restoring, setRestoring] = useState(true)
  const initialization = useRef<Promise<void> | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [program, setProgram] = useState<Program | null>(null)
  const [intake, setIntake] = useState<Intake | null>(null)
  const [intakeFailed, setIntakeFailed] = useState(false)
  const [appId, setAppId] = useState<number | null>(null)
  const [appNo, setAppNo] = useState('')
  const [stage, setStage] = useState<Stage>('identity')
  const [stageBeforeMypage, setStageBeforeMypage] = useState<Stage>('identity')
  const [error, setError] = useState('')
  const [identity, setIdentity] = useState<Identity | null>(null)

  const [answers, setAnswers] = useState<SelfCheckAnswers>({})

  const [form1, setForm1] = useState<Form1Value>(EMPTY_FORM1)

  const [consent, setConsent] = useState<ConsentValue>(EMPTY_CONSENT)
  const [form5, setForm5] = useState<Form5Value>(EMPTY_FORM5)
  const [signMode, setSignMode] = useState<SignMode>('화면에 서명')
  const [paperForms, setPaperForms] = useState<Record<string, boolean>>({})

  const [submitted, setSubmitted] = useState<SubmitResult | null>(null)
  // 신청자가 취소한 신청(12-17). 마이페이지만 열고, 작성 단계·단계 표시·접수 안내는 보이지 않는다.
  const [cancelled, setCancelled] = useState(false)
  const [workspaceBusy, setWorkspaceBusy] = useState(false)
  const [formContinuing, setFormContinuing] = useState(false)
  const [formError, setFormError] = useState('')
  const [formProgress, setFormProgress] = useState<StepperProgress>({ completed: 0, total: 0 })
  const [uploadBusy, setUploadBusy] = useState(false)
  const [finalBusy, setFinalBusy] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<StepperProgress>({ completed: 0, total: 0 })
  const saveQueue = useRef<Promise<void>>(Promise.resolve())
  // 부분 저장에 실을 수 있는 마지막 이메일. 주소를 다 치기 전에는 이 값을 보낸다(withSavableEmail).
  const savableEmailRef = useRef('')
  // 아직 끝나지 않은 저장 요청 수. 남아 있는 동안 탭을 떠나려 하면 이탈 확인을 띄운다.
  const pendingSaves = useRef(0)
  const [saving, setSaving] = useState(false)
  const [savePhase, setSavePhase] = useState<SavePhase>('idle')
  const [consentDirty, setConsentDirty] = useState(false)
  const [savedAt, setSavedAt] = useState<Date | null>(null)
  const consentGeneration = useRef(0)
  const saveFailed = useRef(false)
  const flushPending = useRef<Promise<void> | null>(null)
  const [flushing, setFlushing] = useState(false)
  const navigation = useSaveBeforeLeave(!submitted && (stage === 'forms' || savePhase === 'failed'), () => flushForms(), uploadBusy || formContinuing || workspaceBusy)
  const body = useRef<HTMLDivElement>(null)
  const focusedStage = useRef<Stage | null>(null)
  const showLoading = useDelayedFlag(restoring && !error)

  useEffect(() => {
    let active = true
    const initialize = async () => {
      const programs = await fetchPrograms()
      const picked = programs.find((item) => item.code === 'double_savings')
      if (!picked) throw new Error('두배적금 신청 설정을 불러올 수 없습니다.')
      let application: ApplicationRow | null = null
      const pageToRestore = savedPage() ?? initialPage
      if (pageToRestore) {
        try {
          const saved = await fetchApplication(pageToRestore.appId)
          if (saved.program_code === picked.code) application = saved
        } catch (error) {
          // Only missing/inaccessible drafts are discarded; transient errors are retryable.
          if (!(error instanceof ApiError) || ![403, 404].includes(error.status)) throw error
        }
      }
      const restored = application !== null && application.id === initialPage?.appId
      if (!active) return
      setIntake(picked.intake ?? null)
      setIntakeFailed(false)
      if (!application) {
        setProgram(picked)
        return
      }
      const [consents, status] = await Promise.all([
        fetchApplicationConsents(application.id), fetchStatus(application.id),
      ])
      if (!active) return
      setProgram(picked)
      setAppId(application.id)
      setAppNo(application.application_no)
      const savedIdentity = application.identity_json
      setIdentity(savedIdentity?.name && savedIdentity.birth ? savedIdentity as Identity : null)
      const restoredForm1 = { ...EMPTY_FORM1, ...application.form1_json } as Form1Value
      setForm1(restoredForm1)
      savableEmailRef.current = savableEmail(restoredForm1.email, '')
      setAnswers(application.self_check_json as SelfCheckAnswers)
      setForm5({ ...EMPTY_FORM5, ...application.form5_json } as Form5Value)
      setSignMode(application.form5_json.signatureScanUploaded ? SIGN_MODES[1] : SIGN_MODES[0])
      const consentValue = (type: string) => {
        const item = consents.find((row) => row.consent_type === type)
        return item ? CONSENT_OPTIONS[item.agreed ? 0 : 1] : ''
      }
      setConsent({ privacy: consentValue('privacy'), uniqueId: consentValue('unique_id'), thirdParty: consentValue('third_party') })
      const wasCancelled = status.status === 'cancelled'
      setCancelled(wasCancelled)
      if (status.status !== 'draft' && !wasCancelled) {
        setSubmitted({
          application_no: status.application_no, submitted_at: status.submitted_at,
          status: status.status, message: '신청이 완료되었습니다.', next_steps: [],
          supplement: status.supplement,
          notice: status.result_notice,
        })
      }
      const restoredStage = restored && initialPage ? initialPage.stage : 'identity'
      setStage(wasCancelled ? 'mypage' : restoredStage === 'complete' && status.status === 'draft' ? 'final' : restoredStage)
      const restoredPrevious = restored && initialPage ? initialPage.previous : 'identity'
      setStageBeforeMypage(wasCancelled ? 'identity'
        : restoredPrevious === 'complete' && status.status === 'draft' ? 'final' : restoredPrevious)
    }
    // Defer the work so StrictMode's first cleanup happens before initialization.
    initialization.current ??= Promise.resolve().then(initialize)
    initialization.current.then(() => {
      if (active) setRestoring(false)
    }).catch((e: unknown) => {
      if (!active) return
      setError(friendlyError(e, LOAD_ERROR_COPY))
      setRestoring(false)
    })
    return () => { active = false; initialization.current = null }
  }, [initialPage, attempt])

  useEffect(() => {
    if (!intake || restoring || submitted || cancelled || error) return
    let active = true
    let pending = false
    const refresh = async () => {
      if (pending) return
      pending = true
      window.clearTimeout(timer)
      try {
        const latest = await fetchIntake()
        if (!active) return
        setIntakeFailed(false)
        setIntake(latest)
      } catch {
        if (active) { setIntakeFailed(true); timer = window.setTimeout(refresh, 10000) }
      } finally { pending = false }
    }
    let timer = window.setTimeout(refresh, intake.refresh_ms)
    window.addEventListener('focus', refresh)
    return () => { active = false; window.clearTimeout(timer); window.removeEventListener('focus', refresh) }
  }, [intake, appId, restoring, submitted, cancelled, error])

  useEffect(() => {
    if (stage !== 'complete' || !appId) return
    let active = true
    const refresh = async () => {
      try {
        const latest = await fetchStatus(appId)
        if (active) setSubmitted(previous => previous && { ...previous, supplement: latest.supplement })
      } catch { /* 마이페이지를 열 때 최신 상태를 다시 조회한다. */ }
    }
    void refresh()
    const timer = window.setInterval(refresh, 15000)
    window.addEventListener('focus', refresh)
    return () => {
      active = false
      window.clearInterval(timer)
      window.removeEventListener('focus', refresh)
    }
  }, [appId, stage])

  useEffect(() => {
    if (restoring || appId === null) return
    try { window.sessionStorage.setItem(ACTIVE_APPLICATION_KEY, String(appId)) } catch { /* Continue in memory. */ }
    routeUrl(`/apply/${stage}`, stage === 'mypage' ? { from: stageBeforeMypage } : {}, initialUrlWrite.current)
    initialUrlWrite.current = false
  }, [appId, stage, stageBeforeMypage, restoring])

  const reportFormProgress = useCallback((completed: number, total: number) => {
    setFormProgress({ completed, total })
  }, [])
  const reportUploadBusy = useCallback((busy: boolean) => setUploadBusy(busy), [])
  const reportUploadProgress = useCallback((completed: number, total: number) => {
    setUploadProgress({ completed, total })
  }, [])

  const hasProgress = identity !== null && submitted === null && !cancelled
  useEffect(() => {
    onProgressChange?.(hasProgress)
  }, [hasProgress, onProgressChange])
  useBeforeUnload(hasProgress || saving || formContinuing)
  useDocumentTitle(restoring || program === null || error ? '' : `${STAGE_TITLES[stage]} | ${SERVICE_TITLE}`)

  // 단계가 바뀌면 맨 위로 올리고 새 단계의 제목으로 포커스를 옮긴다. 처음 화면을 열 때는 옮기지 않는다.
  useEffect(() => {
    if (restoring || program === null || error) return undefined
    if (focusedStage.current === null || focusedStage.current === stage) {
      focusedStage.current = stage
      return undefined
    }
    focusedStage.current = stage
    window.scrollTo({ top: 0 })
    const root = body.current
    if (!root) return undefined
    const findHeading = () => root.querySelector<HTMLElement>(stage === 'forms' ? '#pdf-form-panel-title' : 'h2')
    const focusHeading = (heading: HTMLElement) => {
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      heading.focus({ preventScroll: true })
    }
    const ready = findHeading()
    if (ready) {
      focusHeading(ready)
      return undefined
    }
    // 내용을 불러온 뒤에 제목이 나타나는 단계는 잠시 기다린다. 그 사이 본문 안의 다른 곳을 쓰고 있으면 옮기지 않는다.
    const observer = new MutationObserver(() => {
      const heading = findHeading()
      if (!heading) return
      observer.disconnect()
      const focused = document.activeElement
      if (!focused || focused === document.body || !root.contains(focused)) focusHeading(heading)
    })
    observer.observe(root, { childList: true, subtree: true })
    const giveUp = window.setTimeout(() => observer.disconnect(), 5000)
    return () => {
      observer.disconnect()
      window.clearTimeout(giveUp)
    }
  }, [stage, restoring, program, error])

  const reportSaveError = (e: unknown) => {
    if (httpStatus(e) === 403) { setOwnershipLost(true); return }
    setFormError(mutationError(e, SAVE_ERROR_COPY))
  }
  /** 같은 사람의 신청으로 잇는다: 진행 번호와 주소를 그 신청으로 바꾸고 화면을 처음부터 다시 그린다(서버 값으로 복원). */
  const reopen = (resumed: ResumedApplication) => {
    const draftResumed = resumed.status === 'draft'
    try {
      window.sessionStorage.setItem(ACTIVE_APPLICATION_KEY, String(resumed.id))
      window.sessionStorage.setItem(RESUMED_NOTICE_KEY, draftResumed ? 'draft' : 'submitted')
    } catch { /* 저장소를 못 쓰면 다시 그린 화면이 이 신청을 찾지 못한다. 아래에서 새로 읽는다. */ }
    routeUrl(draftResumed ? '/apply/forms' : '/apply/mypage', draftResumed ? {} : { from: 'identity' }, true)
    if (onReopen) onReopen()
    else window.location.reload()
  }
  const restartIdentity = () => {
    if (onRestart) onRestart()
    else { goToHome(); window.location.reload() }
  }
  /** 저장 요청을 한 줄로 세워 앞 요청이 끝난 뒤에 보낸다(같은 신청의 쓰기가 겹치지 않게). */
  const enqueue = (write: () => Promise<unknown>): Promise<void> => {
    // 부분 저장의 성공은 앞선 실패를 해제하지 않는다. 전체 flush에서 확인한다.
    const next = saveQueue.current.catch(() => undefined).then(write).then(() => undefined)
    saveQueue.current = next.catch(() => undefined)
    pendingSaves.current += 1
    setSaving(true)
    setSavePhase('saving')
    void next.catch(() => { saveFailed.current = true; setSavePhase('failed') })
    void saveQueue.current.then(() => {
      pendingSaves.current -= 1
      if (pendingSaves.current === 0) {
        setSaving(false)
        setSavePhase(saveFailed.current ? 'failed' : 'saved')
        if (!saveFailed.current) setSavedAt(new Date())
      }
    })
    return next
  }
  const save = (body: { form1?: unknown; self_check?: unknown; form5?: unknown }, targetId = appId): Promise<void> => {
    if (targetId === null) return Promise.resolve()
    return enqueue(() => patchApplication(targetId, body))
  }
  /**
   * 동의·서명을 고르는 즉시 저장한다(2026-12-16, A2). 서버는 동의를 통째로 다시 쓰므로 지금 고른 전체를 보낸다.
   * 가장 최근 변경의 저장이 끝났을 때만 '저장하지 않은 변경'을 지운다.
   */
  const saveConsents = (draft: Omit<ConsentDraft, 'paperAdmin'>) => {
    setConsentDirty(true)
    // 앞서 줄 선 저장이 끝나도 이 변경을 저장한 것으로 치지 않게 먼저 세대를 올린다.
    const generation = ++consentGeneration.current
    const full = { ...draft, paperAdmin: !!paperForms['서식5'] }
    if (appId === null || submitted || !canSaveConsentsNow(full)) return
    const targetId = appId
    void enqueue(() => postConsents(targetId, consentPayloads(full)))
      .then(() => { if (consentGeneration.current === generation) setConsentDirty(false) })
      .catch(reportSaveError)
  }

  const continueFromForms = async () => {
    if (appId === null || program === null || formContinuing) return
    setFormContinuing(true)
    setFormError('')
    try {
      await flushForms()
      const payload = Object.fromEntries(Object.entries(answers).filter(([, v]) => v)) as Record<string, string>
      const result = await postSelfCheck(appId, payload)
      if (!result.completed) {
        setFormError('자가진단의 모든 문항에 답해 주세요.')
        return
      }
      if (!consentReady) {
        setFormError('필수 동의와 서명을 모두 마쳐 주세요.')
        return
      }
      setStage('upload')
    } catch (e: unknown) {
      reportSaveError(e)
    } finally {
      setFormContinuing(false)
    }
  }

  /** 제출 준비의 수정 링크는 이미 도달한 단계로만 돌아가게 한다. */
  const jumpTo = (next: Stage) => {
    if (next === stage) return
    if (next === 'identity' && identity !== null) return
    setStage(next)
    window.scrollTo({ top: 0 })
  }

  if (error) {
    return (
      <div className="flow flow--message">
        <Notice tone="danger" role="alert" title="신청 화면을 열지 못했습니다">{error}</Notice>
        <button type="button" className="btn btn--primary" onClick={() => { setError(''); setRestoring(true); setAttempt((value) => value + 1) }}>
          <Icon name="refresh" />
          다시 시도
        </button>
      </div>
    )
  }
  if (restoring || program === null) {
    // 뒤로·앞으로 가기처럼 금방 끝나는 준비에는 글자를 깜빡이지 않는다.
    return (
      <div className="flow flow--message" aria-busy="true">
        {showLoading && <Spinner label="신청 화면을 준비하고 있습니다." />}
      </div>
    )
  }

  if (appId === null && intake && intake.phase !== 'open') {
    return <div className="flow flow--message">
      <h1>{program.name} 신청</h1>
      <IntakeNotice intake={intake} />
      {intakeFailed && <Notice tone="warning">현재 접수 상태를 다시 확인하고 있습니다.</Notice>}
      <button type="button" className="btn" onClick={() => { setRestoring(true); setAttempt(n => n + 1) }}>
        <Icon name="refresh" />접수 상태 다시 확인
      </button>
      {program.call_center && <PhoneLink number={program.call_center} />}
    </div>
  }

  const consentTypes = consentTypesOf()
  const needsAdminConsent = consentTypes.includes('admin_info')
  const needsUniqueId = consentTypes.includes('unique_id')

  const consentReady =
    consent.privacy === '동의함' &&
    (!needsUniqueId || consent.uniqueId === '동의함') &&
    consent.thirdParty === '동의함' &&
    (!needsAdminConsent || paperForms['서식5'] ||
      (form5.agree === '동의함' &&
        (signMode === '화면에 서명' ? !!form5.signature : form5.signatureScanUploaded)))

  const submittedDone = submitted !== null
  const uploadComplete = uploadProgress.total > 0 && uploadProgress.completed >= uploadProgress.total
  const viewedStage = stage === 'mypage' && !submittedDone ? stageBeforeMypage : stage
  // 제출을 마친 뒤에는 어느 화면을 보고 있든 마지막 단계(접수 완료)만 현재로 알린다.
  const currentIndex = submittedDone ? LAST_STEP
    : viewedStage === 'identity' ? 0
      : viewedStage === 'forms' ? 1
        : viewedStage === 'upload' ? 2
          : LAST_STEP

  // 주소를 직접 쳐서 본인인증 없이 뒤 단계에 온 경우, 1단계를 완료로 그리지 않는다.
  const identityMissing = identity === null && !submittedDone && currentIndex > 0

  const openMyPage = async () => {
    if (formContinuing || uploadBusy || workspaceBusy || finalBusy) return
    if (stage === 'forms') {
      setFormContinuing(true)
      setFormError('')
      try { await flushForms() } catch (e: unknown) {
        reportSaveError(e)
        return
      } finally { setFormContinuing(false) }
    }
    if (stage !== 'mypage') setStageBeforeMypage(stage)
    setStage('mypage')
    window.scrollTo({ top: 0 })
  }

  /** 단계 표시의 상태 글자와 진행 수치. 완료·현재만 글자로 알리고, 아직 오지 않은 단계는 번호만 둔다. */
  const stepStatus = (index: number): { state: string; count: string } => {
    if (submittedDone) return { state: index === LAST_STEP ? '접수 완료' : '완료', count: '' }
    if (index === 0 && identityMissing) return { state: '미완료', count: '' }
    const progress = index === 1 ? formProgress : index === 2 ? uploadProgress : null
    const count = progress && progress.total > 0
      ? `${index === 1 ? '서식' : '서류'} ${progress.completed} / ${progress.total}`
      : ''
    if (index < currentIndex) return { state: '완료', count: '' }
    if (index > currentIndex) return { state: index === 2 && uploadComplete ? '완료' : '', count }
    return { state: '현재', count }
  }

  /** 단계 표시에서 갈 수 있는 곳: 이미 거친 단계, 다녀간 서류 업로드, 서류를 다 올린 뒤의 확인 및 제출. */
  const stepReachable = (index: number) => !submittedDone && stage !== 'mypage' && index !== 0 && index !== currentIndex &&
    (index < currentIndex || (index === 2 && uploadProgress.total > 0) || (index === LAST_STEP && uploadComplete))

  const stepperNavigate = async (index: number) => {
    if (!stepReachable(index) || formContinuing || uploadBusy || workspaceBusy || finalBusy) return
    if (stage === 'forms') {
      setFormContinuing(true)
      setFormError('')
      try { await flushForms() } catch (e: unknown) {
        reportSaveError(e)
        return
      } finally { setFormContinuing(false) }
    }
    setStage(index === 1 ? 'forms' : index === 2 ? 'upload' : 'final')
    window.scrollTo({ top: 0 })
  }

  /** 신청서 저장. 본인인증을 마쳤으면 성명·생년월일은 인증 값으로 고정된다. */
  const onForm1 = (next: Form1Value) => {
    const locked = lockIdentity(next, identity)
    setForm1(locked)
    void save({ form1: withSavableEmail(locked, savableEmailRef) }).catch(reportSaveError)
  }

  const persistForms = async () => {
    if (appId === null) return
    await saveQueue.current
    await patchApplication(appId, { form1, self_check: answers, form5 })
    // 이 전체 저장이 지금 값을 모두 쓰므로, 앞서 줄 선 즉시 저장이 늦게 끝나도 '저장하지 않은 변경'을 되살리지 않게 세대를 올린다.
    consentGeneration.current += 1
    await postConsents(appId, consentPayloads({ consent, form5, signMode, paperAdmin: !!paperForms['서식5'] }))
    saveFailed.current = false
    setConsentDirty(false)
    setSavePhase('saved')
    setSavedAt(new Date())
    setFormError('')
  }

  function flushForms(): Promise<void> {
    if (flushPending.current) return flushPending.current
    setFlushing(true); setSavePhase('saving')
    const operation = persistForms().catch((problem: unknown) => {
      saveFailed.current = true; setSavePhase('failed'); reportSaveError(problem); throw problem
    }).finally(() => { flushPending.current = null; setFlushing(false) })
    flushPending.current = operation
    return operation
  }

  const leaveMyPage = () => setStage(stageBeforeMypage === 'complete' && !submittedDone ? 'final' : stageBeforeMypage)

  return (
    <div className={`flow${stage === 'upload' ? ' flow--fluid' : stage === 'forms' ? ' flow--forms' : ''}`}>
      {headerHost && appId !== null && createPortal(
        <div className="shell__application-controls">
          <span className="shell__application-number">신청번호 <strong>{appNo || '발급 중…'}</strong></span>
          <button type="button" className="btn btn--small shell__mypage" onClick={() => void openMyPage()} disabled={stage === 'mypage' || formContinuing || uploadBusy || finalBusy}>마이페이지</button>
        </div>, headerHost,
      )}
      {footerHost && program.call_center && createPortal(
        <>
          <Icon name="phone" size={18} />
          <span>문의</span>
          <PhoneLink number={program.call_center} />
        </>, footerHost,
      )}

      <div className="flow__head">
        {/* 화면에는 보이지 않는 제목. 화면 읽기 프로그램이 페이지 이름으로 읽는다. */}
        <h1 className="sr-only">{program.name} 신청</h1>
        {!cancelled && <ol className="flow__stages" aria-label="신청 단계">
          {APPLY_STEPS.map(({ key, label }, i) => {
            const complete = submittedDone || (i < currentIndex && !(i === 0 && identityMissing)) || (i === 2 && uploadComplete)
            const current = i === currentIndex
            // 제출을 마친 뒤의 마지막 단계는 현재이면서 완료다. 그 밖에는 현재 표시가 완료 표시보다 앞선다.
            const marker = submittedDone || (complete && !current) ? 'complete' : current ? 'current' : 'waiting'
            const reachable = stepReachable(i)
            const blocked = formContinuing || uploadBusy || finalBusy
            const { state, count } = stepStatus(i)
            const content = (
              <>
                <span className={`step-marker step-marker--${marker}`} aria-hidden="true">
                  {marker === 'complete' ? <Icon name="check" size={18} /> : marker === 'waiting' ? i + 1 : null}
                </span>
                <span className="flow__stage-copy">
                  <span className="flow__stage-caption">
                    <span>{i + 1}단계</span>
                    {state && <span className="flow__stage-status">{state}</span>}
                    {count && <span className="flow__stage-count">{count}</span>}
                  </span>
                  <span className="flow__stage-label">{label}</span>
                </span>
              </>
            )
            return (
              <li key={key} className={`is-${marker}`}>
                {reachable ? (
                  <button
                    type="button"
                    className="flow__stage"
                    aria-disabled={blocked}
                    onClick={() => void stepperNavigate(i)}
                  >
                    {content}
                  </button>
                ) : (
                  <span className="flow__stage" aria-current={current ? 'step' : undefined}>
                    {content}
                  </span>
                )}
              </li>
            )
          })}
        </ol>}
      </div>

      {!submittedDone && !cancelled && intake?.enabled && <IntakeNotice intake={intake} />}
      {!submittedDone && !cancelled && intakeFailed && <Notice tone="warning">현재 접수 상태를 다시 확인하고 있습니다.</Notice>}
      {stage !== 'forms' && navigation.error && <Notice tone="danger" role="alert">{navigation.error}</Notice>}
      {resumedNotice && stage === resumedNotice.stage && (
        <Notice tone="info" role="status">
          <p>{resumedNotice.text}</p>
          <button type="button" className="btn btn--small btn--quiet" onClick={() => setResumedNotice(null)}>안내 닫기</button>
        </Notice>
      )}
      {ownershipLost && (
        <Notice tone="warning" role="alert" title="다른 기기에서 이 신청을 이어 쓰고 있습니다.">
          <p>이 기기에서 입력한 내용은 저장되지 않았습니다. 다시 본인 확인하면 이 기기에서 이어 쓸 수 있습니다.</p>
          <button type="button" className="btn btn--small" onClick={restartIdentity}>다시 본인 확인</button>
        </Notice>
      )}
      <div className="flow__body" ref={body}>
        {/* ── 본인인증 (데모) ── */}
        {stage === 'identity' && (
          <IdentityCheck
            ensureApplication={async () => {
              if (appId !== null) return appId
              // 새 탭 방문이나 조회만으로는 초안을 만들지 않는다.
              try {
                const draft = await createSavingsDraft()
                setAppId(draft.id)
                setAppNo(draft.application_no)
                return draft.id
              } catch (problem) {
                if (problem instanceof ApiError && problem.status === 409) setIntake(await fetchIntake())
                throw problem
              }
            }}
            identity={identity}
            onVerified={(verified, mobile, verifiedId, resumed) => {
              if (resumed) { reopen(resumed); return }
              setIdentity(verified)
              const locked = lockIdentity({ ...form1, mobile }, verified)
              setForm1(locked)
              void save({ form1: withSavableEmail(locked, savableEmailRef) }, verifiedId).catch(reportSaveError)
              setStage('forms')
              window.scrollTo({ top: 0 })
            }}
            onNext={() => setStage('forms')}
          />
        )}

        {/* ── 서식 작성 ── */}
        {stage === 'forms' && appId !== null && (
          <PdfFormsWorkspace
            key={`${appId}:${program.code}:${!!submitted}`}
            applicationId={appId}
            program={program}
            identity={identity}
            form1={form1}
            answers={answers}
            consent={consent}
            form5={form5}
            signMode={signMode}
            onForm1={onForm1}
            onAnswers={(next) => { setAnswers(next); void save({ self_check: next }).catch(reportSaveError) }}
            onConsent={(next) => { setConsent(next); saveConsents({ consent: next, form5, signMode }) }}
            onForm5={(next) => {
              const changed = adminConsentChanged(form5, next)
              setForm5(next)
              void save({ form5: next }).catch(reportSaveError)
              if (changed) saveConsents({ consent, form5: next, signMode })
            }}
            onSignMode={(next) => { setSignMode(next); saveConsents({ consent, form5, signMode: next }) }}
            onBusyChange={setWorkspaceBusy}
            onFlush={flushForms}
            onPaperFormsChange={setPaperForms}
            onContinue={() => void continueFromForms()}
            continuing={formContinuing || flushing || navigation.pending}
            error={navigation.error || formError}
            saveStatus={<SaveStatus phase={flushing || navigation.pending ? 'saving' : savePhase} dirty={consentDirty} savedAt={savedAt} />}
            consentDirty={consentDirty}
            readOnly={!!submitted}
            onProgress={reportFormProgress}
          />
        )}

        {/* ── 서류 업로드 ── */}
        {stage === 'upload' && appId !== null && (
          <>
            {identity === null && (
              <Notice tone="warning" title="본인인증 전입니다." className="flow__notice">
                <p>지금 올리는 서류는 본인 명의인지 대조하지 않습니다.</p>
                <button type="button" className="btn btn--small" onClick={() => jumpTo('identity')}>
                  본인인증 하러 가기
                </button>
              </Notice>
            )}
            <DocumentUpload
              applicationId={appId}
              callCenter={program.call_center}
              onProgress={reportUploadProgress}
              onBusyChange={reportUploadBusy}
              onForms={() => jumpTo('forms')}
              onNext={() => jumpTo('final')}
            />
          </>
        )}

        {/* ── 확인 및 제출 ── */}
        {stage === 'final' && appId !== null && (
          <FinalCheck
            applicationId={appId}
            intakeOpen={!intakeFailed && (!intake || intake.phase === 'open')}
            onBack={() => jumpTo('upload')}
            onForms={() => jumpTo('forms')}
            onBusyChange={setFinalBusy}
            onBeforeSubmit={async () => { await saveQueue.current }}
            onSubmitted={(result) => {
              setSubmitted(result)
              setStage('complete')
              window.scrollTo({ top: 0 })
            }}
          />
        )}

        {/* ── 접수 완료 (접수증) ── */}
        {stage === 'complete' && submitted && appId !== null && (
          <section className="card receipt" aria-labelledby="receipt-title">
            <div className="receipt__head">
              <Icon name="checkCircle" size={40} className="receipt__mark" />
              <div>
                <h2 id="receipt-title" tabIndex={-1}>신청이 접수되었습니다</h2>
                <p>아래 접수 내용을 확인해 주세요.</p>
              </div>
            </div>

            <div className="receipt__body">
              <dl className="fact-list receipt__facts">
                <div>
                  <dt>신청번호</dt>
                  <dd className="receipt__number">{submitted.application_no}</dd>
                </div>
                {submitted.submitted_at && (
                  <div>
                    <dt>접수 일시</dt>
                    <dd>{formatDateTime(submitted.submitted_at)}</dd>
                  </div>
                )}
                <div>
                  <dt>사업명</dt>
                  <dd>{program.name}</dd>
                </div>
                {program.call_center && (
                  <div>
                    <dt>문의</dt>
                    <dd><PhoneLink number={program.call_center} /></dd>
                  </div>
                )}
              </dl>

              <div className="receipt__next">
                {submitted.next_steps.length > 0 && (
                  <>
                    <h3>다음 절차</h3>
                    <ol>
                      {submitted.next_steps.map((step) => <li key={step}>{step}</li>)}
                    </ol>
                  </>
                )}
                <p>진행 상황은 마이페이지에서 확인할 수 있습니다.</p>
              </div>

              {submitted.supplement?.state === 'open' && <Notice tone="warning" title="보완 요청이 있습니다">
                {formatDateTime(submitted.supplement.deadline)}까지 마이페이지에서 요청받은 서류를 제출해 주세요.
              </Notice>}
              {submitted.notice && <Notice tone="neutral">{submitted.notice}</Notice>}

              <div className="receipt__actions">
                <button type="button" className="btn btn--primary" onClick={() => void openMyPage()}>
                  {submitted.supplement?.state === 'open' ? '마이페이지에서 보완 서류 제출하기' : '마이페이지에서 진행 상황 보기'}
                </button>
                <ApplicantFormsBulkMenu applicationId={appId} refreshKey={1} />
                <button type="button" className="btn btn--quiet" onClick={() => window.print()}>
                  <Icon name="printer" />
                  접수 내용 인쇄
                </button>
              </div>
            </div>
          </section>
        )}

        {stage === 'mypage' && appId !== null && (
          <>
            {!cancelled && (
              <div className="flow__back">
                <button type="button" className="btn btn--small" onClick={leaveMyPage}>
                  <Icon name="chevronLeft" size={18} />
                  신청 화면으로 돌아가기
                </button>
              </div>
            )}
            <MyPage applicationId={appId} onRestart={restartIdentity} onCancelled={() => setCancelled(true)} />
          </>
        )}
      </div>
    </div>
  )
}
