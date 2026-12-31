import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'

import { api, ApiError } from '@/lib/api'
import type { ActivityEntry } from '@/lib/types'
import { Activity } from '@/pages/Activity'

vi.mock('@/lib/api', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/lib/api')>()
  return { ...original, api: { activity: vi.fn() } }
})
const activity = vi.mocked(api.activity)

const entry = (overrides: Partial<ActivityEntry>): ActivityEntry => ({
  id: 9, at: '2027-01-02T10:00:00Z', username: 'jane', ip: '203.0.113.5', action: 'Viewed a client',
  ok: true, client_id: 'c1', client_name: 'Sam W.', detail: null, ...overrides,
})

beforeEach(() => {
  activity.mockReset()
})

it('lists who did what to which client, marks failures, and loads older entries', async () => {
  activity.mockResolvedValueOnce({
    entries: [entry({}), entry({ id: 8, username: null, action: 'Sign-in failed: wrong password', ok: false, client_id: null, client_name: null, detail: 'Unknown username' })],
    more: true,
    usernames: ['jane'],
  })
  activity.mockResolvedValueOnce({ entries: [entry({ id: 3, action: 'Exported a report' })], more: false, usernames: ['jane'] })
  render(<Activity />)

  const viewed = (await screen.findByText('Viewed a client')).closest('tr')!
  expect(viewed).toHaveTextContent('jane')
  expect(viewed).toHaveTextContent('Sam W.')
  expect(within(viewed).queryByText('Refused or failed')).not.toBeInTheDocument()
  const failed = screen.getByText('Unknown username').closest('tr')!
  expect(within(failed).getByText('Refused or failed')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Show older' }))
  expect(await screen.findByText('Exported a report')).toBeInTheDocument()
  expect(activity).toHaveBeenLastCalledWith(8, undefined)
  expect(screen.queryByRole('button', { name: 'Show older' })).not.toBeInTheDocument()
})

it('shows the reason when the server refuses', async () => {
  activity.mockRejectedValue(new ApiError(403, 'Only an administrator can see this.'))
  render(<Activity />)
  expect(await screen.findByText('Only an administrator can see this.')).toBeInTheDocument()
})
