/**
 * 서식6 심사표 — 담당자 화면 (R8.7).
 *
 * 사업 배점표 순서대로 자동 계산 구간과 저장된 근거를 표시한다.
 * 값은 원본과 대조할 검토 보조 자료이며 사람의 이해도·학습 시간은 측정하지 않았다.
 *
 * 항목을 클릭하면 좌측 원본이 그 근거 위치로 스크롤된다 (R4.3).
 *
 * 배점 출처: `docs/demo-site-dev-plan.md` 2.4절 (시행지침 서식6 원문 대조 확정본).
 * 원본 표 구조를 유지하는 `FormSheet` 계열 컴포넌트를 쓴다.
 */

import { Cell, FormNote, FormSheet, FormTable, LabelCell } from '../../forms/FormSheet.tsx'
import type { ScoreItemRow, ScoreSheetData } from '../../api.ts'

import { SHEET_ROWS, totalPoints } from './score-points.ts'

const COLS = [23, 9, 48, 20]

interface Props {
  sheet: ScoreSheetData
  /** 지금 좌측에서 보고 있는 근거 항목. */
  points?: Record<string, number> | null
  activeKey: string | null
  onSelect: (item: ScoreItemRow) => void
}

export default function ScoreSheet6({ sheet, points, activeKey, onSelect }: Props) {
  const scored = new Map(sheet.items.map((i) => [i.key, i]))
  const unverifiedHistory = Boolean(sheet.income_unverified) || sheet.items.some((item) => item.unverified_ocr_source)

  return (
    <div className="sheet6">
      {sheet.ranking_pending && (
        <p className="ocr-field-caution" role="note">기간 또는 관할 확인이 필요해 잠정 점수를 순위와 커트라인 계산에서 제외했습니다.</p>
      )}
      {unverifiedHistory && (
        <p className="ocr-field-caution" role="note" data-historical-score-caution>
          일부 판독값이 미확인 상태입니다. 점수와 구간을 확정하기 전에 원본을 대조해 주세요.
        </p>
      )}
      <FormSheet
        formNo="서식6"
        title="「전북청년 함께 두배적금」 심사표"
        notices={[
          '○ 거주기간·근로기간은 공고일(‘26. 3. 3.) 기준으로 역산정합니다.',
          points ? '○ 음영은 담당자 정정을 반영한 배점입니다. 아래 자동 산출 근거와 동점자 비교 값은 원래 판독 기준입니다.'
            : unverifiedHistory ? '○ 원본 대조가 필요한 항목은 아직 확정되지 않았습니다.'
            : '○ 음영 처리된 구간이 제출 서류에서 자동 판정된 결과이며, 아래 줄에 산출 근거를 함께 표기합니다.',
        ]}
      >
        <FormTable cols={COLS}>
          <tr>
            <LabelCell>평가항목</LabelCell>
            <LabelCell>배점</LabelCell>
            <LabelCell>평가기준</LabelCell>
            <LabelCell>점수</LabelCell>
          </tr>

          {SHEET_ROWS.map((row) => {
            const item = scored.get(row.key)
            const active = activeKey === row.key
            return (
              <SheetItem
                key={row.key}
                row={row}
                item={item}
                points={points?.[row.key]}
                active={active}
                onSelect={onSelect}
              />
            )
          })}

          <tr className="sheet6__total">
            <LabelCell span={2}>{unverifiedHistory || sheet.ranking_pending ? '합 계 (잠정)' : '합 계'}</LabelCell>
            <Cell center>{sheet.max_total}점 만점</Cell>
            <Cell center>
              <strong>{points ? totalPoints(points) : sheet.total}</strong> 점
            </Cell>
          </tr>
        </FormTable>

        <FormNote>
          ※ 동점자 우선순위 ① 가구소득이 적은 자 ② 도 거주기간이 긴 자 ③ 근로기간이 긴 자 ④ 연령이
          낮은 자
        </FormNote>
        {sheet.income_over_limit && (
          <p className="sheet6__over">
            ⚠ 가구 기준 중위소득 {sheet.income_percent}% — 신청 상한 140%를 초과했습니다. 점수와
            무관하게 소득 기준 미충족 근거를 확인해 주세요.
          </p>
        )}
        {sheet.notes.map((note, i) => (
          <FormNote key={i}>{note}</FormNote>
        ))}
      </FormSheet>
    </div>
  )
}

function SheetItem({
  row,
  item,
  points,
  active,
  onSelect,
}: {
  row: (typeof SHEET_ROWS)[number]
  item: ScoreItemRow | undefined
  points?: number
  active: boolean
  onSelect: (item: ScoreItemRow) => void
}) {
  const changed = points !== undefined && points !== item?.score
  const clickable = Boolean(item?.source_document_id)
  const open = () => {
    if (item && clickable) onSelect(item)
  }

  return (
    <>
      {row.bands.map((band, index) => {
        const selected = changed ? points === band[1] : !item?.unverified_ocr_source && item?.band === band[0]
        return (
          <tr
            key={band[0]}
            className={[
              'sheet6__band',
              selected ? 'sheet6__band--on' : '',
              active ? 'sheet6__band--active' : '',
            ]
              .filter(Boolean)
              .join(' ')}
          >
            {index === 0 && (
              <>
                <LabelCell rowSpan={row.bands.length}>
                  {row.label}
                  {row.key === 'income' && <small className="sheet6__estimate">(데모 추정치)</small>}
                </LabelCell>
                <LabelCell rowSpan={row.bands.length}>{row.max}</LabelCell>
              </>
            )}
            <Cell>{band[0]}</Cell>
            <Cell center>{selected ? <strong>{band[1]}</strong> : band[1]}</Cell>
          </tr>
        )
      })}
      <tr className={active ? 'sheet6__basis sheet6__basis--active' : 'sheet6__basis'}>
        <Cell span={4}>
          {item ? (
            <button
              type="button"
              className="sheet6__basis-btn"
              onClick={open}
              disabled={!clickable}
              title={clickable ? '원본에서 이 근거 위치를 봅니다' : '연결된 원본 서류가 없습니다'}
            >
              <span className="sheet6__basis-text">
                {changed && <strong>담당자 정정 {item.incomplete ? '미산정' : item.score + '점'} → {points}점 · 자동 산출 근거 </strong>}
                {item.incomplete ? '⚠ ' : changed ? '' : '근거 '}
                {item.basis}
              </span>
              <span className="sheet6__basis-meta">
                {item.source_doc ?? '신청서 입력값'}
                {clickable && <span className="sheet6__basis-go">원본 보기 →</span>}
              </span>
            </button>
          ) : (
            <span className="sheet6__basis-text">채점 결과가 없습니다.</span>
          )}
        </Cell>
      </tr>
    </>
  )
}
