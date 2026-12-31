import { Loader2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

/** One group of settings with its own Save button. `onSave` returns a problem to show, or null once saved. */
export function SettingsCard({
  title,
  description,
  saveLabel,
  onSave,
  children,
}: {
  title: string
  description: string
  saveLabel: string
  onSave: () => Promise<string | null>
  children: ReactNode
}) {
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  function clearStatus() {
    setProblem(null)
    setSaved(false)
  }

  async function save() {
    clearStatus()
    setSaving(true)
    try {
      const result = await onSave()
      setProblem(result)
      setSaved(result === null)
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Could not save.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card role="region" aria-label={title}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        {/* Any edit makes the last "Saved" or error message out of date */}
        <fieldset disabled={saving} className="grid min-w-0 gap-5" onInput={clearStatus} onKeyDown={clearStatus} onClick={clearStatus}>
          {children}
        </fieldset>
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => void save()} disabled={saving}>
            {saving && <Loader2 className="animate-spin" />} {saveLabel}
          </Button>
          {problem && (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          )}
          {saved && (
            <p role="status" className="text-sm text-muted-foreground">
              Saved.
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
