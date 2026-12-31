import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import { AuthContext } from '@/auth/context'
import { useIdleSignOut } from '@/auth/useIdleSignOut'
import { api, ApiError, SESSION_ENDED } from '@/lib/api'
import type { LoginStep, User } from '@/lib/types'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const check = useCallback(() => {
    setLoading(true)
    setError(null)
    api
      .me()
      .then(setUser)
      .catch((e) => {
        setUser(null)
        // Only a 401 means "not signed in". Anything else (server down, server error) is a
        // problem with the server, and showing the login form for it would be misleading.
        if (!(e instanceof ApiError && e.status === 401)) setError(e instanceof Error ? e.message : 'Something went wrong.')
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    check()
  }, [check])

  useEffect(() => {
    const ended = () => setUser(null)
    window.addEventListener(SESSION_ENDED, ended)
    return () => window.removeEventListener(SESSION_ENDED, ended)
  }, [])

  const finish = useCallback(async (reply: Promise<User | LoginStep>) => {
    const answer = await reply
    if ('next' in answer) return answer
    setUser(answer)
    return null
  }, [])
  const login = useCallback((username: string, password: string) => finish(api.login(username, password)), [finish])
  const submitCode = useCallback((code: string) => finish(api.submitCode(code)), [finish])
  const choosePassword = useCallback((password: string) => finish(api.choosePassword(password)), [finish])

  const logout = useCallback(async () => {
    await api.logout()
    setUser(null)
  }, [])

  // Clear the screen even if the server can't be told: its own copy of the session runs out too
  const idleSignOut = useCallback(() => {
    setUser(null)
    api.logout().catch(() => {})
  }, [])
  useIdleSignOut(user?.idle_minutes, idleSignOut)

  const value = useMemo(
    () => ({ user, loading, error, retry: check, login, submitCode, choosePassword, logout }),
    [user, loading, error, check, login, submitCode, choosePassword, logout],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}
