import type { ScorePoints } from '../../api.ts'

/** 원본 배점표. 문구와 순서를 시행지침 서식6 그대로 유지한다. */
export const SHEET_ROWS: { key: string; label: string; max: number; bands: [string, number][] }[] = [
  {
    key: 'income',
    label: '1. 중위소득(가구소득)',
    max: 40,
    bands: [
      ['130% 이상', 28],
      ['120% 이상 ~ 130% 미만', 31],
      ['110% 이상 ~ 120% 미만', 34],
      ['100% 이상 ~ 110% 미만', 37],
      ['100% 미만', 40],
    ],
  },
  {
    key: 'residence',
    label: '2. 도 거주기간',
    max: 25,
    bands: [
      ['1년 미만', 15],
      ['1년 이상 ~ 2년 미만', 17],
      ['2년 이상 ~ 3년 미만', 19],
      ['3년 이상 ~ 4년 미만', 21],
      ['4년 이상 ~ 5년 미만', 23],
      ['5년 이상', 25],
    ],
  },
  {
    key: 'work',
    label: '3. 근로기간(현 직장)',
    max: 25,
    bands: [
      ['1년 미만', 16],
      ['1년 이상 ~ 2년 미만', 19],
      ['2년 이상 ~ 3년 미만', 22],
      ['3년 이상', 25],
    ],
  },
  {
    key: 'age',
    label: '4. 신청자 연령',
    max: 10,
    bands: [
      ['35세 이상', 7],
      ['30~34세', 8],
      ['25~29세', 9],
      ['24세 이하', 10],
    ],
  },
]

export const totalPoints = (points: ScorePoints) => Object.values(points).reduce((a, b) => a + b, 0)
export const samePoints = (a: ScorePoints, b: ScorePoints) => SHEET_ROWS.every(({ key }) => a[key] === b[key])
