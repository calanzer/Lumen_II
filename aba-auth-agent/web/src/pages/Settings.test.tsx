import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '@/lib/api'
import type { SettingsData } from '@/lib/types'
import { Settings } from '@/pages/Settings'

vi.mock('@/lib/api', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/lib/api')>()
  return { ...original, api: { settings: vi.fn(), saveProfile: vi.fn(), savePractice: vi.fn(), saveServiceTypes: vi.fn() } }
})
const mocked = vi.mocked(api)

const settings: SettingsData = {
  profile: { name: 'Test BCBA', credential: 'BCBA' },
  practice: {
    pace_green_percent: 95,
    pace_yellow_percent: 85,
    not_seen_days: 14,
    reassessment_lead_days: 30,
    supervision_target_percent: 5,
    min_contacts_per_month: 2,
    min_observations_per_month: 1,
    week_starts_on: 'monday',
    custom_client_fields: [],
  },
  service_types: [
    { code: '97153', label: 'Direct therapy', minutes_per_unit: 15, delivered_by: 'technician', counts_as_direct: true, counts_as_supervision: false },
    { code: '97155', label: 'Protocol modification', minutes_per_unit: 15, delivered_by: 'bcba', counts_as_direct: false, counts_as_supervision: true },
  ],
}

beforeEach(() => {
  vi.clearAllMocks()
  mocked.settings.mockResolvedValue(settings)
  mocked.saveProfile.mockImplementation(async (profile) => profile)
  mocked.savePractice.mockImplementation(async (practice) => practice)
  mocked.saveServiceTypes.mockImplementation(async (rows) => rows)
})

async function open() {
  const user = userEvent.setup()
  render(<Settings />)
  await screen.findByLabelText('Your name')
  const card = (name: string) => within(screen.getByRole('region', { name }))
  return { user, rules: card('Caseload rules'), types: card('Service types') }
}

describe('Settings page', () => {
  it('saves changed rules as numbers and says so', async () => {
    const { user, rules } = await open()
    const target = rules.getByLabelText('Supervision target')
    await user.clear(target)
    await user.type(target, '7.5')
    await user.type(rules.getByLabelText('Custom client fields'), 'School')
    await user.click(rules.getByRole('button', { name: 'Save caseload rules' }))
    expect(await rules.findByText('Saved.')).toBeInTheDocument()
    expect(mocked.savePractice).toHaveBeenCalledWith({
      ...settings.practice,
      supervision_target_percent: 7.5,
      custom_client_fields: ['School'],
    })
    await user.type(target, '1')
    expect(rules.queryByText('Saved.')).not.toBeInTheDocument()
  })

  it.each([
    ['Flag a client as not seen after', '', /enter a whole number from 1 to 365/],
    ['Minimum observations', '1.5', /enter a whole number from 0 to 31/],
    ['Yellow when pace is at least', '99', /yellow threshold must be at or below/],
  ])('does not save when "%s" is "%s"', async (label, value, reason) => {
    const { user, rules } = await open()
    await user.clear(rules.getByLabelText(label))
    if (value) await user.type(rules.getByLabelText(label), value)
    await user.click(rules.getByRole('button', { name: 'Save caseload rules' }))
    expect(rules.getByRole('alert')).toHaveTextContent(reason)
    expect(mocked.savePractice).not.toHaveBeenCalled()
  })

  it('adds and removes service types, refusing a repeated code', async () => {
    const { user, types } = await open()
    await user.click(types.getByRole('button', { name: 'Remove 97155' }))
    await user.click(types.getByRole('button', { name: 'Add service type' }))
    await user.type(types.getByLabelText('Code, row 2'), '97153')
    await user.click(types.getByRole('button', { name: 'Save service types' }))
    expect(types.getByRole('alert')).toHaveTextContent('The code 97153 is listed twice.')
    expect(mocked.saveServiceTypes).not.toHaveBeenCalled()

    await user.clear(types.getByLabelText('Code, row 2'))
    await user.type(types.getByLabelText('Code, row 2'), 'H0031')
    await user.click(types.getByRole('button', { name: 'Save service types' }))
    expect(await types.findByText('Saved.')).toBeInTheDocument()
    expect(mocked.saveServiceTypes.mock.calls[0][0]).toEqual([
      settings.service_types[0],
      { code: 'H0031', label: '', minutes_per_unit: 15, delivered_by: 'either', counts_as_direct: false, counts_as_supervision: false },
    ])
  })

  it("shows the server's reason and keeps the edit when a save is refused", async () => {
    mocked.saveProfile.mockRejectedValue(new ApiError(422, 'Enter your name.'))
    const { user } = await open()
    await user.type(screen.getByLabelText('Credential'), '-D')
    await user.click(screen.getByRole('button', { name: 'Save your details' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter your name.')
    expect(screen.getByLabelText('Credential')).toHaveValue('BCBA-D')
  })

  it('offers a retry when settings cannot be loaded', async () => {
    mocked.settings.mockRejectedValueOnce(new ApiError(500, 'Something went wrong on the server.'))
    const user = userEvent.setup()
    render(<Settings />)
    await user.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByLabelText('Your name')).toHaveValue('Test BCBA')
  })
})
