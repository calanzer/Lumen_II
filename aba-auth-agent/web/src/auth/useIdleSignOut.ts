import { useEffect } from 'react'

import { api } from '@/lib/api'

const CHECK_EVERY = 15_000
/** How often to tell the server that someone is still here, for long reads and unsaved typing. */
const PING_EVERY = 5 * 60_000
const SIGNS_OF_LIFE = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart'] as const

/** Sign out after `minutes` without any mouse, keyboard or touch, so client data isn't left on screen. */
export function useIdleSignOut(minutes: number | undefined, signOut: () => void) {
  useEffect(() => {
    if (!minutes) return
    let lastActive = Date.now()
    let lastPing = Date.now()
    const active = () => {
      // A laptop waking from sleep must not count its first mouse move as "never left"
      if (Date.now() - lastActive < minutes * 60_000) lastActive = Date.now()
    }
    // Clock times rather than one long timer, because timers stop while a computer sleeps
    const timer = window.setInterval(() => {
      const now = Date.now()
      if (now - lastActive >= minutes * 60_000) {
        window.clearInterval(timer)
        signOut()
      } else if (now - lastPing >= PING_EVERY && lastActive > lastPing) {
        lastPing = now
        api.me().catch(() => {})
      }
    }, CHECK_EVERY)
    for (const event of SIGNS_OF_LIFE) window.addEventListener(event, active, { passive: true })
    return () => {
      window.clearInterval(timer)
      for (const event of SIGNS_OF_LIFE) window.removeEventListener(event, active)
    }
  }, [minutes, signOut])
}
