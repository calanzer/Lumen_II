import type { PracticeSettings, ServiceType } from '@/lib/types'

/** The practice settings that are numbers, with the limits the server enforces. */
export const THRESHOLDS = {
  pace_green_percent: { label: 'Green when pace is at least', unit: '%', min: 0, max: 100, whole: false },
  pace_yellow_percent: { label: 'Yellow when pace is at least', unit: '% (lower is red)', min: 0, max: 100, whole: false },
  not_seen_days: { label: 'Flag a client as not seen after', unit: 'days without a BCBA session', min: 1, max: 365, whole: true },
  reassessment_lead_days: { label: 'Reassessment due', unit: 'days before an authorization ends', min: 1, max: 365, whole: true },
  supervision_target_percent: { label: 'Supervision target', unit: '% of technician direct hours', min: 0, max: 100, whole: false },
  min_contacts_per_month: { label: 'Minimum supervision contacts', unit: 'per technician per month', min: 0, max: 31, whole: true },
  min_observations_per_month: { label: 'Minimum observations', unit: 'per technician per month', min: 0, max: 31, whole: true },
} as const

export type ThresholdKey = keyof typeof THRESHOLDS
const THRESHOLD_KEYS = Object.keys(THRESHOLDS) as ThresholdKey[]

/** While editing, numbers are the text in the box, so a half-typed or empty one is never saved as something else. */
export type PracticeDraft = Omit<PracticeSettings, ThresholdKey> & Record<ThresholdKey, string>
export type ServiceTypeDraft = Omit<ServiceType, 'minutes_per_unit'> & { key: string; minutes_per_unit: string }

function parseInRange(text: string, min: number, max: number, whole: boolean): number | null {
  const n = Number(text)
  if (text.trim() === '' || !Number.isFinite(n) || n < min || n > max || (whole && !Number.isInteger(n))) return null
  return n
}

export function practiceDraft(practice: PracticeSettings): PracticeDraft {
  const numbers = Object.fromEntries(THRESHOLD_KEYS.map((key) => [key, String(practice[key])])) as Record<ThresholdKey, string>
  return { ...practice, ...numbers }
}

/** The settings to save, or what is wrong with them. */
export function parsePractice(draft: PracticeDraft): PracticeSettings | string {
  const numbers = {} as Record<ThresholdKey, number>
  for (const key of THRESHOLD_KEYS) {
    const { label, min, max, whole } = THRESHOLDS[key]
    const n = parseInRange(draft[key], min, max, whole)
    if (n === null) return `${label}: enter a ${whole ? 'whole ' : ''}number from ${min} to ${max}.`
    numbers[key] = n
  }
  if (numbers.pace_yellow_percent > numbers.pace_green_percent) return 'The yellow threshold must be at or below the green threshold.'
  return { ...draft, ...numbers }
}

const blank: ServiceType = {
  code: '',
  label: '',
  minutes_per_unit: 15,
  delivered_by: 'either',
  counts_as_direct: false,
  counts_as_supervision: false,
}

export const serviceTypeDraft = (row: ServiceType = blank): ServiceTypeDraft => ({
  ...row,
  key: crypto.randomUUID(),
  minutes_per_unit: String(row.minutes_per_unit),
})

/** The service types to save, or what is wrong with them. */
export function parseServiceTypes(drafts: ServiceTypeDraft[]): ServiceType[] | string {
  if (drafts.length === 0) return 'Add at least one service type.'
  const rows: ServiceType[] = []
  for (const { key: _key, ...draft } of drafts) {
    const code = draft.code.trim()
    if (!code) return 'Every service type needs a code.'
    if (rows.some((row) => row.code === code)) return `The code ${code} is listed twice.`
    const minutes = parseInRange(draft.minutes_per_unit, 1, 480, true)
    if (minutes === null) return `${code}: minutes per unit must be a whole number from 1 to 480.`
    rows.push({ ...draft, code, label: draft.label.trim(), minutes_per_unit: minutes })
  }
  return rows
}
