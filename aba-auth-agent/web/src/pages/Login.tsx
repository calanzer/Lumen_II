import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router'

import { useAuth } from '@/auth/useAuth'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { LoginStep } from '@/lib/types'

type Step = LoginStep | { next: 'sign_in' }

const INTRO: Record<Step['next'], string> = {
  sign_in: 'Reauthorization intelligence for ABA providers. Sign in to continue.',
  code: 'Enter the six-digit code from your authenticator app.',
  password: 'Choose your own password to replace the temporary one.',
  link_phone: 'Link your phone. You will need it each time you sign in.',
}

const BUTTON: Record<Step['next'], string> = {
  sign_in: 'Sign in',
  code: 'Continue',
  password: 'Save password',
  link_phone: 'Link phone',
}

function CodeField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <div className="grid gap-2">
      <Label htmlFor="code">Six-digit code</Label>
      <Input
        id="code"
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={7}
        autoFocus
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required
      />
    </div>
  )
}

export function Login() {
  const { user, login, submitCode, choosePassword } = useAuth()
  const [step, setStep] = useState<Step>({ next: 'sign_in' })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/import" replace />

  function send() {
    if (step.next === 'sign_in') return login(username, password)
    if (step.next === 'password') return choosePassword(newPassword)
    return submitCode(code)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (step.next === 'password' && newPassword !== repeated) {
      setError("The two passwords don't match.")
      return
    }
    setError(null)
    setBusy(true)
    try {
      const next = await send()
      setCode('')
      if (next) setStep(next)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not sign in.')
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  function startOver() {
    setStep({ next: 'sign_in' })
    setPassword('')
    setNewPassword('')
    setRepeated('')
    setCode('')
    setError(null)
  }

  return (
    <div className="flex min-h-svh items-center justify-center bg-background p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <img src="/favicon.svg" alt="" className="mb-2 size-9" />
          <CardTitle className="text-2xl">Lumen ABA</CardTitle>
          <CardDescription>{INTRO[step.next]}</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="grid gap-4">
            {step.next === 'sign_in' && (
              <>
                <div className="grid gap-2">
                  <Label htmlFor="username">Username</Label>
                  <Input id="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="password">Password</Label>
                  <Input
                    id="password"
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>
              </>
            )}

            {step.next === 'password' && (
              <>
                <div className="grid gap-2">
                  <Label htmlFor="new-password">New password</Label>
                  <Input
                    id="new-password"
                    type="password"
                    autoComplete="new-password"
                    aria-describedby="new-password-hint"
                    autoFocus
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                  />
                  <p id="new-password-hint" className="text-xs text-muted-foreground">
                    At least 12 characters. A few unrelated words work well.
                  </p>
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="repeat-password">New password again</Label>
                  <Input
                    id="repeat-password"
                    type="password"
                    autoComplete="new-password"
                    value={repeated}
                    onChange={(e) => setRepeated(e.target.value)}
                    required
                  />
                </div>
              </>
            )}

            {step.next === 'link_phone' && (
              <div className="grid gap-3 text-sm">
                <p>Scan this with an authenticator app, such as Google Authenticator, Microsoft Authenticator or 1Password.</p>
                <img src={step.qr} alt="QR code for your authenticator app" className="mx-auto w-44 rounded-md border" />
                <p className="text-muted-foreground">
                  Can't scan it? Enter this key instead: <code className="font-mono break-all text-foreground">{step.secret}</code>
                </p>
              </div>
            )}
            {(step.next === 'code' || step.next === 'link_phone') && <CodeField value={code} onChange={setCode} />}

            {error && (
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" disabled={busy}>
              {busy ? 'One moment…' : BUTTON[step.next]}
            </Button>
            {step.next !== 'sign_in' && (
              <Button type="button" variant="ghost" onClick={startOver}>
                Start over
              </Button>
            )}
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
