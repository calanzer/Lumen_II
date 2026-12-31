import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useIdleSignOut } from '@/auth/useIdleSignOut'
import { api } from '@/lib/api'

vi.mock('@/lib/api', () => ({ api: { me: vi.fn(() => Promise.resolve()) } }))

const MINUTE = 60_000
const wait = (minutes: number) => act(() => vi.advanceTimersByTime(minutes * MINUTE))
const move = () => window.dispatchEvent(new Event('pointermove'))

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
})
afterEach(() => vi.useRealTimers())

it('signs out once after the idle time, without keeping the session alive meanwhile', () => {
  const signOut = vi.fn()
  renderHook(() => useIdleSignOut(30, signOut))
  wait(29)
  expect(signOut).not.toHaveBeenCalled()
  wait(5)
  expect(signOut).toHaveBeenCalledTimes(1)
  expect(api.me).not.toHaveBeenCalled()
})

it('any use restarts the clock and tells the server', () => {
  const signOut = vi.fn()
  renderHook(() => useIdleSignOut(30, signOut))
  wait(20)
  move()
  wait(20)
  expect(signOut).not.toHaveBeenCalled()
  expect(api.me).toHaveBeenCalledTimes(1)
})

it('still signs out when the computer slept past the limit and then woke to a mouse move', () => {
  const signOut = vi.fn()
  renderHook(() => useIdleSignOut(30, signOut))
  vi.setSystemTime(Date.now() + 60 * MINUTE) // the clock moves on but no timer ran
  move()
  wait(1)
  expect(signOut).toHaveBeenCalledTimes(1)
})

it('does nothing when sign-in is skipped locally', () => {
  const signOut = vi.fn()
  renderHook(() => useIdleSignOut(undefined, signOut))
  wait(600)
  expect(signOut).not.toHaveBeenCalled()
})
