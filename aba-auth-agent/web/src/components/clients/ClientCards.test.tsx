import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { ClientCards, SortPills, type ClientCardsProps } from '@/components/clients/ClientCards'
import { client, period } from '@/test/fixtures'

function setup(overrides: Partial<ClientCardsProps> = {}) {
  const props: ClientCardsProps = {
    clients: [
      client({ id: 'a', display_name: 'Abe A.', client_identifier: 'CR-1', diagnosis_codes: ['F84.0', 'F80.2'], latest_period: period({ days_until_end: 9, period_end: '2026-06-30' }) }),
      client({ id: 'b', display_name: 'Bea B.', client_identifier: null, diagnosis_codes: [], latest_period: null, period_count: 0 }),
    ],
    onOpen: vi.fn(),
    onImport: vi.fn(),
    onArchive: vi.fn(),
    ...overrides,
  }
  render(<ClientCards {...props} />)
  return { props, user: userEvent.setup() }
}

describe('ClientCards', () => {
  it('shows one card per client in a labelled list', () => {
    setup()
    const list = screen.getByRole('list', { name: 'Active clients' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
  })

  it('shows each client with their ID, diagnosis, payor and authorization', () => {
    setup()
    const abe = screen.getByRole('listitem', { name: 'Abe A.' })
    expect(within(abe).getByText('CR-1')).toBeInTheDocument()
    expect(within(abe).getByText('F84.0, F80.2')).toBeInTheDocument()
    expect(within(abe).getByText('Aetna')).toBeInTheDocument()
    expect(within(abe).getByText(/Ends Jun 30, 2026/)).toBeInTheDocument()
    expect(within(abe).getByText('9 days left')).toBeInTheDocument()
  })

  it('says plainly when there is no client ID, diagnosis or report yet', () => {
    setup()
    const bea = screen.getByRole('listitem', { name: 'Bea B.' })
    expect(within(bea).getByText('No client ID')).toBeInTheDocument()
    expect(within(bea).getByText('—')).toBeInTheDocument()
    expect(within(bea).getByText('No reports yet')).toBeInTheDocument()
  })

  it('opens a client by double-clicking the card or by activating their name', async () => {
    const { props, user } = setup()
    await user.dblClick(screen.getByRole('listitem', { name: 'Abe A.' }))
    expect(props.onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 'a' }))

    await user.click(screen.getByRole('button', { name: /^Bea B\./ }))
    expect(props.onOpen).toHaveBeenLastCalledWith(expect.objectContaining({ id: 'b' }))
  })

  it('can be operated by keyboard: Tab to a client name and press Enter', async () => {
    const { props, user } = setup()
    screen.getByRole('button', { name: /^Abe A\./ }).focus()
    await user.keyboard('{Enter}')
    expect(props.onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 'a' }))
  })

  it('offers import and archive in each card\'s menu', async () => {
    const { props, user } = setup()
    await user.click(screen.getByRole('button', { name: 'Actions for Abe A.' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Import a report' }))
    expect(props.onImport).toHaveBeenCalledWith(expect.objectContaining({ id: 'a' }))

    await user.click(screen.getByRole('button', { name: 'Actions for Bea B.' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Archive' }))
    expect(props.onArchive).toHaveBeenCalledWith(expect.objectContaining({ id: 'b' }))
  })
})

describe('SortPills', () => {
  it('marks the current sort with its direction and reports the one pressed', async () => {
    const onSort = vi.fn()
    render(<SortPills sort={{ key: 'name', dir: 'desc' }} onSort={onSort} />)
    const group = screen.getByRole('group', { name: 'Sort clients' })
    expect(within(group).getByRole('button', { name: 'Name, descending' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(group).getByRole('button', { name: 'Payor' })).toHaveAttribute('aria-pressed', 'false')

    await userEvent.setup().click(within(group).getByRole('button', { name: 'Authorization' }))
    expect(onSort).toHaveBeenCalledWith('deadline')
  })
})
